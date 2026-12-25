"""Local generation and offline replay for a small grounding regression set."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from .ask import INSTRUCTIONS, SCHEMA, assess, checked_claims, evidence
from .dense import LOCAL, ROOT
from .providers import ProviderError, configure, generate
from .verification import MODEL, THRESHOLD

CACHE = LOCAL / "verification"
CONTROLS = {"FL-001", "FL-016"}


def cases():
    for split in ("abstain", "dev"):
        path = ROOT / "eval" / f"{split}.jsonl"
        for line in path.read_text(encoding="utf8").splitlines():
            row = json.loads(line)
            if split == "abstain" or row["id"] in CONTROLS:
                yield row


def fingerprint():
    return sha256(json.dumps([INSTRUCTIONS, SCHEMA], sort_keys=True).encode()).hexdigest()


def collect(retry=False):
    provider, = configure()
    CACHE.mkdir(parents=True, exist_ok=True)
    for row in cases():
        key = row["id"]
        path = CACHE / f"{key}.json"
        if retry and path.exists() and "error" not in json.loads(path.read_text(encoding="utf8")):
            continue
        print(f"Generating {key}", flush=True)
        question = row["question"]
        sources = evidence(question)
        prompt = json.dumps({"question": question, "sources": sources}, ensure_ascii=False)
        start = perf_counter()
        record = dict(id=key, question=question, model=provider.model, sources=sources,
                      prompt_hash=fingerprint())
        try:
            content, usage = generate(provider, INSTRUCTIONS, prompt, SCHEMA)
            record.update(content=content, usage=usage)
        except ProviderError as error:
            record["error"] = str(error)
        record["seconds"] = round(perf_counter() - start, 2)
        path.write_text(json.dumps(record, indent=2), encoding="utf8")
        print(key, record["seconds"], record.get("error", "saved"), flush=True)


def replay():
    rows = []
    for row in cases():
        record = json.loads((CACHE / f"{row['id']}.json").read_text(encoding="utf8"))
        if (record["prompt_hash"] != fingerprint() or record["question"] != row["question"]
                or record["id"] != row["id"]):
            raise ValueError("Stale response cache. Run with --collect.")
        item = dict(id=row["id"], model=record["model"], seconds=record["seconds"])
        if "error" in record:
            item.update(before="error", after="error", reason=record["error"])
        else:
            sources, content = record["sources"], record["content"]
            try:
                item["before"] = "answered" if checked_claims(content, sources) else "abstained"
            except ProviderError:
                item["before"] = "withheld"
            result = assess(row["question"], content, sources)
            item["after"] = result["status"]
            if result["status"] == "answered":
                item["claims"] = [{k: v for k, v in c.items() if k != "quote"}
                                  for c in result["claims"]]
            elif result["status"] in ("error", "withheld"):
                item["reason"] = result.get("error") or result["reason"]
        rows.append(item)
    return dict(verifier=MODEL, threshold=THRESHOLD, prompt_hash=fingerprint(), results=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--collect", action="store_true", help="Generate fresh local answers")
    mode.add_argument("--retry", action="store_true", help="Retry missing or failed generations")
    parser.add_argument("--output", type=Path, default=LOCAL / "verification-summary.json")
    args = parser.parse_args()
    if args.collect or args.retry:
        collect(args.retry)
    report = replay()
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    for result in report["results"]:
        print(result["id"], result["before"], "->", result["after"])
    if any(r["after"] == "error" for r in report["results"]):
        raise SystemExit(1)
