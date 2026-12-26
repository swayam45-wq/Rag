[FinLens docs](README.md) / Local API

# FinLens API

[Start the local server](quickstart.md#open-the-workspace), then open [interactive API docs](http://127.0.0.1:8000/docs) or the [OpenAPI schema](http://127.0.0.1:8000/openapi.json). The public browser demo serves static files. Use the local server for all requests below.

## Find a source

This PowerShell example searches one filing. Omit `document_ids` to search all filings.

```powershell
$base = 'http://127.0.0.1:8000'
$query = @{
    question = 'Microsoft Activision Blizzard purchase price FY2024'
    document_ids = @('MSFT-2024')
}
$result = Invoke-RestMethod "$base/search" -Method Post -ContentType 'application/json' -Body ($query | ConvertTo-Json)
$result.sources | Select-Object id, document_id, page, pdf_url
$result.sources[0].passage
```

Look for `MSFT-2024`, page 79. The source’s `pdf_url` is relative to the server root. For example, [the cited PDF page](http://127.0.0.1:8000/documents/MSFT-2024/pdf#page=79) uses a physical page number, counting the cover as page 1.

## Ask and resolve citations

With the local verifier and Ollama ready, send the question to `/ask`. A successful HTTP request can contain an abstention or a withheld draft. Only display claims from an `answered` result.

```powershell
$query.question = 'On what date did Microsoft complete the Activision Blizzard deal and how much did it pay in total?'
$answer = Invoke-RestMethod "$base/ask" -Method Post -ContentType 'application/json' -Body ($query | ConvertTo-Json)
foreach ($item in $answer.answers) {
    if ($item.status -ne 'answered') {
        $item | Select-Object model, status, reason, error
        continue
    }
    foreach ($claim in $item.claims) {
        $source = $answer.sources | Where-Object { $_.id -eq $claim.source }
        [pscustomobject]@{
            Model = $item.model
            Claim = $claim.text
            Evidence = $source.passage
            Link = $base + $source.pdf_url
        }
    }
}
```

The integer `claim.source` refers to `sources[].id` **in the same response**. IDs are one-based and temporary. Save the filing ID and physical page for long-lived references. If the verifier repaired a misplaced ID, `corrected_from` records the original. The `entailment` field is a model score, not a calibrated confidence percentage.

## Request fields

Send JSON with `Content-Type: application/json`. The API rejects unknown fields.

| Field | Endpoints | Meaning |
| --- | --- | --- |
| `question` | Both | Required. A nonempty string of up to 2,000 characters, also subject to the encoder’s 512-token limit. |
| `document_ids` | Both | Optional nonempty array of up to 15 filing IDs from `GET /documents`. |
| `provider` | `/ask` | Defaults to `local`. Also accepts `claude`, `gpt` or `compare` for hosted inference. |
| `local_model` | `/ask` | Installed Ollama tag. Omit to use the server default. |
| `second_local_model` | `/ask` | A distinct installed tag. Requires `local_model`. Both models see the same passages. |
| `allow_paid` | `/ask` | Defaults to `false`. Hosted inference also needs explicit server permission. |

To compare two installed local models, use a body like this one.

```json
{
  "question": "What did Amazon report about Graviton4 compared with Graviton3?",
  "document_ids": ["AMZN-2023"],
  "local_model": "mistral:latest",
  "second_local_model": "llama3:latest"
}
```

### Optional hosted providers

By default, FinLens does not send prompts to hosted providers. For hosted calls the server must have `FINLENS_ALLOW_PAID=1` and the matching environment variables. The request must also select a hosted provider and set `allow_paid` to `true`. Hosted calls transmit the question and excerpts and may incur charges. Keep API keys on the server and out of request bodies.

| Provider | Server variables |
| --- | --- |
| `claude` | `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` |
| `gpt` | `OPENAI_API_KEY` and `OPENAI_MODEL` |
| `compare` | Both pairs |

## Routes

| Method and path | Result |
| --- | --- |
| `GET /health` | Search and verifier readiness plus manifest count. |
| `GET /models` | Ollama availability, model tags, default model and hosted availability flags. |
| `GET /documents` | Filing metadata, public URLs and local PDF links. |
| `GET /documents/{document_id}/pdf` | Checksum-verified PDF. |
| `POST /documents/{document_id}/pages/{page}` | PNG page preview. Send `{}` or an optional `passage` string of up to 5,000 characters to highlight matching text. |
| `POST /search` | Question and up to five distinct source pages, with no generation. |
| `POST /ask` | Question, sources and an array of model outcomes, timings and available token counts. |
| `GET /evaluations` | Development results and model pilot. |
| `GET /evaluations/test` | Frozen held-out results. |
| `GET /evaluations/verifier` | Decisions before and after the verifier update. |

## Handling outcomes

| Status | Client behavior |
| --- | --- |
| `answered` | Render each claim with its resolved citation. |
| `abstained` | Explain that the model declined. Keep the retrieved passages visible. |
| `withheld` | Show the supplied reason and offer source inspection. |
| `error` | Treat this as a failed model run. Inspect the other outcome in a comparison. |

HTTP **403** means hosted consent is missing. **404** indicates an unknown document, page or report. **422** indicates invalid input. **429** means generation is busy, so honor `Retry-After`. **503** indicates a missing dependency, a failed search or failure of every requested model. A comparison can return **200** with one successful model and one error.

[Route implementation](../finlens/api.py) · [API tests](../tests/test_api.py) · [Architecture](architecture.md)
