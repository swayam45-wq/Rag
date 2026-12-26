"""Check the original PDF, financial scope and local textual entailment before display."""
from functools import lru_cache, partial
from hashlib import sha256
import json
import re
from threading import Lock

import numpy as np
import onnxruntime as ort
import pymupdf
from tokenizers import Tokenizer

from .dense import MANIFEST, ROOT, model_path
from .structured import structured_chunks

WEIGHTS = "onnx/model_quint8_avx2.onnx"
MODEL = dict(
    model="cross-encoder/nli-deberta-v3-xsmall",
    revision="a150876415327c80daeff35ca6f68f5ed8cf5c24",
    files={
        "tokenizer.json": "5124ef2ead1a10a717703bc436de7f353da76d6340e4587719b42b1693707964",
        WEIGHTS: "21b14751a95520953bfcc607ceeb617de7cbeaeb6d60f4c8966716c743985337",
    },
)
THRESHOLD = 0.75
REPORTS = {r["file"]: r for r in json.loads(MANIFEST.read_text(encoding="utf8"))}
ISSUERS = {r["company"].lower() for r in REPORTS.values()}
PDF_LOCK = Lock()  # Serialize PyMuPDF access with API page previews.


class Withheld(ValueError):
    """The model responded, but the evidence did not pass verification."""


class VerifierError(RuntimeError):
    """Verification could not run. Never convert this to a successful abstention."""


@lru_cache(maxsize=1)
def bge_tokenizer():
    return Tokenizer.from_file(model_path("tokenizer.json", False))


def pdf_passage(source):
    """Recreate this page's indexed passages from a checksum-verified PDF."""
    doc = REPORTS.get(source["file"])
    if not doc or any(source[k] != doc[k] for k in ("company", "fiscal_year")):
        raise Withheld("Unrecognized filing metadata.")
    number = source["page"]
    if type(number) is not int or not 1 <= number <= doc["pages"]:
        raise Withheld("Invalid PDF page.")
    data = (ROOT / "data/raw" / doc["file"]).read_bytes()
    if sha256(data).hexdigest() != doc["sha256"]:
        raise VerifierError("The local PDF differs from its manifest. Check the dataset.")
    with PDF_LOCK, pymupdf.open(stream=data, filetype="pdf") as pdf:
        page = pdf[number - 1].get_text(sort=True)
    for _, chunk in structured_chunks(bge_tokenizer(), page, doc["id"], number):
        if (source["passage"] == " ".join(chunk["text"].split())
                and source.get("section") == chunk.get("section")):
            return chunk["text"]
    raise Withheld("The indexed passage could not be traced to its PDF page.")


class Entailment:
    def __init__(self, fetch=False):
        path = partial(model_path, fetch=fetch, folder="nli", **MODEL)
        self.tokenizer = Tokenizer.from_file(path("tokenizer.json"))
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(path(WEIGHTS), options, providers=["CPUExecutionProvider"])

    def __call__(self, premise, claim):
        encoded = self.tokenizer.encode(premise, claim)
        if len(encoded.ids) > 512:
            raise Withheld("Evidence pair exceeds the verifier context.")
        inputs = dict(input_ids=np.array([encoded.ids], dtype=np.int64),
                      attention_mask=np.array([encoded.attention_mask], dtype=np.int64))
        logits = self.session.run(["logits"], inputs)[0][0]
        if logits.shape != (3,) or not np.isfinite(logits).all():
            raise VerifierError("Invalid verifier output.")
        # Published label order: contradiction, entailment, neutral.
        scores = np.exp(logits.astype(float) - logits.max())
        return float(scores[1] / scores.sum())


@lru_cache(maxsize=1)
def local_model():
    try:
        return Entailment()
    except Exception as exc:
        raise VerifierError("Run python -m finlens.verification to prepare the local verifier.") from exc


def words(text):
    return set(re.findall(r"[a-z0-9]+", text.casefold()))


def anchors(text):
    """Literal numbers, percentages and alphanumeric product codes, ignoring comma grouping."""
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text.casefold())
    text = re.sub(r"\bfy\s*(?=\d{4}\b)", "", text)
    text = re.sub(r"(?<=\d)\s+%", "%", text)
    return set(re.findall(r"\b[a-z]*\d+[a-z0-9]*(?:\.\d+)?%?", text))


def focused_passage(text, source, passage):
    required = anchors(text) - {str(source["fiscal_year"])}
    if not (any(a[0].isalpha() for a in required) and any(a[0].isdigit() for a in required)):
        return passage
    matches = [s for s in re.split(r"(?<=[.!?])\s+", passage) if required <= anchors(s)]
    return matches[0] if len(matches) == 1 else passage


def named_terms(text):
    """Conservatively retain capitalized names, product codes and mixed-case terms."""
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9]*", text)
    ignore = {"i", "fy", "pdf", "in", "of", "and", "for", "the", "to", "a", "an",
              "its", "according", "what", "which", "how", "who", "when", "why", "where",
              "was", "were", "did", "is", "are", "on", "at", "from", "during", "by",
              "it", "as", "their", "this", "that", "both", "while", "versus", "compared"}
    return {word.lower() for i, word in enumerate(tokens)
            if (any(c.isupper() or c.isdigit() for c in word[1:]) or (i and word[0].isupper()))
            and not re.fullmatch(r"FY\d{4}", word, re.I)
            and word.lower() not in ignore and len(word) > 1}


def scales(text):
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text.lower())
    return set(re.findall(r"\b(\d+(?:\.\d+)?)\s*(thousand|million|billion|trillion)\b", text))


def negatives(text):
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    return set(re.findall(r"(?:[-−]|\()\s*\$?\s*(\d+(?:\.\d+)?)(?![\d.])", text))


def check_scope(text, source, passage):
    company = source["company"].lower()
    if (words(text) & ISSUERS) - {company}:
        raise Withheld("The claim names a different issuer.")
    if named_terms(text) - words(passage) - {company}:
        raise Withheld("A named subject is missing from the passage.")
    if not scales(text) <= scales(passage):
        raise Withheld("The amount and scale do not match the passage.")
    if not negatives(text) <= negatives(passage):
        raise Withheld("The negative amount is unsupported.")
    for year in re.findall(r"\bFY\s*(\d{4})\b", text, re.I):
        if int(year) != source["fiscal_year"] and year not in words(passage):
            raise Withheld("The fiscal year is unsupported.")


def verify(question, claims, sources, *, entail=None, read_page=pdf_passage):
    """Validate every claim, then check coverage across the complete answer."""
    if not claims:
        return []
    lookup = {s["id"]: s for s in sources}
    cited = {claim["source"] for claim in claims}
    companies = {lookup[ref]["company"].lower() for ref in cited}
    if not (words(question) & ISSUERS) <= companies:
        raise Withheld("Missing evidence from a requested company.")
    years = set(re.findall(r"\bFY\s*(\d{4})\b", question, re.I))
    if years and any(str(lookup[ref]["fiscal_year"]) not in years for ref in cited):
        raise Withheld("A cited filing is outside the requested fiscal years.")
    passages = {ref: read_page(lookup[ref]) for ref in cited}
    available = set(companies)
    for ref, passage in passages.items():
        available.update(words(passage))
        available.add(str(lookup[ref]["fiscal_year"]))
    if (named_terms(question) | years) - available:
        raise Withheld("The passages do not cover all requested names or periods.")

    checked = []
    for claim in claims:
        source = lookup[claim["source"]]
        passage = focused_passage(claim["text"], source, passages[claim["source"]])
        check_scope(claim["text"], source, passage)
        premise = f"{source['company']} FY{source['fiscal_year']} report\n{passage}"
        try:
            confidence = (entail or local_model())(premise, claim["text"])
        except Withheld:
            raise
        except Exception as exc:
            raise VerifierError("Unable to check claim support. Run python -m finlens.verification.") from exc
        if not THRESHOLD <= confidence <= 1:
            raise Withheld("The verifier found insufficient support for a claim.")
        checked.append(dict(claim, entailment=round(confidence, 4)))
    return checked


if __name__ == "__main__":
    Entailment(fetch=True)
    print("Local passage verifier ready.")
