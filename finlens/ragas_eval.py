"""Offline Ragas scoring. This module also runs in the isolated Python 3.11 environment."""
import argparse
import asyncio
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "eval/results"
BUNDLE = ROOT / ".local/benchmark/scores-input.json"
SNAPSHOTS = (
    "dense", "fixed-bm25", "fixed-hybrid", "fixed-rerank",
    "structured", "structured-bm25", "structured-hybrid", "structured-rerank",
)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def file_hash(path):
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def phase11_source(path):
    """The original verification implementation moved intact after the test run."""
    if path == "finlens/verification.py":
        return ROOT / "finlens/verification_v1.py"
    return ROOT / path


def labels(split):
    path = ROOT / "eval" / f"{split}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


def context_ids(ids, evidence):
    """Precision counts accepted pages. Recall counts requirements met at least once."""
    accepted = {}
    for index, group in enumerate(evidence):
        for item in [group, *group.get("alternatives", [])]:
            key = f"{group['document_id']}#{item['page']}"
            accepted[key] = f"group-{index}"
    if not accepted or len(ids) != len(set(ids)) or not ids:
        raise ValueError("Expected nonempty evidence and unique retrieved pages")
    matched = [accepted.get(key, key) for key in ids]
    return (ids, sorted(accepted)), (matched, sorted(set(accepted.values())))


def check_pairing(rows, results):
    if len({r["model"] for r in results}) < 2:
        raise ValueError("Expected at least two models")
    models = {r["model"] for r in results}
    if set(r["id"] for r in results) != set(rows):
        raise ValueError("Question IDs differ")
    for key in rows:
        pair = [r for r in results if r["id"] == key]
        if (len(pair) != len(models) or {r["model"] for r in pair} != models
                or len({r["input_sha256"] for r in pair}) != 1):
            raise ValueError(f"Unpaired responses for {key}")


class Metrics:
    def __init__(self, vectors):
        # No telemetry, model downloads, network judges or remote tracing.
        os.environ.update(RAGAS_DO_NOT_TRACK="true", HF_HUB_OFFLINE="1",
                          HF_DATASETS_OFFLINE="1", LANGSMITH_TRACING="false",
                          LANGCHAIN_TRACING_V2="false")
        from ragas import SingleTurnSample
        from ragas.metrics import IDBasedContextPrecision, IDBasedContextRecall
        from ragas.metrics.collections import SemanticSimilarity
        from ragas.embeddings.base import BaseRagasEmbedding

        class CachedBGE(BaseRagasEmbedding):
            def embed_text(self, text, **kwargs):
                return vectors[text]

            async def aembed_text(self, text, **kwargs):
                return self.embed_text(text)

        self.sample = SingleTurnSample
        self.precision = IDBasedContextPrecision()
        self.recall = IDBasedContextRecall()
        self.similarity = SemanticSimilarity(embeddings=CachedBGE())

    async def contexts(self, ids, evidence):
        values = []
        for metric, (retrieved, reference) in zip((self.precision, self.recall),
                                                  context_ids(ids, evidence), strict=True):
            sample = self.sample(retrieved_context_ids=retrieved, reference_context_ids=reference)
            values.append(round(float(await metric.single_turn_ascore(sample)), 6))
        return values


def average(rows, field):
    scores = [r[field] for r in rows if r.get(field) is not None]
    return round(mean(scores), 6) if scores else None


async def retrieval(metrics, dev):
    output = {}
    split_hash = file_hash(ROOT / "eval/dev.jsonl")
    manifest = file_hash(ROOT / "data/manifest.json")
    for name in SNAPSHOTS:
        run = read(RESULTS / f"{name}-v1-dev.json")
        if (run["split"] != "dev" or run["split_sha256"] != split_hash
                or run["settings"]["manifest_sha256"] != manifest):
            raise ValueError(f"Snapshot does not match the current benchmark: {name}")
        scores = {}
        for item in run["results"]:
            uid = item["id"]
            row = dev[uid]
            if uid in scores or item["question"] != row["question"] or len(item["top_5"]) != 5:
                raise ValueError(f"Invalid result: {name} {uid}")
            ids = [f"{hit['document_id']}#{hit['page']}" for hit in item["top_5"]]
            precision, recall = await metrics.contexts(ids, row["evidence"])
            ranks = item["group_ranks"].values()
            coverage = sum(rank is not None and rank <= 5 for rank in ranks) / len(ranks)
            if (recall != round(coverage, 6) or (recall == 1) != item["all_at_5"]
                    or (precision > 0) != item["hit_at_5"]):
                raise ValueError(f"Ragas disagrees with the page audit for {uid}")
            scores[uid] = dict(precision=precision, recall=recall)
        if scores.keys() != dev.keys():
            raise ValueError("Incomplete retrieval report")
        output[name] = dict(precision_at_5=average(scores.values(), "precision"),
                            recall_at_5=average(scores.values(), "recall"), scores=scores)
    return output


def generation_summary(rows, results):
    check_pairing(rows, results)
    output = {}
    for model in sorted({r["model"] for r in results}):
        records = [r for r in results if r["model"] == model]
        positive = [r for r in records if rows[r["id"]]["answer"] is not None]
        negative = [r for r in records if rows[r["id"]]["answer"] is None]
        answered = [r for r in positive if r["status"] == "answered"]
        output[model] = dict(
            answerable=len(positive), answered=len(answered),
            unsupported=len(negative),
            unsupported_outcomes={s: sum(r["status"] == s for r in negative)
                                  for s in ("answered", "abstained", "withheld", "error")},
            errors=sum(r["status"] == "error" for r in records),
            answered_only={key: average(answered, key) for key in
                           ("semantic_similarity", "figure_recall", "citation_precision", "citation_recall")},
            results=records,
        )
    return output


async def generation(metrics, rows, results):
    scored = []
    for record in results:
        item = record.copy()
        row = rows[item["id"]]
        if row["answer"] is not None and item["status"] == "answered":
            item["citation_precision"], item["citation_recall"] = await metrics.contexts(
                item["citations"], row["evidence"])
            result = await metrics.similarity.ascore(reference=row["answer"], response=item["response"])
            item["semantic_similarity"] = round(float(result.value), 6)
        scored.append(item)
    return generation_summary(rows, scored)


async def evaluate(bundle=None):
    dev = labels("dev")
    metrics = Metrics(bundle["vectors"] if bundle else {})
    report = dict(ragas=version("ragas"), dev_sha256=file_hash(ROOT / "eval/dev.jsonl"),
                  retrieval=await retrieval(metrics, {r["id"]: r for r in dev}))
    if bundle:
        rows = labels("abstain") + [r for r in dev if bundle["full"] or r["id"] in {"FL-001", "FL-016"}]
        data = json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()
        if sha256(data).hexdigest() != bundle["labels_sha256"]:
            raise ValueError("Answer labels changed since export")
        report.update(mode="full" if bundle["full"] else "pilot", embedding=bundle["embedding"],
                      prompt_hash=bundle["prompt_hash"], labels_sha256=bundle["labels_sha256"],
                      generation=await generation(metrics, {r["id"]: r for r in rows}, bundle["results"]))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrieval-only", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / ".local/phase-8.json")
    args = parser.parse_args()
    report = asyncio.run(evaluate(None if args.retrieval_only else read(BUNDLE)))
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf8")
    for name, run in report["retrieval"].items():
        print(name, run["precision_at_5"], run["recall_at_5"])
    for name, run in report.get("generation", {}).items():
        print(name, run["answered_only"], run["unsupported_outcomes"])
    if any(run["errors"] for run in report.get("generation", {}).values()):
        raise SystemExit(1)
