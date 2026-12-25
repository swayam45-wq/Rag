"""Build, inspect or evaluate dense, BM25, hybrid and reranked search."""
import argparse
from contextlib import ExitStack, closing
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

from qdrant_client import QdrantClient

from .dense import DENSE, ROOT, Encoder, build, read_stats
from .hybrid import bm25, fuse, postings, settings
from .metrics import distinct_pages, quoted_groups, score, summarize
from .rerank import CONFIG, POOL, Reranker, rerank

DEV = ROOT / "eval/dev.jsonl"


def retrieval_method(encoder, lexical):
    if encoder is None:
        if lexical is None:
            raise ValueError("No retrieval index selected")
        return "bm25"
    return "dense" if lexical is None else "hybrid"


def retrieve(client, encoder, question, count, pipeline=DENSE, *, lexical=None):
    if not question.strip():
        raise ValueError("Supply a nonempty question")
    method = retrieval_method(encoder, lexical)
    if method == "bm25":
        return list(distinct_pages(bm25(lexical, question)))
    # Request every chunk to avoid truncating reciprocal rank or losing pages
    # behind multiple hits from the same page.
    hits = client.query_points(
        pipeline.collection, query=encoder.query(question), limit=count,
        with_payload=["document_id", "page", "start_token", "section", "kind", "chunk_index"],
    ).points
    if len(hits) != count:
        raise RuntimeError("Incomplete ranking")
    if method == "hybrid":
        hits = fuse(hits, bm25(lexical, question))
    return list(distinct_pages(hits))


def candidate_audit(initial, passages, evidence):
    original = [(h.payload["document_id"], h.payload["page"]) for h in initial]
    ranks = score(original, evidence)["group_ranks"]
    covered = [r is not None and r <= POOL for r in ranks.values()]
    return dict(hybrid_group_ranks=ranks, candidate_hit=any(covered),
                candidate_all=all(covered),
                candidate_all_quotes=len(quoted_groups(passages, evidence)) == len(evidence))


def evaluate(client, encoder, stats, pipeline=DENSE, *, lexical=None, reranker=None):
    method = retrieval_method(encoder, lexical)
    if reranker is not None and method != "hybrid":
        raise ValueError("Reranking requires hybrid retrieval")
    raw = DEV.read_bytes().replace(b"\r\n", b"\n")
    examples = [json.loads(line) for line in raw.splitlines()]
    if len(examples) != 20:
        raise ValueError("Expected the 20-question Phase 1 development split")
    results = []
    for row in examples:
        start = perf_counter()
        initial = retrieve(client, encoder, row["question"], stats["chunks"], pipeline, lexical=lexical)
        retrieved = perf_counter()
        hits = initial
        if reranker is not None:
            hits = rerank(client, pipeline.collection, reranker, row["question"], initial)
        end = perf_counter()
        elapsed = (end - start) * 1000
        if encoder is not None and len(hits) != stats["indexed_pages"]:
            raise RuntimeError("Incomplete page ranking")
        ranking = [(h.payload["document_id"], h.payload["page"]) for h in hits]
        # Post-retrieval audit, outside the timing window. No labels enter search.
        audit_hits = hits[:POOL if reranker is not None else 5]
        records = client.retrieve(pipeline.collection, ids=[h.id for h in audit_hits]) if hits else []
        passages = {(r.payload["document_id"], r.payload["page"]): r.payload["text"]
                    for r in records}
        quoted = quoted_groups({key: passages[key] for key in ranking[:5]}, row["evidence"])
        extra = {}
        if reranker is not None:
            extra = candidate_audit(initial, passages, row["evidence"])
            extra["rerank_ms"] = round((end - retrieved) * 1000, 2)
        results.append(dict(
            id=row["id"], category=row["category"], question=row["question"],
            latency_ms=round(elapsed, 2),
            quoted_groups_at_5=quoted,
            all_quotes_at_5=len(quoted) == len(row["evidence"]),
            top_5=[dict(**h.payload, score=round(h.score, 6)) for h in hits[:5]],
            **extra,
            **score(ranking, row["evidence"]),
        ))
    packages = ("pymupdf", "onnxruntime", "tokenizers", "numpy", "qdrant-client")
    report = dict(
        split="dev", split_sha256=sha256(raw).hexdigest(), settings=settings(pipeline, method),
        packages={p: version(p) for p in packages}, index=stats,
        overall=summarize(results),
        all_quotes_at_5_count=sum(r["all_quotes_at_5"] for r in results),
        median_full_ranking_ms=median(r["latency_ms"] for r in results),
        by_category={k: summarize([r for r in results if r["category"] == k])
                     for k in sorted({r["category"] for r in results})},
        results=results,
    )
    if reranker is not None:
        report["settings"].update(method="rerank", reranker=CONFIG)
        report["candidate_pool"] = {key: sum(r[key] for r in results)
                                    for key in ("candidate_hit", "candidate_all", "candidate_all_quotes")}
        report["median_rerank_ms"] = median(r["rerank_ms"] for r in results)
    return report


def search(client, encoder, stats, question, pipeline=DENSE, *, lexical=None, reranker=None):
    hits = retrieve(client, encoder, question, stats["chunks"], pipeline, lexical=lexical)
    if reranker is not None:
        hits = rerank(client, pipeline.collection, reranker, question, hits)
    hits = hits[:5]
    if not hits:
        print("No matching passages.")
        return
    records = client.retrieve(pipeline.collection, ids=[h.id for h in hits])
    passages = {r.id: r.payload for r in records}
    method = retrieval_method(encoder, lexical)
    label = {"dense": "cosine", "bm25": "BM25", "hybrid": "RRF"}[method]
    if reranker is not None:
        label = "MiniLM logit"
    for rank, hit in enumerate(hits, 1):
        doc, page = hit.payload["document_id"], hit.payload["page"]
        print(f"{rank}. {doc}.pdf p. {page}  {label} {hit.score:.6f}")
        if reranker is not None:
            print(f"Hybrid page rank {hit.payload['hybrid_rank']}")
        if method == "hybrid":
            print(f"Chunk ranks: dense {hit.payload['dense_rank']}, "
                  f"BM25 {hit.payload.get('bm25_rank', 'unmatched')}")
        passage = passages[hit.id]
        if "kind" in passage:
            print(f"{passage['kind']} | {passage['section'] or 'No detected heading'}")
        print(passage["text"], end="\n\n")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pipeline", choices=["dense", "structured"], default="dense")
    parser.add_argument("--method", choices=["dense", "bm25", "hybrid", "rerank"], default="dense")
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
        if args.method == "dense":
            return
    with ExitStack() as stack:
        client = stack.enter_context(closing(QdrantClient(path=str(pipeline.index))))
        stats = read_stats(client, pipeline)
        lexical = None
        if args.method != "dense":
            lexical = stack.enter_context(postings(client, pipeline, stats["chunks"]))
        reranker = Reranker(fetch=True) if args.method == "rerank" else None
        if args.command == "index":
            print(f"BM25 ready for {stats['chunks']} passages.")
            return
        encoder = None if args.method == "bm25" else Encoder()
        if args.command == "search":
            search(client, encoder, stats, args.question, pipeline, lexical=lexical, reranker=reranker)
        else:
            report = evaluate(client, encoder, stats, pipeline, lexical=lexical, reranker=reranker)
            suffix = "" if args.method == "dense" else f"-{args.method}"
            args.output = args.output or ROOT / f".local/{args.pipeline}{suffix}-dev.json"
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                                   encoding="utf8")
            print(json.dumps(report["overall"], indent=2))
            print(f"Report saved to {args.output}")


if __name__ == "__main__":
    main()
