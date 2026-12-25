"""Fetch or audit the frozen FinLens Phase 1 corpus. Run from any directory."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(content):
    return hashlib.sha256(content).hexdigest()


def fetch(reports):
    RAW.mkdir(parents=True, exist_ok=True)
    failures = []
    last_request = {}
    for report in reports:
        path = RAW / report["file"]
        url = report["url"]
        try:
            if path.exists():
                require(digest(path.read_bytes()) == report["sha256"],
                        f"{path} differs from the manifest. Move it aside before retrying.")
                continue
            host = url.split("/")[2]
            if host in last_request:
                time.sleep(max(0, last_request[host] + 15 - time.monotonic()))
            print(f"Fetching {path.name}", flush=True)
            last_request[host] = time.monotonic()
            with urlopen(url, timeout=90) as response:
                content = response.read()
            require(digest(content) == report["sha256"], f"Unexpected PDF version at {url}")
            temp = path.with_suffix(".part")
            temp.write_bytes(content)
            temp.replace(path)
        except (OSError, ValueError) as error:
            failures.append(f"{path.name}: {error}")
    if failures:
        raise SystemExit("\n".join(failures) + "\nRetry later with --fetch. Verified files are reused.")


def validate(reports):
    import pymupdf

    expected = {f"{symbol}-{year}" for symbol in ("AAPL","AMZN","GOOG","MSFT","NVDA")
                for year in range(2022, 2025)}
    require(len(reports) == 15 and {r["id"] for r in reports} == expected, "Wrong corpus")
    paths = {}
    for r in reports:
        key = r["id"]
        path = RAW / r["file"]
        require(path.is_file(), f"Missing {path}. Run with --fetch.")
        require(digest(path.read_bytes()) == r["sha256"], f"Checksum mismatch: {path}")
        with pymupdf.open(path) as doc:
            require(len(doc) == r["pages"], f"Wrong page count: {key}")
        paths[key] = path

    ids, questions, used, categories = set(), set(), set(), Counter()
    page_text = {}
    citations = 0
    for split, count in (("dev", 20), ("test", 10), ("abstain", 5)):
        lines = (ROOT / "eval" / f"{split}.jsonl").read_text(encoding="utf8").splitlines()
        require(len(lines) == count, f"Wrong size: {split}")
        for line in lines:
            row = json.loads(line)
            uid, kind = row["id"], row["category"]
            question = " ".join(row["question"].casefold().split())
            require(uid and uid not in ids and question and question not in questions,
                    f"Duplicate or missing question/ID: {uid}")
            ids.add(uid)
            questions.add(question)
            groups = row["evidence"]
            if split == "abstain":
                require(kind == "abstain" and row["answer"] is None and groups == []
                        and row["reason"].strip(), f"Bad abstention: {uid}")
                continue
            categories[kind] += 1
            required = 2 if kind == "comparison" else 1
            require(row["answer"].strip() and len(groups) == required
                    and len({g["document_id"].split("-")[0] for g in groups}) == required,
                    f"Invalid answer or evidence groups: {uid}")
            for group in groups:
                key = group["document_id"]
                used.add(key)
                seen = set()
                with pymupdf.open(paths[key]) as doc:
                    for item in [group, *group.get("alternatives", [])]:
                        page = item["page"]
                        label = f"{uid} {key} p{page}"
                        require(1 <= page <= len(doc) and page not in seen, label)
                        seen.add(page)
                        if (key, page) not in page_text:
                            text = doc[page - 1].get_text(sort=True)
                            page_text[key, page] = " ".join(text.split())
                        require(item["quotes"], f"No evidence: {label}")
                        for quote in item["quotes"]:
                            require(quote.strip() and quote in page_text[key, page],
                                    f"Missing quote: {label}: {quote}")
                        citations += 1
    require(used == expected, f"Missing coverage: {expected - used}")
    require(categories == dict(factual=8, semantic=6, keyword=5, table=5, comparison=6),
            f"Wrong question mix: {categories}")
    print(f"Verified {len(paths)} PDFs ({sum(r['pages'] for r in reports)} pages), "
          f"{len(ids)} questions and {citations} evidence references.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="Download missing reports first")
    args = parser.parse_args()
    manifest = json.loads((ROOT / "data/manifest.json").read_text(encoding="utf8"))
    if args.fetch:
        fetch(manifest)
    validate(manifest)
