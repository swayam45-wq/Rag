"""Compare both verifier versions on identical cached answers without inference by a generator."""
import argparse
from contextlib import nullcontext
from pathlib import Path

from . import benchmark
from .final_eval import generation_rows, write
from .ragas_eval import RESULTS, file_hash, labels, read
from .verification import THRESHOLD, original_verification


def compare():
    reports = {phase: read(RESULTS / f"phase-{phase}.json") for phase in (8, 11)}
    groups = {"test_replay": generation_rows(), "unsupported": labels("abstain"),
              "controls": [r for r in benchmark.dataset() if r["answer"] is not None]}
    report = dict(threshold=THRESHOLD, verifier_sha256=file_hash(Path(__file__).with_name("verification.py")))
    for group, rows in groups.items():
        published = reports[11 if group == "test_replay" else 8]["generation"]
        results = []
        for row in rows:
            uid = row["id"]
            sample = benchmark.validate_input(read(benchmark.RUNS / f"{uid}-input.json"), row)
            for model in benchmark.DEFAULT_MODELS:
                cached = read(benchmark.response_path(uid, model))
                saved = next(item for item in published[model]["results"] if item["id"] == uid)
                if saved["input_sha256"] != benchmark.digest(sample):
                    raise ValueError(f"Evidence differs from the published run for {uid}")
                outcome = dict(id=uid, model=model)
                for key, context in (("before", original_verification()), ("after", nullcontext())):
                    with context:
                        result = benchmark.prepare_score(row, sample, model, cached)
                    if result["status"] == "error" or (key == "before" and result["status"] != saved["status"]):
                        raise ValueError(f"Failed to replay {uid} {model}")
                    outcome[key] = result["status"]
                results.append(outcome)
        report[group] = dict(attempts=len(results), results=results,
                             before=sum(r["before"] == "answered" for r in results),
                             after=sum(r["after"] == "answered" for r in results))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=benchmark.LOCAL / "verifier-replay.json")
    args = parser.parse_args()
    report = compare()
    for name in ("test_replay", "unsupported", "controls"):
        group = report[name]
        print(name, group["before"], "->", group["after"], "of", group["attempts"])
    write(args.output, report)
