[FinLens docs](README.md) / Local quickstart

# Run FinLens locally

Start with search. It works on CPU without Docker, Ollama or an API key. Add a generator when you want answers with citations. If you only want to read the filings, [open the public demo](https://finlens-filings.vercel.app/).

These commands use PowerShell on Windows with Python 3.14. Keep the shell in the repository root. The first setup downloads public filings and model files. Ragas uses a [separate Python 3.11 environment](evaluation.md#audit-the-published-results).

## Install and verify the data

Skip the first two commands if you already have a checkout.

```powershell
git clone https://github.com/swayam45-wq/Rag.git
Set-Location Rag
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/dataset.py --fetch
```

The audit checks **15 PDFs, 1,587 pages and 35 labeled questions**. Files go into `data/raw/`. Run the same script without `--fetch` to repeat the checks offline. If a download fails, rerunning with `--fetch` reuses files whose checksums match.

## Build the search index

```powershell
.\.venv\Scripts\python.exe -m finlens.baseline --pipeline structured --method hybrid index
.\.venv\Scripts\python.exe -m finlens.baseline --pipeline structured --method hybrid search "Microsoft Activision Blizzard purchase price FY2024"
```

The first command prepares the BGE encoder, a local Qdrant collection and SQLite full-text search. The second prints up to five distinct pages with passages and ranks. Inspect the filenames and page numbers. Scores describe the search ranking, not the probability that a statement is true.

## Ask a question

For search alone, skip to [Open the workspace](#open-the-workspace). For local generation, install and start [Ollama](https://ollama.com/download), then prepare the verifier and one model. The model download can be several gigabytes. Skip the pull if `ollama list` already shows `mistral:latest`.

```powershell
.\.venv\Scripts\python.exe -m finlens.verification
ollama list
ollama pull mistral:latest
.\.venv\Scripts\python.exe -m finlens.ask "On what date did Microsoft complete the Activision Blizzard deal and how much did it pay in total?"
```

The CLI prints claims and citations or explains why it could not show the answer. Add `--json` to inspect all sources and per-model outcomes. For another installed model that supports structured JSON output, set `$env:OLLAMA_MODEL` to its tag before starting the app.

## Open the workspace

```powershell
.\.venv\Scripts\python.exe -m uvicorn finlens.api:app --host 127.0.0.1 --port 8000
```

Open [FinLens](http://127.0.0.1:8000/). In a second PowerShell window, check the two services independently.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/models
```

- **Search only** shows the ranked passages without running a generator. Look for `search_ready` set to `True`.
- **Local model** needs `verifier_ready`, a reachable Ollama service and an installed model. A CPU answer can take minutes.
- **Compare models** runs two installed generators in sequence on the same sources. Install a second local model to enable this option.
- **Filing library** narrows the search by company or fiscal year. Open a passage to see its page and compare it with the PDF.

The server holds the Qdrant directory lock. Use one worker and keep the unauthenticated service on loopback. Stop the server with Ctrl+C before indexing or running a CLI search against the same collection.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The PDF checksum differs | Compare the file with the [manifest](../data/manifest.json). A revised cover can shift every citation. Preserve the existing file while investigating. |
| Qdrant reports that storage is in use | Close the process using that collection, then start a single server or CLI command. |
| Search is unavailable | Build the structured hybrid index, then restart the API. A fixed-window index alone cannot serve the workspace. |
| Search works but model answers are unavailable | Run `finlens.verification` as above. Check `ollama list`, `/models` and Ollama on `127.0.0.1:11434`. Restart the API after installing verifier weights. |
| A plausible draft is withheld | Read the matching pages. Check whether every figure, unit, issuer and period appears in the cited text. A calculated difference may be absent. |
| A comparison misses one company | Check the filing selection. Search each company separately to locate both source rows. |

## Test a checkout

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The test suite uses local fixtures and mocked provider calls. For the measured retrieval and generation experiments, see [Evaluation](evaluation.md).
