"""Local BM25 postings and equal-weight chunk-level reciprocal rank fusion."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
import json
import re
import sqlite3

RRF_K = 60
FORMAT = "bm25-v1"
STOP = frozenset((
    "a an and are as at be by did do does for from had has have how in is it of on "
    "or that the their to was were what when which who why with"
).split())


def normalize(text):
    text = re.sub(r"\bfy(?=\d{4}\b)", "", text.casefold())
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    return re.sub(r"['’]s\b", "", text)


def match_query(question):
    # Quote each term individually. User text cannot introduce FTS operators.
    terms = re.findall(r"[^\W_]+", normalize(question))
    return " OR ".join(f'"{term}"' for term in dict.fromkeys(terms) if term not in STOP)


@dataclass(frozen=True, slots=True)
class Hit:
    id: int
    score: float
    payload: dict


def documents(client, collection):
    offset = None
    while True:
        records, offset = client.scroll(collection, limit=512, offset=offset,
                                        with_payload=True, with_vectors=False)
        for point in records:
            meta = dict(point.payload)
            text = meta.pop("text")
            section = meta.get("section")
            if section and not text.startswith(section):
                text = section + "\n" + text
            yield point.id, normalize(text), json.dumps(meta)
        if offset is None:
            break


@contextmanager
def postings(client, pipeline, count):
    # The pipeline directory fingerprints model, manifest and chunking settings.
    # Rebuild when the Qdrant ready marker changes, even for equal point counts.
    marker = pipeline.index / "ready.json"
    stamp = marker.stat().st_mtime_ns
    with closing(sqlite3.connect(pipeline.index / f"{FORMAT}.sqlite3")) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS source (stamp INTEGER, chunks INTEGER)")
            if db.execute("SELECT stamp, chunks FROM source").fetchone() != (stamp, count):
                db.execute("DELETE FROM source")
                db.execute("DROP TABLE IF EXISTS passages")
                db.execute("CREATE VIRTUAL TABLE passages USING fts5(body, metadata UNINDEXED)")
                db.executemany("INSERT INTO passages(rowid,body,metadata) VALUES(?,?,?)",
                               documents(client, pipeline.collection))
                db.execute("INSERT INTO source VALUES(?,?)", (stamp, count))
            if db.execute("SELECT count(*) FROM passages").fetchone()[0] != count:
                raise RuntimeError("Lexical index does not match Qdrant")
        yield db


def bm25(db, question):
    query = match_query(question)
    if not query:
        return []
    # SQLite's default rank is negative BM25. Present larger scores as better.
    matches = db.execute(
        "SELECT rowid, -rank, metadata FROM passages WHERE passages MATCH ? ORDER BY rank, rowid",
        (query,),
    )
    return [Hit(key, score, json.loads(meta)) for key, score, meta in matches]


def fuse(dense, lexical):
    """One vote per ranked list per chunk. Unmatched chunks get no lexical vote."""
    scores, metadata = {}, {}
    for name, hits in (("dense_rank", dense), ("bm25_rank", lexical)):
        for rank, hit in enumerate(hits, 1):
            if hit.id not in metadata:
                metadata[hit.id] = dict(hit.payload)
                scores[hit.id] = 0.0
            metadata[hit.id][name] = rank
            scores[hit.id] += 1 / (RRF_K + rank)
    ordered = sorted(scores, key=lambda key: (-scores[key], key))
    return [Hit(key, scores[key], metadata[key]) for key in ordered]


def settings(pipeline, method):
    if method == "dense":
        return pipeline.settings
    return {
        **pipeline.settings,
        "method": method,
        "search": "SQLite FTS5 BM25" if method == "bm25" else "Qdrant exact cosine + FTS5 BM25 + RRF",
        "lexical": {"format": FORMAT, "sqlite": sqlite3.sqlite_version, "tokenizer": "unicode61",
                    "k1": 1.2, "b": 0.75, "query_stopwords": sorted(STOP)},
        "rrf_k": RRF_K if method == "hybrid" else None,
    }
