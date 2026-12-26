"""Local HTTP interface to the same retrieval and verification pipeline as the CLI."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, asynccontextmanager
from hashlib import sha256
import logging
import os
from pathlib import Path
from threading import Lock
from typing import Literal

import pymupdf
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from .ask import answer, open_search
from .dense import ROOT, InvalidQuestion
from .providers import HOSTED, ProviderError, configure, installed_models
from .verification import PDF_LOCK, REPORTS, local_model

log = logging.getLogger(__name__)
DOCUMENTS = {doc["id"]: doc for doc in REPORTS.values()}
RAW = ROOT / "data/raw"
WEB = ROOT / "web"


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=2000)
    document_ids: list[str] | None = Field(default=None, min_length=1, max_length=len(DOCUMENTS))

    @model_validator(mode="after")
    def check_scope(self):
        if self.document_ids and not set(self.document_ids) <= DOCUMENTS.keys():
            raise ValueError("Unknown filing in scope")
        return self


class Ask(Question):
    provider: Literal["local", "gpt", "claude", "compare"] = "local"
    local_model: str | None = Field(default=None, min_length=1, max_length=160)
    second_local_model: str | None = Field(default=None, min_length=1, max_length=160)
    allow_paid: StrictBool = False

    @model_validator(mode="after")
    def check_selection(self):
        if self.local_model is not None and self.provider != "local":
            raise ValueError("local_model requires the local provider")
        if self.second_local_model and (not self.local_model or self.local_model == self.second_local_model):
            raise ValueError("Choose two different local models")
        return self


class Document(BaseModel):
    id: str
    file: str
    company: str
    fiscal_year: int
    pages: int
    url: str
    pdf_url: str


class Source(BaseModel):
    id: int
    document_id: str
    company: str
    fiscal_year: int
    file: str
    page: int
    section: str | None
    passage: str
    pdf_url: str


class Claim(BaseModel):
    text: str
    source: int
    quote: str
    file: str
    page: int
    corrected_from: int | None = None
    entailment: float


class Answer(BaseModel):
    provider: str
    model: str
    status: Literal["answered", "abstained", "withheld", "error"]
    claims: list[Claim] = Field(default_factory=list)
    reason: str | None = None
    error: str | None = None
    generation_ms: int
    verification_ms: int | None = None
    usage: dict[str, int | None] | None = None


class SearchResult(BaseModel):
    question: str
    sources: list[Source]


class AnswerResult(SearchResult):
    answers: list[Answer]


@asynccontextmanager
async def lifespan(app):
    # Qdrant takes an exclusive directory lock. SQLite must stay on the thread
    # that opened it, including during shutdown.
    with ThreadPoolExecutor(max_workers=1) as worker:
        stack = ExitStack()
        app.state.worker = worker
        app.state.generating = Lock()
        app.state.search = None
        app.state.verifier = False
        try:
            try:
                app.state.search = worker.submit(stack.enter_context, open_search()).result()
            except Exception:
                log.exception("Structured search unavailable. Check the index and restart.")
            try:
                local_model()
                app.state.verifier = True
            except RuntimeError:
                log.exception("Verifier unavailable. Prepare its weights and restart.")
            yield
        finally:
            worker.submit(stack.close).result()


app = FastAPI(title="FinLens", version="1.0.0", lifespan=lifespan)
app.mount("/ui", StaticFiles(directory=WEB), name="ui")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(WEB / "index.html")


@app.get("/evaluations")
def evaluations():
    """Return only the published development report."""
    return FileResponse(ROOT / "eval/results/phase-8.json", media_type="application/json")


@app.get("/evaluations/{study}")
def evaluation_study(study: str):
    """Expose only the two published reports, never local draft caches."""
    name = {"test": "phase-11.json", "verifier": "verifier-replay.json"}.get(study)
    if name is None:
        raise HTTPException(404, "Unknown evaluation.")
    report = ROOT / "eval/results" / name
    if not report.is_file():
        raise HTTPException(404, "The report is not available yet.")
    return FileResponse(report, media_type="application/json")


@app.get("/health")
def health(request: Request):
    """Report local pipeline readiness. Ollama availability is checked at /models."""
    return {"search_ready": request.app.state.search is not None,
            "verifier_ready": request.app.state.verifier,
            "documents": len(DOCUMENTS)}


def hosted_enabled():
    return os.getenv("FINLENS_ALLOW_PAID") == "1"


@app.get("/models")
def models():
    """Discover Ollama models and hosted configuration without calling hosted providers."""
    try:
        names = installed_models()
        online = True
    except ProviderError:
        names, online = [], False
    hosted = {name: hosted_enabled() and all(os.getenv(k, "").strip() for k in keys)
              for name, keys in HOSTED.items()}
    return {"ollama_available": online, "local_models": names,
            "default_local_model": os.getenv("OLLAMA_MODEL", "mistral:latest").strip(),
            "hosted": hosted, "compare": all(hosted.values())}


@app.get("/documents")
def documents() -> list[Document]:
    """List the public filings in the corpus manifest."""
    return [Document(**doc, pdf_url=f"/documents/{key}/pdf") for key, doc in DOCUMENTS.items()]


def filing(document_id: str) -> tuple[Path, bytes]:
    doc = DOCUMENTS.get(document_id)
    if doc is None:
        raise HTTPException(404, "Unknown filing.")
    path = RAW / doc["file"]
    try:
        data = path.read_bytes()
    except OSError:
        raise HTTPException(503, "Filing unavailable. Check the local dataset.") from None
    if sha256(data).hexdigest() != doc["sha256"]:
        raise HTTPException(503, "Filing checksum mismatch. Check the local dataset.")
    return path, data


@app.get("/documents/{document_id}/pdf", response_class=FileResponse)
def pdf(document_id: str):
    """Serve a manifest filing inline so a #page=N link opens the cited page."""
    path, _ = filing(document_id)
    return FileResponse(path, media_type="application/pdf", filename=path.name,
                        content_disposition_type="inline")


class Preview(BaseModel):
    passage: str = Field(default="", max_length=5000)


@app.post("/documents/{document_id}/pages/{page}", response_class=Response)
def preview(document_id: str, page: int, body: Preview):
    """Render one physical PDF page. Mark runs of matching words in the supplied excerpt."""
    if document_id not in DOCUMENTS or not 1 <= page <= DOCUMENTS[document_id]["pages"]:
        raise HTTPException(404, "Unknown filing or page.")
    _, data = filing(document_id)
    with PDF_LOCK, pymupdf.open(stream=data, filetype="pdf") as pdf:
        sheet = pdf[page - 1]
        words = body.passage.split()
        text = sheet.get_textpage()
        for start in range(0, len(words), 10):
            phrase = words[start:start + 10]
            if len(phrase) >= 3:
                for rect in sheet.search_for(" ".join(phrase), textpage=text):
                    sheet.draw_rect(rect, color=None, fill=(0.99, 0.84, 0.12), fill_opacity=0.34)
        scale = min(2, 2000 / max(sheet.rect.width, sheet.rect.height))
        image = sheet.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).tobytes("png")
    return Response(image, media_type="image/png")


def retrieve_sources(request, body):
    state = request.app.state
    if state.search is None:
        raise HTTPException(503, "Build the structured hybrid index and restart the API.")
    try:
        args = (body.question, set(body.document_ids)) if body.document_ids else (body.question,)
        return state.worker.submit(state.search, *args).result()
    except InvalidQuestion as exc:
        raise HTTPException(422, str(exc)) from None
    except Exception:
        log.exception("Retrieval failed")
        raise HTTPException(503, "Search failed. Check the local index.") from None


def linked_sources(sources):
    # Keep API fields out of the model prompt to preserve benchmark parity.
    result = []
    for source in sources:
        key = REPORTS[source["file"]]["id"]
        result.append(Source(**source, document_id=key,
                             pdf_url=f"/documents/{key}/pdf#page={source['page']}"))
    return result


@app.post("/search")
def search(body: Question, request: Request) -> SearchResult:
    """Return the five highest-ranked distinct pages without running generation."""
    sources = retrieve_sources(request, body)
    return SearchResult(question=body.question, sources=linked_sources(sources))


def select_providers(body):
    if body.provider != "local" and not (hosted_enabled() and body.allow_paid):
        raise HTTPException(403, "Hosted inference requires both server and request opt-in.")
    try:
        if body.local_model:
            names = [body.local_model]
            if body.second_local_model:
                names.append(body.second_local_model)
            if not set(names) <= set(installed_models()):
                raise HTTPException(422, "Choose installed models from /models.")
            return [configure(local_model=name)[0] for name in names]
        return configure(body.provider, body.allow_paid, local_model=body.local_model)
    except ProviderError as exc:
        raise HTTPException(503, str(exc)) from None


@app.post("/ask", response_model_exclude_unset=True)
def ask(body: Ask, request: Request) -> AnswerResult:
    """Generate verified claims. Source IDs refer to this response's sources array."""
    providers = select_providers(body)
    state = request.app.state
    if not state.verifier:
        raise HTTPException(503, "Prepare the local verifier and restart the API.")
    if not state.generating.acquire(blocking=False):
        raise HTTPException(429, "Another answer is in progress.", headers={"Retry-After": "5"})
    try:
        sources = retrieve_sources(request, body)
        report = answer(body.question, providers, sources=sources)
        for item in report["answers"]:
            if item["status"] == "error" and item["error"].startswith("Verification failed:"):
                item["error"] = "Verification failed. Check the local PDFs and verifier."
        if all(item["status"] == "error" for item in report["answers"]):
            raise HTTPException(503, detail=report["answers"])
        return AnswerResult(question=body.question, sources=linked_sources(sources),
                            answers=report["answers"])
    finally:
        state.generating.release()
