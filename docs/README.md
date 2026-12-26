# FinLens documentation

FinLens helps you find a financial figure and check the page it came from. The library covers **15 annual reports** from Apple, Amazon, Alphabet, Microsoft and NVIDIA for fiscal years 2022–2024.

[Open the browser demo](https://finlens-filings.vercel.app/) · [Run locally](quickstart.md) · [Project overview](../README.md)

![FinLens browser demo showing the search box, filing selector and four example questions](browser-demo.png)

## Follow a figure back to its source

1. Open the [research app](https://finlens-filings.vercel.app/app) and search for **Microsoft Activision Blizzard purchase price FY2024**.
2. Select **Open page 79** in Microsoft’s FY2024 filing. In Note 8, look for the acquisition date and purchase price.
3. Follow **Open original PDF** to check the [published filing, page 79](https://annualreport.stocklight.com/nasdaq/msft/241157360.pdf#page=79). The note gives **October 13, 2023** and **$75.4 billion**. The acquisition date falls in Microsoft’s fiscal 2024.
4. Try the same question in the [local app](quickstart.md#ask-a-question). A numbered citation connects an accepted claim to its passage. If the verifier blocks the answer, the retrieved pages remain available.

Page numbers count from the PDF cover. A printed page label can differ. For tables, check the year columns, units and signs in the PDF.

## Choose an edition

| Capability | Public browser demo | Local Python app |
| --- | --- | --- |
| Find passages | BM25 and latent semantic search | BM25 and BGE embeddings in Qdrant |
| Read the source | Extracted text and a publisher PDF link | Highlighted page image and a local PDF link |
| Generate answers | Optional SmolLM2 or Qwen 2.5 drafts on WebGPU | Ollama by default, optional Claude or GPT |
| Compare models | Saved results | Live comparisons on identical passages |
| Run experiments | View published reports | Run retrieval experiments, verification and Ragas |
| What leaves the device | Static file requests, optional model downloads and links you open | Local inference by default. Hosted inference requires explicit consent. |

For a browser draft, select **Choose model**, then load **SmolLM2** (~220 MB) or **Qwen 2.5** (~310 MB). Both use the device’s GPU. Your question stays in the browser. Open the citation to check the answer. Search works even when WebGPU is unavailable.

## Guides

| Goal | Start here |
| --- | --- |
| Install, index and run a first search | [Local quickstart and troubleshooting](quickstart.md) |
| Understand how evidence reaches a claim | [Architecture and data flow](architecture.md) |
| Call FinLens from another program | [FastAPI reference and examples](api.md) |
| Interpret results or audit the saved runs | [Evaluation guide](evaluation.md) |
| Explore the data and source URLs | [Filing manifest](../data/manifest.json) and [labeling protocol](../README.md#evaluation-protocol) |

**Reading the results.** The original verifier blocked all 20 generated drafts in the held-out run. The revised verifier accepted 7 of those same drafts on replay. That measures a change in acceptance on known examples. It does not establish accuracy on new questions.
