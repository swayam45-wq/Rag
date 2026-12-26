"""Score the locked test run in the isolated Ragas environment. No hosted clients."""
import argparse
import asyncio
from collections import Counter
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
from http.client import HTTPConnection
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import subprocess

from .metrics import score, summarize
from .providers import OLLAMA, post
from .ragas_eval import (ROOT, SNAPSHOTS, Metrics, average, check_pairing, file_hash,
                         generation, labels, phase11_source, read)

WORK = ROOT / ".local/phase-11"
LOCK = ROOT / "eval/phase-11-lock.json"


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)+"\n",
                         encoding="utf8")
    temporary.replace(path)


def check_inputs(bundle, lock, rows):
    if bundle["lock_sha256"] != file_hash(LOCK):
        raise ValueError("Provenance mismatch")
    if any(file_hash(phase11_source(path)) != checksum for path, checksum in lock["files"].items()):
        raise ValueError("A frozen file changed")
    if set(bundle["runs"]) != set(SNAPSHOTS) or len(rows) != 10:
        raise ValueError("Expected eight complete ten-question runs")
    if "results" not in bundle:
        return
    check_pairing(rows, bundle["results"])
    if {r["model"] for r in bundle["results"]} != set(lock["models"]):
        raise ValueError("Frozen model mismatch")
    expected = {r["id"]: r["top_5"] for r in bundle["runs"][lock["generation"]]["results"]}
    for record in bundle["results"]:
        uid = record["id"]
        sample = bundle["samples"][uid]
        pages = [f"{s['file'].removesuffix('.pdf')}#{s['page']}" for s in sample["sources"]]
        if (set(sample) != {"id", "question", "prompt_hash", "sources"}
                or record["input_sha256"] != digest(sample) or sample["id"] != uid
                or sample["prompt_hash"] != lock["prompt_hash"] or pages != expected[uid]
                or sample["question"] != rows[uid]["question"]
                or record["origin"] != "phase-11"
                or record["status"] not in ("answered", "abstained", "withheld")
                or (record["status"] == "answered" and not (record.get("response") and record.get("citations")))
                or (record["status"] != "answered" and ("response" in record or "citations" in record))
                or not set(record.get("citations", [])) <= set(pages)):
            raise ValueError(f"Unmatched evidence or invalid run: {uid}")


async def score_rankings(metrics, rows, runs):
    for name, run in runs.items():
        items = run["results"]
        if (len(items) != len(rows) or {r["id"] for r in items} != set(rows)
                or summarize(items) != run["overall"]
                or sum(r["all_quotes_at_5"] for r in items) != run["all_quotes_at_5"]):
            raise ValueError(f"Invalid ranking report: {name}")
        for item in items:
            if len(item["top_5"]) != 5:
                raise ValueError("Expected five pages")
            evidence = rows[item["id"]]["evidence"]
            pages = [(doc, int(page)) for doc, page in (s.rsplit("#", 1) for s in item["top_5"])]
            top = score(pages, evidence)
            actual = {k: v if v and v <= 5 else None for k, v in item["group_ranks"].items()}
            first = min((rank for rank in item["group_ranks"].values() if rank is not None), default=None)
            if (actual != top["group_ranks"] or top["hit_at_1"] != item["hit_at_1"]
                    or first != item["first_rank"] or item["reciprocal_rank"] != (1/first if first else 0)
                    or (item["all_quotes_at_5"] and not top["all_at_5"])):
                raise ValueError("Group ranks differ from retrieved pages")
            precision, recall = await metrics.contexts(item["top_5"], evidence)
            ranks = item["group_ranks"].values()
            coverage = sum(rank is not None and rank <= 5 for rank in ranks) / len(ranks)
            if (round(coverage, 6) != recall or (recall == 1) != item["all_at_5"]
                    or (precision > 0) != item["hit_at_5"]):
                raise ValueError(f"Inconsistent scores: {name} {item['id']}")
            item.update(precision=precision, recall=recall)
        run.update(precision_at_5=average(items, "precision"), recall_at_5=average(items, "recall"))
        print(name, run["precision_at_5"], run["recall_at_5"], flush=True)


class Vectors(dict):
    """Reuse app embeddings. Embed only new reverse questions on the app interpreter."""

    def __init__(self, stored, offline):
        super().__init__(stored)
        self.offline = offline

    def __missing__(self, text):
        path = WORK / "vectors" / (digest([file_hash(LOCK), text]) + ".json")
        if not path.exists():
            if self.offline:
                raise ValueError("Missing cached reverse-question vector")
            python = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            result = subprocess.run([str(python), "-m", "finlens.final_eval", "vector"], cwd=ROOT,
                                    input=json.dumps(text)+"\n", text=True, capture_output=True, check=True)
            save(path, json.loads(result.stdout))
        self[text] = read(path)
        return self[text]


def check_judge(lock):
    name = lock["judge"]
    with closing(HTTPConnection(OLLAMA, timeout=10)) as conn:
        conn.request("GET", "/api/tags")
        models = json.loads(conn.getresponse().read())["models"]
    info = post(OLLAMA, "/api/show", {"model": name})
    if (not any(m["name"] == name and m["digest"] == lock["ollama"][name] for m in models)
            or not info.get("model_info") or info.get("remote_host") or info.get("remote_model")):
        raise ValueError("The pinned local judge is unavailable")


def local_judge(lock, offline):
    from ragas.llms.base import InstructorBaseRagasLLM

    class Judge(InstructorBaseRagasLLM):
        def generate(self, prompt, response_model):
            schema = response_model.model_json_schema()
            if response_model.__name__ == "NLIStatementOutput":
                n = len(self.statements)
                schema["properties"]["statements"].update(minItems=n, maxItems=n)
                fields = schema["$defs"]["StatementFaithfulnessAnswer"]["properties"]
                fields["verdict"]["enum"] = [0, 1]
                fields["statement"]["enum"] = list(dict.fromkeys(self.statements))
            elif response_model.__name__ == "AnswerRelevanceOutput":
                schema["properties"]["noncommittal"]["enum"] = [0, 1]
            body = dict(model=lock["judge"], stream=False, think=False, keep_alive="3m",
                        messages=[dict(role="user", content=prompt)],
                        format=schema,
                        options=dict(temperature=0, num_ctx=6144, num_predict=1024))
            key = digest([lock["ollama"][lock["judge"]], body])
            path = WORK / "judgments" / f"{key}.json"
            if path.exists():
                result = response_model.model_validate(read(path))
            else:
                if offline:
                    raise ValueError("Missing cached Ragas judgment")
                print("  Local judge", response_model.__name__, flush=True)
                output = post(OLLAMA, "/api/chat", body)
                if not output.get("done") or output.get("done_reason") == "length":
                    raise ValueError("Incomplete judge output")
                result = response_model.model_validate_json(output["message"]["content"])
            if hasattr(result, "noncommittal"):
                if not result.question.strip() or result.noncommittal not in (0, 1):
                    raise ValueError("Invalid reverse question")
                self.question = result.question
            elif response_model.__name__ == "StatementGeneratorOutput":
                if not result.statements or any(not item.strip() for item in result.statements):
                    raise ValueError("No atomic statements")
                self.statements = result.statements
            else:
                if (Counter(s.statement for s in result.statements) != Counter(self.statements)
                        or any(s.verdict not in (0, 1) for s in result.statements)):
                    raise ValueError("Incomplete or invalid faithfulness judgments")
                self.verdicts = [s.verdict for s in result.statements]
            if not path.exists():
                save(path, result.model_dump())
            return result

        async def agenerate(self, prompt, response_model):
            return self.generate(prompt, response_model)

    return Judge()


async def score_answers(metrics, rows, bundle, lock, offline, answers_only=False):
    from ragas.metrics.collections import AnswerRelevancy, Faithfulness

    runs = await generation(metrics, rows, bundle["results"])
    if not offline:
        check_judge(lock)
    judge = local_judge(lock, offline)
    faith = Faithfulness(llm=judge)
    relevance = AnswerRelevancy(llm=judge, embeddings=metrics.similarity.embeddings,
                                strictness=lock["strictness"])
    for model, run in runs.items():
        outcomes = Counter(r["status"] for r in run["results"])
        run["outcomes"] = {key: outcomes[key] for key in ("answered", "abstained", "withheld", "error")}
        blocked = []
        for item in run["results"]:
            uid = item["id"]
            text = item.get("response")
            if item["status"] == "withheld" and not answers_only:
                text = bundle["drafts"].get(model, {}).get(uid)
            if not text:
                continue
            print("Scoring", model, uid, item["status"], flush=True)
            sources = bundle["samples"][uid]["sources"]
            contexts = [f"{s['company']} FY{s['fiscal_year']} p. {s['page']}\n{s['passage']}" for s in sources]
            args = dict(user_input=rows[uid]["question"], response=text)
            f = float((await faith.ascore(**args, retrieved_contexts=contexts)).value)
            r = float((await relevance.ascore(**args)).value)
            if not (math.isfinite(f) and math.isfinite(r)):
                raise ValueError("Missing judge score")
            scores = dict(faithfulness=round(f, 6), answer_relevancy=round(r, 6),
                          statements=len(judge.verdicts), supported=sum(judge.verdicts))
            if item["status"] == "answered":
                item.update(**scores, reverse_question=judge.question)
            else:
                item["blocked_draft_metrics"] = scores
                blocked.append(scores)
            print(" ", f, r, flush=True)
        run["blocked_drafts"] = dict(count=len(bundle["drafts"].get(model, {})), scored=len(blocked))
        for field in ("faithfulness", "answer_relevancy"):
            run["answered_only"][field] = average(run["results"], field)
            run["blocked_drafts"][field] = average(blocked, field)
        # The held-out test contains no negative controls.
        for key in ("unsupported", "unsupported_outcomes"):
            del run[key]
    if not offline:
        check_judge(lock)
    return runs


async def audit_published(path):
    """Recompute page metrics and aggregate checks from a public report alone."""
    report, lock = read(path), read(LOCK)
    rows = {r["id"]: r for r in labels("test")}
    if (report["split"] != "test" or report["questions"] != len(rows)
            or report["lock_sha256"] != file_hash(LOCK)
            or file_hash(ROOT / "eval/test.jsonl") != lock["files"]["eval/test.jsonl"]
            or set(report["retrieval"]) != set(lock["settings"])):
        raise ValueError("Report and test lock differ")
    runs = deepcopy(report["retrieval"])
    await score_rankings(Metrics({}), rows, runs)
    if report["retrieval"] != runs:
        raise ValueError("Published retrieval metrics differ from the page audit")
    if "generation" not in report:
        return
    if (set(report["generation"]) != set(lock["models"]) or report["pipeline"] != lock["generation"]
            or report["judge"] != lock["judge"] or report["strictness"] != lock["strictness"]):
        raise ValueError("Generation settings differ")
    records = []
    for model, run in report["generation"].items():
        items = run["results"]
        records.extend(items)
        counts = Counter(item["status"] for item in items)
        if (set(counts) - {"answered", "abstained", "withheld"}
                or any(item["model"] != model or item["origin"] != "phase-11" for item in items)
                or any(item["status"] != "answered" and ("response" in item or "citations" in item)
                       for item in items)
                or any(item["status"] != "withheld" and "blocked_draft_metrics" in item for item in items)
                or counts != Counter(run["outcomes"]) or run["answered"] != counts["answered"]
                or run["errors"] != counts["error"] or run["answerable"] != len(rows)):
            raise ValueError("Published generation counts disagree")
        accepted = [item for item in items if item["status"] == "answered"]
        blocked = [item["blocked_draft_metrics"] for item in items if "blocked_draft_metrics" in item]
        if (any(average(accepted, key) != value for key, value in run["answered_only"].items())
                or run["blocked_drafts"]["count"] > counts["withheld"]
                or run["blocked_drafts"].get("scored", run["blocked_drafts"]["count"]) != len(blocked)
                or any(average(blocked, key) != run["blocked_drafts"][key]
                       for key in ("faithfulness", "answer_relevancy"))):
            raise ValueError("Published answer averages disagree")
        for item in accepted + blocked:
            if (not 0 <= item["supported"] <= item["statements"] or not item["statements"]
                    or item["faithfulness"] != round(item["supported"]/item["statements"], 6)):
                raise ValueError("Statement counts disagree with faithfulness")
        print(model, run["outcomes"])
    check_pairing(rows, records)


async def evaluate(retrieval_only, offline, answers_only=False):
    lock = read(LOCK)
    rows = {r["id"]: r for r in labels("test")}
    bundle = read(WORK / ("rankings.json" if retrieval_only else "inputs.json"))
    check_inputs(bundle, lock, rows)
    metrics = Metrics(Vectors(bundle.get("vectors", {}), offline))
    await score_rankings(metrics, rows, bundle["runs"])
    report = dict(split="test", questions=len(rows), lock_sha256=bundle["lock_sha256"],
                  ragas=version("ragas"), retrieval=bundle["runs"])
    if not retrieval_only:
        report.update(judge=lock["judge"], strictness=lock["strictness"],
                      pipeline=lock["generation"],
                      generation=await score_answers(metrics, rows, bundle, lock, offline, answers_only))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrieval-only", action="store_true")
    parser.add_argument("--answers-only", action="store_true", help="Skip extra judgments on blocked drafts.")
    parser.add_argument("--offline", action="store_true", help="Use only previously saved judge responses.")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--audit", type=Path, help="Check saved page metrics and counts without inference.")
    args = parser.parse_args()
    if args.audit:
        asyncio.run(audit_published(args.audit))
        raise SystemExit(0)
    filename = "retrieval.json" if args.retrieval_only else "report.json"
    save(args.output or WORK / filename, asyncio.run(evaluate(args.retrieval_only, args.offline, args.answers_only)))
