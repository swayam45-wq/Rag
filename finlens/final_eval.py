"""Frozen held-out evaluation. All inference uses locally installed Ollama models."""
import argparse
from contextlib import closing, contextmanager
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from qdrant_client import QdrantClient

from . import benchmark
from .ask import checked_claims, passages
from .baseline import retrieve
from .dense import DENSE, Encoder, LOCAL, MANIFEST, ROOT, read_stats
from .hybrid import postings, settings
from .providers import OLLAMA, ProviderError
from .ragas_eval import RESULTS, SNAPSHOTS, file_hash, labels, phase11_source, read
from .metrics import quoted_groups, score, summarize
from .rerank import CONFIG, Reranker, rerank
from .structured import STRUCTURED
from .verification import original_verification
from .verification_v1 import MODEL, THRESHOLD, Withheld, local_model, verify
from .verify_eval import fingerprint

WORK = LOCAL / "phase-11"
LOCK = ROOT / "eval/phase-11-lock.json"
JUDGE = "qwen3:8b"


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)+"\n", encoding="utf8")
    tmp.replace(path)


def config(name):
    pipeline = STRUCTURED if name.startswith("structured") else DENSE
    method = name.split("-")[-1] if "-" in name else "dense"
    return pipeline, method


def plan():
    frozen = {}
    for name in SNAPSHOTS:
        pipeline, method = config(name)
        actual = settings(pipeline, "hybrid" if method == "rerank" else method)
        if method == "rerank":
            actual.update(method="rerank", reranker=CONFIG)
        previous = read(RESULTS / f"{name}-v1-dev.json")
        if actual != previous["settings"]:
            raise ValueError(f"Configuration differs from development: {name}")
        frozen[name] = benchmark.digest(actual)
    return dict(settings=frozen, generation="structured-hybrid", k=5,
                models=list(benchmark.DEFAULT_MODELS), judge=JUDGE, strictness=1,
                prompt_hash=fingerprint(), verifier=MODEL, threshold=THRESHOLD,
                files={p: file_hash(phase11_source(p)) for p in (
                    "eval/dev.jsonl", "eval/test.jsonl", "eval/abstain.jsonl",
                    "data/manifest.json", "finlens/ask.py", "finlens/providers.py",
                    "finlens/verification.py", "finlens/hybrid.py", "finlens/structured.py",
                    "finlens/rerank.py", "finlens/dense.py", "finlens/baseline.py")})


def installed():
    with closing(HTTPConnection(OLLAMA, timeout=10)) as conn:
        conn.request("GET", "/api/tags")
        data = json.loads(conn.getresponse().read())
    candidates = {m["name"]: m["digest"] for m in data["models"]
                  if not m.get("remote_model") and not m.get("remote_host")}
    return {name: candidates[name] for name in (*benchmark.DEFAULT_MODELS, JUDGE)}


def check_lock(*, live=False):
    locked = read(LOCK)
    digests = locked.pop("ollama")
    if locked != plan() or (live and installed() != digests):
        raise ValueError("Frozen inputs changed. Keep this benchmark separate from new experiments.")


@contextmanager
def snapshot(pipeline):
    """Copy completed local indexes via SQLite backup without taking the app's Qdrant lock."""
    WORK.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=WORK) as directory:
        root = Path(directory)
        for name in ("ready.json", "meta.json"):
            shutil.copy2(pipeline.index / name, root / name)
        relative = Path("collection") / pipeline.collection / "storage.sqlite"
        (root / relative).parent.mkdir(parents=True)
        uri = (pipeline.index / relative).as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db, closing(sqlite3.connect(root / relative)) as target:
            db.backup(target)
        copy = SimpleNamespace(index=root, collection=pipeline.collection, settings=pipeline.settings)
        with closing(QdrantClient(path=str(root))) as client:
            stats = read_stats(client, copy)
            with postings(client, copy, stats["chunks"]) as lexical:
                yield copy, client, stats, lexical


def generation_rows():
    rows = labels("test")
    other = labels("dev") + labels("abstain")
    if len(rows) != 10 or len({r["id"] for r in other + rows}) != 35:
        raise ValueError("Expected disjoint development, test and abstention IDs")
    if {r["question"] for r in rows} & {r["question"] for r in other}:
        raise ValueError("Question overlaps another split")
    return rows


def rank_all():
    """Audit all eight locked runs. Only questions enter retrieval."""
    check_lock()
    rows = generation_rows()
    encoder, reranker = Encoder(), Reranker()
    reports = {}
    for original in (DENSE, STRUCTURED):
        with snapshot(original) as (pipeline, client, stats, db):
            for name in SNAPSHOTS:
                chosen, method = config(name)
                if chosen is not original:
                    continue
                results = []
                for row in rows:
                    query = row["question"]
                    hits = retrieve(client, None if method == "bm25" else encoder, query,
                                    stats["chunks"], pipeline, lexical=None if method == "dense" else db)
                    if method == "rerank":
                        hits = rerank(client, pipeline.collection, reranker, query, hits)
                    ranking = [(hit.payload["document_id"], hit.payload["page"]) for hit in hits]
                    if len(ranking) < 5 or len(set(ranking)) != len(ranking):
                        raise ValueError("Expected at least five distinct pages")
                    records = client.retrieve(pipeline.collection, ids=[hit.id for hit in hits[:5]])
                    excerpts = {(r.payload["document_id"], r.payload["page"]): r.payload["text"]
                                for r in records}
                    matched = quoted_groups(excerpts, row["evidence"])
                    results.append(dict(id=row["id"], top_5=[f"{d}#{p}" for d, p in ranking[:5]],
                                        all_quotes_at_5=len(matched) == len(row["evidence"]),
                                        **score(ranking, row["evidence"])))
                reports[name] = dict(overall=summarize(results), results=results,
                                     all_quotes_at_5=sum(r["all_quotes_at_5"] for r in results))
                print(name, reports[name]["overall"], flush=True)
    write(WORK / "rankings.json", dict(lock_sha256=file_hash(LOCK), runs=reports))


def collect():
    check_lock(live=True)
    benchmark.RUNS.mkdir(parents=True, exist_ok=True)
    rows = generation_rows()
    reports = {r["id"]: r for r in read(MANIFEST)}
    for doc in reports.values():
        if sha256((ROOT / "data/raw" / doc["file"]).read_bytes()).hexdigest() != doc["sha256"]:
            raise ValueError(f"PDF changed: {doc['file']}")
    encoder = Encoder()
    with snapshot(STRUCTURED) as (pipeline, client, stats, db):
        for row in rows:
            question = row["question"]
            hits = retrieve(client, encoder, question, stats["chunks"], pipeline, lexical=db)[:5]
            records = client.retrieve(pipeline.collection, ids=[h.id for h in hits])
            sources = passages(hits, {r.id: r.payload for r in records}, reports)
            sample = dict(id=row["id"], question=question, sources=sources, prompt_hash=fingerprint())
            path = benchmark.RUNS / f"{row['id']}-input.json"
            if path.exists() and read(path) != sample:
                raise ValueError(f"Frozen evidence changed for {row['id']}")
            write(path, sample)
    benchmark.collect(rows, benchmark.DEFAULT_MODELS, origin="phase-11")
    check_lock(live=True)


def verify_sample(row, sample, ranking):
    sample = benchmark.validate_input(sample, row)
    pages = [f"{s['file'].removesuffix('.pdf')}#{s['page']}" for s in sample["sources"]]
    if ranking["id"] != row["id"] or pages != ranking["top_5"]:
        raise ValueError(f"Unmatched generation pages: {row['id']}")
    return sample


def vector(encoder, text):
    ids = encoder.tokenizer.encode(text).ids
    if len(ids) > 512:
        raise ValueError("Text exceeds BGE context")
    return encoder.embed([ids])[0].tolist()


def blocked_draft(sample, record, result):
    """Reproduce a rejection and log scores up to the first failure without publishing text."""
    try:
        claims = checked_claims(record["content"], sample["sources"])
    except ProviderError:
        return None
    scores = []

    def trace(premise, claim):
        value = local_model()(premise, claim)
        scores.append(round(value, 6))
        return value

    try:
        verify(sample["question"], claims, sample["sources"], entail=trace)
    except Withheld as error:
        if str(error) != result["reason"]:
            raise ValueError("Replayed verification changed the rejection reason") from error
        if scores:
            result["entailment_scores"] = scores
        return " ".join(c["text"] for c in claims)
    raise ValueError("Replayed verification did not reproduce the rejection")


@original_verification()
def export():
    check_lock()
    rankings = read(WORK / "rankings.json")
    if rankings["lock_sha256"] != file_hash(LOCK):
        raise ValueError("Ranking provenance mismatch")
    rows = generation_rows()
    results, vectors, samples, drafts = [], {}, {}, {}
    encoder = Encoder()
    for row, hit in zip(rows, rankings["runs"]["structured-hybrid"]["results"], strict=True):
        uid = row["id"]
        sample = verify_sample(row, read(benchmark.RUNS / f"{uid}-input.json"), hit)
        samples[uid] = sample
        for model in benchmark.DEFAULT_MODELS:
            record = read(benchmark.response_path(uid, model))
            result = benchmark.prepare_score(row, sample, model, record)
            if result["origin"] != "phase-11" or result["status"] == "error":
                raise ValueError(f"Missing valid Phase 11 run: {uid} {model}")
            results.append(result)
            # Keep rejected text private. Diagnose only traceable drafts that passed
            # the same citation and figure checks as the live application.
            if result["status"] == "withheld":
                draft = blocked_draft(sample, record, result)
                if draft:
                    drafts.setdefault(model, {})[uid] = draft
            if uid in drafts.get(model, {}) or result["status"] == "answered":
                question = row["question"]
                if question not in vectors:
                    vectors[question] = vector(encoder, question)
            if result["status"] == "answered":
                for text in (row["answer"], result["response"]):
                    if text not in vectors:
                        vectors[text] = vector(encoder, text)
            print(uid, model, result["status"])
    write(WORK / "inputs.json", dict(**rankings, samples=samples, results=results,
                                     drafts=drafts, vectors=vectors))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "collect", "rank", "export", "vector"))
    args = parser.parse_args()
    if args.stage == "freeze":
        if LOCK.exists():
            raise SystemExit("A lock already exists.")
        write(LOCK, dict(plan(), ollama=installed()))
        print("Frozen retrieval, prompts, model digests, verifier, corpus and split hashes.")
    elif args.stage == "rank":
        rank_all()
    elif args.stage == "export":
        export()
    elif args.stage == "vector":
        print(json.dumps(vector(Encoder(), json.loads(input())), allow_nan=False))
    else:
        collect()
