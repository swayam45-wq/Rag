"""Build, inspect or evaluate a local dense retrieval experiment."""
import argparse
from contextlib import closing
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

from qdrant_client import QdrantClient

from .dense import DENSE, ROOT, Encoder, build, read_stats
from .metrics import distinct_pages, quoted_groups, score, summarize

DEV = ROOT / "eval/dev.jsonl"


def retrieve(client, encoder, question, count, pipeline=DENSE):
    # Request every chunk to avoid truncating reciprocal rank or losing pages
    # behind multiple hits from the same page.
    hits = client.query_points(
        pipeline.collection, query=encoder.query(question), limit=count,
        with_payload=["document_id", "page", "start_token", "section", "kind", "chunk_index"],
    ).points
    if len(hits) != count:
        raise RuntimeError("Incomplete ranking")
    return list(distinct_pages(hits))


def evaluate(client, encoder, stats, pipeline=DENSE):
    raw = DEV.read_bytes().replace(b"\r\n", b"\n")
    examples = [json.loads(line) for line in raw.splitlines()]
    if len(examples) != 20:
        raise ValueError("Expected the 20-question Phase 1 development split")
    results = []
    for row in examples:
        start = perf_counter()
        hits = retrieve(client, encoder, row["question"], stats["chunks"], pipeline)
        elapsed = (perf_counter() - start) * 1000
        if len(hits) != stats["indexed_pages"]:
            raise RuntimeError("Incomplete page ranking")
        ranking = [(h.payload["document_id"], h.payload["page"]) for h in hits]
        # Post-retrieval audit, outside the timing window. No labels enter search.
        records = client.retrieve(pipeline.collection, ids=[h.id for h in hits[:5]])
        passages = {(r.payload["document_id"], r.payload["page"]): r.payload["text"]
                    for r in records}
        quoted = quoted_groups(passages, row["evidence"])
        results.append(dict(
            id=row["id"], category=row["category"], question=row["question"],
            latency_ms=round(elapsed, 2),
            quoted_groups_at_5=quoted,
            all_quotes_at_5=len(quoted) == len(row["evidence"]),
            top_5=[dict(**h.payload, score=round(h.score, 6)) for h in hits[:5]],
            **score(ranking, row["evidence"]),
        ))
    packages = ("pymupdf", "onnxruntime", "tokenizers", "numpy", "qdrant-client")
    return dict(
        split="dev", split_sha256=sha256(raw).hexdigest(), settings=pipeline.settings,
        packages={p: version(p) for p in packages}, index=stats,
        overall=summarize(results),
        all_quotes_at_5_count=sum(r["all_quotes_at_5"] for r in results),
        median_full_ranking_ms=median(r["latency_ms"] for r in results),
        by_category={k: summarize([r for r in results if r["category"] == k])
                     for k in sorted({r["category"] for r in results})},
        results=results,
    )


def search(client, encoder, stats, question, pipeline=DENSE):
    hits = retrieve(client, encoder, question, stats["chunks"], pipeline)[:5]
    records = client.retrieve(pipeline.collection, ids=[h.id for h in hits])
    passages = {r.id: r.payload for r in records}
    for rank, hit in enumerate(hits, 1):
        doc, page = hit.payload["document_id"], hit.payload["page"]
        print(f"{rank}. {doc}.pdf p. {page}  cosine {hit.score:.4f}")
        passage = passages[hit.id]
        if "kind" in passage:
            print(f"{passage['kind']} | {passage['section'] or 'No detected heading'}")
        print(passage["text"], end="\n\n")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pipeline", choices=["dense", "structured"], default="dense")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("index", help="Download verified model files and create the index")
    search_cmd = commands.add_parser("search", help="Print passages from the five best pages")
    search_cmd.add_argument("question")
    evaluate_cmd = commands.add_parser("evaluate", help="Score only the development split")
    evaluate_cmd.add_argument("--output", type=Path)
    args = parser.parse_args()
    pipeline = DENSE
    if args.pipeline == "structured":
        from .structured import STRUCTURED
        pipeline = STRUCTURED
    if args.command == "index":
        build(pipeline)
        return
    with closing(QdrantClient(path=str(pipeline.index))) as client:
        stats = read_stats(client, pipeline)
        encoder = Encoder()
        if args.command == "search":
            search(client, encoder, stats, args.question, pipeline)
        else:
            report = evaluate(client, encoder, stats, pipeline)
            args.output = args.output or ROOT / f".local/{args.pipeline}-dev.json"
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                                   encoding="utf8")
            print(json.dumps(report["overall"], indent=2))
            print(f"Report saved to {args.output}")


if __name__ == "__main__":
    main()
