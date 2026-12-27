"""Build an isolated, static FinLens search demo from the verified public filings."""
import base64
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import re
import shutil
import unicodedata

import numpy as np
import pymupdf
from harbor import illustrate

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".local" / "finlens-filings"
WEB = ROOT / "web"
FILES = ("app.js", "reader.js", "evidence.js", "skyline.js", "ui.js", "style.css",
         "browser.js", "search-worker.js", "browser-models.js", "model-worker.js", "draft.js",
         "landing.css", "landing.js", "samples.json", "revenue.json")
WEBLLM = {
    "webllm.js": ("lib/index.js", "2655840c7eb90cd8b310a3e3394a91fae30d20012fd8274e9291d688e88325b5"),
    "webllm-LICENSE.txt": ("LICENSE", "87935f332472db09253871326ef23d5d6a45f4fd2e6c96772f72052866dfab0d"),
}
ASSETS = ("Alphabet.svg Amazon.svg Apple.svg Microsoft.svg NVIDIA.svg claude.svg "
          "finlens.svg icons.svg meta.svg mistral.svg ollama.svg openai.svg qwen.svg "
          "dm-mono.woff2 dm-mono-LICENSE.txt instrument-sans.woff2 instrument-sans-LICENSE.txt "
          "lucide-LICENSE.txt NOTICE.txt public-sans.css public-sans-LICENSE.txt paper.png finlens-share.png").split()
REPORTS = {"dev": "phase-8", "test": "phase-11", "verifier": "verifier-replay"}
DIM = 64


def write(name, value):
    path = OUT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
                    encoding="utf-8")


def vectors(pages):
    # Randomized truncated SVD on page TF-IDF. Quantized word and page vectors
    # let a browser project queries locally without downloading a language model.
    counts = [Counter(re.findall(r"[a-z][a-z0-9]{2,}", page.lower())) for page in pages]
    df = Counter(term for row in counts for term in row)
    words = sorted(t for t, n in df.items() if 4 <= n < len(pages) * .65)
    ids = {w: i for i, w in enumerate(words)}
    x = np.zeros((len(pages), len(words)), dtype=np.float32)
    for i, row in enumerate(counts):
        for word, count in row.items():
            if word in ids:
                x[i, ids[word]] = count
    idf = np.log((1 + len(pages)) / (1 + np.array([df[w] for w in words])))
    x = np.log1p(x) * idf.astype(np.float32)
    x /= np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-8)
    probe = np.random.default_rng(42).standard_normal((len(words), DIM + 16), dtype=np.float32)
    q = np.linalg.qr(x @ probe, mode="reduced")[0]
    for _ in range(2):
        q = np.linalg.qr(x @ (x.T @ q), mode="reduced")[0]
    basis = np.linalg.svd(q.T @ x, full_matrices=False)[2][:DIM].T

    def pack(rows):
        scaled = rows / np.maximum(np.max(np.abs(rows), axis=1, keepdims=True), 1e-8)
        return base64.b64encode(np.rint(scaled * 127).astype(np.int8).tobytes()).decode("ascii")

    return dict(dim=DIM, terms=words, wordVectors=pack(basis), pageVectors=pack(x @ basis))


def revenue_links(docs, pages):
    """Check all three statement values before calculating historical YoY changes."""
    table = json.loads((WEB / "revenue.json").read_text("utf8"))
    offsets, start = {}, 0
    for doc in docs:
        offsets[doc["id"]] = (start, doc["company"])
        start += doc["pages"]
    for row in table:
        offset, company = offsets[row["id"]]
        symbol = row["id"].split("-")[0]
        page = pages[offset + row["page"] - 1]
        years = re.findall(r"\b202[234]\b", page)[:3]
        numbers = [int(x.replace(",", "")) for x in re.findall(r"[\d,]+", row["row"])]
        by_year = dict(zip(years, numbers))
        if (len(set(years)) != 3 or len(numbers) != 3 or row["row"] not in " ".join(page.split()) or
                [by_year.get(str(y)) for y in range(2022, 2025)] != row["millions"]):
            raise ValueError(f"Check revenue statement for {symbol}")
        values = []
        for year in [2024, 2023]:
            amount, previous = by_year[str(year)], by_year[str(year-1)]
            change = 100 * (amount / previous - 1)
            direction = "up" if change >= 0 else "down"
            hidden = "" if year == 2024 else " hidden"
            billions = (Decimal(amount) / 1000).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            values.append(f'<span data-year="{year}"{hidden}>${billions}B'
                          f'<small class="{direction}">{change:+.2f}%</small></span>')
        yield (f'<a href="/app#revenue={row["id"]}" data-symbol="{symbol}" data-company="{company}" '
               f'data-page="{row["page"]}"><strong><img src="/ui/assets/{company}.svg" '
               f'width="20" height="20" alt="{company}">{symbol}</strong>{"".join(values)}</a>')


def landing(docs, pages):
    html = (WEB / "landing.html").read_text("utf8")
    samples = json.loads((WEB / "samples.json").read_text("utf8"))
    choices, shelf, bars = [], [], []
    for sample in samples:
        offset = 0
        for doc in docs:
            if doc["id"] == sample["id"]:
                break
            offset += doc["pages"]
        else:
            raise ValueError("Missing sample filing")
        page = pages[offset + sample["page"] - 1]
        if sample["quote"] not in " ".join(page.split()) or sample["figure"] not in sample["quote"]:
            raise ValueError(f"Check quotation on {sample['id']} p. {sample['page']}")
        choices.append(f'<button aria-pressed="false">{doc["company"]}</button>')
    for company in ("Apple", "Microsoft", "Amazon", "Alphabet", "NVIDIA"):
        mark = f'<img width="28" height="28" src="/ui/assets/{company}.svg" alt="">{company}'
        years = ''.join(f'<a href="/app#read={d["id"]}" aria-label="Open {company} FY{d["fiscal_year"]}">'
                        f'{d["fiscal_year"]}</a>' for d in docs if d["company"] == company)
        shelf.append(f'<div><strong>{mark}</strong>{years}</div>')
    test = json.loads((OUT / "data/test.json").read_text("utf8"))
    for mode, label in [("hybrid", "Hybrid search"), ("rerank", "Hybrid search with reranking")]:
        count = test["retrieval"]["structured-"+mode]["overall"]["all_at_5"]["count"]
        bars.append(f'<div>{label}<b>{count} / {test["questions"]}</b></div>'
                    f'<meter min="0" max="{test["questions"]}" value="{count}" aria-label="{label}"></meter>')
    for tag, rows in [("choices",choices), ("companies",revenue_links(docs,pages)), ("shelf",shelf), ("metrics",bars)]:
        html = html.replace(f"<!-- {tag} -->", "".join(rows))
    html = re.sub(r"\{([a-z-]+)\}", r'<svg class="icon" aria-hidden="true"><use href="/ui/assets/icons.svg#\1"/></svg>', html)
    return html.replace("<!-- harbor -->", illustrate((WEB / "harbor.svg").read_text("utf8")))


def build():
    # Only the public bundle needs WebLLM. Ship the pinned runtime, never model weights.
    package = ROOT / ".local/webgpu-deps/node_modules/@mlc-ai/web-llm"
    (OUT / "ui/assets").mkdir(parents=True, exist_ok=True)
    for dest, (source, digest) in WEBLLM.items():
        path = package / source
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Run npm install --prefix .local/webgpu-deps --ignore-scripts @mlc-ai/web-llm@0.2.89")
        shutil.copyfile(path, OUT / "ui" / dest)
    docs, pages = [], []
    for item in json.loads((ROOT / "data/manifest.json").read_text(encoding="utf8")):
        raw = (ROOT / "data/raw" / item["file"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != item["sha256"]:
            raise ValueError(f"Unexpected version of {item['id']}")
        with pymupdf.open(stream=raw, filetype="pdf") as pdf:
            if len(pdf) != item["pages"]:
                raise ValueError("Filing page count changed")
            docs.append({k: item[k] for k in ("id", "company", "fiscal_year", "pages", "url")})
            for page in pdf:
                text = unicodedata.normalize("NFKC", page.get_text(sort=True))
                pages.append("\n".join(line.strip() for line in text.splitlines() if line.strip()))
    write("data/documents.json", docs)
    write("data/search.json", dict(pages=pages, **vectors(pages)))
    for name, report in REPORTS.items():
        write(f"data/{name}.json", json.loads((ROOT / f"eval/results/{report}.json").read_text("utf8")))
    for name in [*FILES, *(f"assets/{name}" for name in ASSETS)]:
        shutil.copyfile(WEB / name, OUT / "ui" / name)
    html = (WEB / "index.html").read_text("utf8").replace('<html lang="en"', '<html lang="en" data-edition="browser"')
    html = html.replace("Ask questions about annual reports, compare answers and check each citation in its filing.",
                        "Search 15 annual reports or choose an on-device model for answers with page citations.")
    (OUT / "app").mkdir(exist_ok=True)
    (OUT / "app/index.html").write_text(html, encoding="utf8")
    (OUT / "index.html").write_text(landing(docs, pages), encoding="utf8")
    write("vercel.json", {"framework": None, "rewrites": [{"source": "/app", "destination": "/app/index.html"}],
                          "headers": [{"source": "/(.*)", "headers": [
        {"key": "Content-Security-Policy", "value": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
         "script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; font-src 'self' data:; "
         "connect-src 'self' https://huggingface.co https://*.huggingface.co https://*.hf.co "
         "https://raw.githubusercontent.com; frame-ancestors 'none'; base-uri 'none'; "
         "form-action 'none'; object-src 'none'"},
        {"key": "Referrer-Policy", "value": "no-referrer"},
        {"key": "X-Content-Type-Options", "value": "nosniff"}]}]})
    allowed = {"index.html", "app/index.html", "vercel.json", "data/search.json", "data/documents.json",
               *(f"data/{name}.json" for name in REPORTS), *(f"ui/{name}" for name in FILES),
               *(f"ui/assets/{name}" for name in ASSETS), *(f"ui/{name}" for name in WEBLLM)}
    for path in OUT.rglob("*"):
        rel = path.relative_to(OUT)
        if path.is_symlink() or (path.is_file() and rel.parts[0] != ".vercel"
                                 and rel.as_posix() not in allowed | {".gitignore"}):
            raise ValueError(f"Unexpected file in deployment directory: {rel}")
    print(f"{OUT}: {len(docs)} filings, {len(pages)} pages, {len(allowed)} files")


if __name__ == "__main__":
    build()
