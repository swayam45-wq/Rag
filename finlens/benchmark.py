"""Collect paired local responses. Never sends data to a hosted provider."""
import argparse
from hashlib import sha256
import json
from time import perf_counter

from .ask import INSTRUCTIONS, SCHEMA, assess, evidence
from .dense import LOCAL, ROOT, MODEL, REVISION, Encoder
from .providers import Provider, ProviderError, generate
from .verification import anchors
from .verify_eval import CACHE, cases, fingerprint

RUNS = LOCAL / "benchmark"
DEFAULT_MODELS = ("mistral:latest", "llama3:latest")


def dataset(full=False):
    if not full:
        return list(cases())
    return [json.loads(line) for split in ("abstain", "dev")
            for line in (ROOT / "eval" / f"{split}.jsonl").read_text(encoding="utf8").splitlines()]


def digest(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    return sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def validate_input(record, row):
    if (record["id"] != row["id"] or record["question"] != row["question"]
            or record["prompt_hash"] != fingerprint()):
        raise ValueError(f"Stale generation inputs for {row['id']}")
    return {k: record[k] for k in ("id", "question", "sources", "prompt_hash")}


def response_path(key, model):
    return RUNS / f"{key}-{digest(model)[:16]}.json"


def prepare(row):
    key = row["id"]
    previous = CACHE / f"{key}.json"
    path = RUNS / f"{key}-input.json"
    if path.exists():
        inputs = validate_input(read(path), row)
    elif previous.exists():
        inputs = validate_input(read(previous), row)
    else:
        inputs = dict(id=key, question=row["question"], sources=evidence(row["question"]),
                      prompt_hash=fingerprint())
    path.write_text(json.dumps(inputs), encoding="utf8")
    return inputs


def collect(rows, models, *, origin="phase-8"):
    RUNS.mkdir(parents=True, exist_ok=True)
    inputs = [prepare(row) for row in rows]
    failures = []
    for model in models:
        provider = Provider("local", model)
        for sample in inputs:
            key = sample["id"]
            dest = response_path(key, model)
            record = dict(model=model, input_sha256=digest(sample))
            if dest.exists():
                saved = read(dest)
                if (saved.get("input_sha256") == record["input_sha256"]
                        and saved.get("model") == model and "content" in saved):
                    continue
            previous = CACHE / f"{key}.json"
            cached = read(previous) if previous.exists() else {}
            if (cached.get("model") == model and "content" in cached
                    and validate_input(cached, sample) == sample):
                record.update(content=cached["content"], usage=cached["usage"],
                              seconds=cached["seconds"], origin="phase-7")
            else:
                print(f"Generating {model} {key}", flush=True)
                prompt = json.dumps({"question": sample["question"], "sources": sample["sources"]},
                                    ensure_ascii=False)
                start = perf_counter()
                try:
                    content, usage = generate(provider, INSTRUCTIONS, prompt, SCHEMA)
                    record.update(content=content, usage=usage)
                except ProviderError as error:
                    record["error"] = str(error)
                    failures.append(f"{key} {model}: {error}")
                record.update(seconds=round(perf_counter() - start, 2), origin=origin)
            temp = dest.with_suffix(".tmp")
            temp.write_text(json.dumps(record), encoding="utf8")
            temp.replace(dest)
            print(key, model, record.get("error", record["origin"]), flush=True)
    if failures:
        raise SystemExit("\n".join(failures))


def prepare_score(row, sample, model, record):
    if record["model"] != model or record["input_sha256"] != digest(sample):
        raise ValueError(f"Model or evidence mismatch: {row['id']} {model}")
    result = dict(id=row["id"], model=model, input_sha256=record["input_sha256"],
                  origin=record["origin"], usage=record.get("usage"))
    if "error" in record:
        return dict(result, raw="error", status="error")
    content = record["content"]
    try:
        parsed = json.loads(content)["claims"]
        result["raw"] = "abstained" if parsed == [] else "claims"
    except (ValueError, TypeError, KeyError):
        result["raw"] = "invalid"
    response = assess(row["question"], content, sample["sources"])
    result["status"] = response["status"]
    if record["origin"] == "phase-11" and response.get("reason"):
        result["reason"] = response["reason"]
    if response["status"] == "answered":
        claims = response["claims"]
        text = " ".join(c["text"] for c in claims)
        result["response"] = text
        result["citations"] = sorted({f"{c['file'][:-4]}#{c['page']}" for c in claims})
        result["corrected_ids"] = sum("corrected_from" in c for c in claims)
        numbers = {a for a in anchors(row["answer"] or "") if a[0].isdigit()}
        if numbers:
            result["figure_recall"] = len(numbers & anchors(text)) / len(numbers)
    return result


def export(rows, models, *, full=False):
    """Verify in the main environment. Keep passages and embedding vectors local."""
    results = []
    vectors = {}
    encoder = Encoder()
    for row in rows:
        sample = validate_input(read(RUNS / f"{row['id']}-input.json"), row)
        for model in models:
            result = prepare_score(row, sample, model, read(response_path(row["id"], model)))
            results.append(result)
            if row["answer"] and result["status"] == "answered":
                for text in (row["answer"], result["response"]):
                    if text not in vectors:
                        ids = encoder.tokenizer.encode(text).ids
                        if len(ids) > 512:
                            raise ValueError("Answer exceeds BGE's token limit")
                        vectors[text] = encoder.embed([ids])[0].tolist()
    bundle = dict(results=results, vectors=vectors, labels_sha256=digest(rows),
                  prompt_hash=fingerprint(), full=full, embedding=dict(model=MODEL, revision=REVISION))
    (RUNS / "scores-input.json").write_text(json.dumps(bundle, allow_nan=False), encoding="utf8")
    print(f"Prepared {len(results)} local model outputs for Ragas.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="Use all dev and abstention questions")
    parser.add_argument("--export", action="store_true", help="Validate and export cached runs offline")
    args = parser.parse_args()
    rows = dataset(args.full)
    if args.export:
        export(rows, DEFAULT_MODELS, full=args.full)
    else:
        collect(rows, DEFAULT_MODELS)
