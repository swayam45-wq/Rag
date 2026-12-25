"""Compare two saved retrieval runs on identical documents and relevance labels."""
import argparse
import json
from pathlib import Path


def compare(before, after):
    if (before["split"], before["split_sha256"]) != (after["split"], after["split_sha256"]):
        raise ValueError("Different evaluation splits or labels")
    if before["settings"]["manifest_sha256"] != after["settings"]["manifest_sha256"]:
        raise ValueError("Different document manifests")
    runs = [before, after]
    left, right = [{r["id"]: r for r in run["results"]} for run in runs]
    if (left.keys() != right.keys() or len(left) != len(before["results"])
            or len(right) != len(after["results"])):
        raise ValueError("Missing or duplicated question IDs")

    names = [f"{r['settings']['collection']} ({r['settings'].get('method', 'dense')})" for r in runs]
    lines = [
        f"## Retrieval comparison ({before['split']})", "",
        f"| Metric | {names[0]} | {names[1]} |", "| --- | ---: | ---: |",
    ]

    def row(label, values):
        lines.append(f"| {label} | " + " | ".join(values) + " |")

    row("Pages", [str(r["index"]["indexed_pages"]) for r in runs])
    row("Chunks", [str(r["index"]["chunks"]) for r in runs])
    for metric in ("hit_at_1", "hit_at_5", "all_at_5"):
        row(metric, [f"{r['overall'][metric]['count']}/{len(left)} "
                     f"({r['overall'][metric]['rate']:.1%})" for r in runs])
    row("MRR", [f"{r['overall']['mrr']:.4f}" for r in runs])
    if all("all_quotes_at_5_count" in r for r in runs):
        row("All reference excerpts in winning passages (top 5)",
            [f"{r['all_quotes_at_5_count']}/{len(left)}" for r in runs])
    row("Median full ranking (ms)", [f"{r['median_full_ranking_ms']:.1f}" for r in runs])
    lines.extend(["", "### Coverage by question type", "",
                  "| Category | Questions | Hit@5 before | Hit@5 after | All@5 before | All@5 after |",
                  "| --- | ---: | ---: | ---: | ---: | ---: |"])
    for category in before["by_category"]:
        pair = [run["by_category"][category] for run in runs]
        row(category, [str(pair[0]["questions"])] + [
            str(entry[key]["count"]) for key in ("hit_at_5", "all_at_5") for entry in pair
        ])

    lines.extend(["", "### First matching page rank and top-five coverage changes", "",
                  "Each rank counts distinct PDF pages. All@5 requires every evidence group.",
                  "", "| ID | Before | After | Hit@5 change | All@5 change |",
                  "| --- | ---: | ---: | --- | --- |"])
    for uid in sorted(left):
        old, new = left[uid], right[uid]
        changes = []
        for key in ("hit_at_5", "all_at_5"):
            if old[key] == new[key]:
                changes.append("unchanged")
            else:
                changes.append("gained" if new[key] else "lost")
        row(uid, [str(r["first_rank"] or "missing") for r in (old, new)] + changes)
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = compare(*(json.loads(path.read_text(encoding="utf8"))
                       for path in (args.before, args.after)))
    if args.output:
        args.output.write_text(report, encoding="utf8")
    else:
        print(report, end="")


if __name__ == "__main__":
    main()
