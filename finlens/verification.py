"""Verify claims against a narrow, unambiguous span of the original PDF passage."""
from contextlib import contextmanager
from contextvars import ContextVar
import re

from . import verification_v1 as original
from .verification_v1 import (
    MODEL, PDF_LOCK, REPORTS, THRESHOLD, Entailment, VerifierError, Withheld,
    anchors, check_scope, local_model, named_terms, pdf_passage, words,
)

_original = ContextVar("phase11_verification", default=False)


@contextmanager
def original_verification():
    """Keep frozen benchmark replay isolated from concurrent application requests."""
    token = _original.set(True)
    try:
        yield
    finally:
        _original.reset(token)


# Avoid breaking decimals, initials, and legal names such as Acme, Inc. (Acme).
_BOUNDARY = re.compile(
    r"(?:(?<!\bInc\.)(?<!\bCorp\.)(?<!\bLtd\.)(?<!\b[A-Z]\.)(?<!\bNo\.)"
    r"(?<=[.!?])\s+(?=[A-Z0-9$“\"(•])|(?<=\.)\s+(?=On\b))", re.ASCII
)
# Units must be checked against the matching fact, not used as a reason to
# extend the span into an unrelated sentence with the same number.
_STOP = set("about according also and are for from has have its more our than that the their "
            "this through total was were which with year fiscal report reported "
            "thousand million billion trillion".split())


def focused_passage(text, source, passage):
    """Choose evidence by words and anchors before NLI, never by the highest NLI score."""
    sentences = _BOUNDARY.split(passage)
    if len(sentences) < 2:
        return passage
    company = source["company"].casefold()
    year = str(source["fiscal_year"])
    required = anchors(text)
    if re.search(rf"\bFY\s*{year}\b", text, re.I) and year not in anchors(passage):
        required.discard(year)
    names = named_terms(text) - {company}
    shared = {w for w in words(text) & words(passage)
              if w.isalpha() and len(w) >= 3 and w not in _STOP and w != company}
    # No numerical or identifying detail means context is especially important.
    if not (required or names) or not (shared or names):
        return passage

    # Preserve every matching content word, amount, date and subject. Do not
    # splice nonadjacent sentences or break up the headings and rows of tables.
    if re.search(r"(?m)^\s*(?:\d{4}\s+){2}", passage):
        return passage
    for size in (1, 2):
        matches = []
        for i in range(len(sentences) - size + 1):
            segment = " ".join(sentences[i:i + size])
            if (required <= anchors(segment) and (names | shared) <= words(segment)):
                matches.append(segment)
        if matches:
            if len(matches) != 1:
                return passage
            candidate = matches[0]
            # Only narrow when the same issuer, scale, sign and date checks still pass.
            check_scope(text, source, candidate)
            return candidate
    return passage


def verify(question, claims, sources, *, entail=None, read_page=pdf_passage):
    """Reuse the established PDF, scope, coverage and all-claims checks."""
    if _original.get():
        return original.verify(question, claims, sources, entail=entail, read_page=read_page)

    filings = {f"{s['company']} FY{s['fiscal_year']} report": s for s in sources}

    def score(premise, text):
        header, _, passage = premise.partition("\n")
        source = filings[header]
        span = focused_passage(text, source, passage)
        if span != passage:
            # The filing date is metadata. Avoid duplicating it as an event
            # date when the claim and the supporting text already give a year.
            if re.search(r"\bFY\s*\d{4}\b", text, re.I) and str(source["fiscal_year"]) in anchors(span):
                header = f"{source['company']} reported:"
            span = span.replace("’", "'")
            text = text.replace("’", "'")
        return (entail or local_model())(f"{header}\n{span}", text)

    return original.verify(question, claims, sources, entail=score, read_page=read_page)


if __name__ == "__main__":
    Entailment(fetch=True)
    print("Local passage verifier ready.")
