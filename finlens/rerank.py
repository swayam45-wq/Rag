"""CPU cross-encoder for the leading distinct pages in a hybrid ranking."""
from functools import partial
from itertools import batched
import json

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from .dense import MANIFEST, model_path
from .hybrid import Hit

WEIGHTS = "onnx/model_quint8_avx2.onnx"
MODEL = dict(
    model="cross-encoder/ms-marco-MiniLM-L6-v2",
    revision="233902d25c440f23af6f7d6e94d2946bac0bee0a",
    files={
        "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
        WEIGHTS: "c80a8b34256ea453093d612e3ac48d3d965a0c0a48c7906709af8b8e28461bf9",
    },
)
POOL, BATCH, LIMIT = 50, 8, 512
CONFIG = dict(**MODEL, candidate_pages=POOL, batch_size=BATCH, max_tokens=LIMIT,
              context="company, fiscal year, section and winning passage",
              score="raw logit, hybrid order breaks ties")


def passage_text(payload, labels):
    parts = [labels[payload["document_id"]]]
    section = payload.get("section")
    if section and not payload["text"].startswith(section):
        parts.append(section)
    parts.append(payload["text"])
    return "\n".join(parts)


class Reranker:
    def __init__(self, fetch=False):
        path = partial(model_path, fetch=fetch, folder="minilm", **MODEL)
        self.tokenizer = Tokenizer.from_file(path("tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=LIMIT, strategy="only_second")
        self.tokenizer.enable_padding()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        self.session = ort.InferenceSession(path(WEIGHTS), options, providers=["CPUExecutionProvider"])
        self.labels = {doc["id"]: f"{doc['company']} FY{doc['fiscal_year']}"
                       for doc in json.loads(MANIFEST.read_text(encoding="utf8"))}

    def predict(self, question, passages):
        scores = []
        for batch in batched(passages, BATCH):
            pairs = self.tokenizer.encode_batch([(question, p) for p in batch])
            inputs = {key: np.asarray([getattr(pair, field) for pair in pairs], dtype=np.int64)
                      for key, field in (("input_ids", "ids"), ("attention_mask", "attention_mask"),
                                         ("token_type_ids", "type_ids"))}
            logits = self.session.run(["logits"], inputs)[0]
            if logits.shape != (len(batch), 1) or not np.isfinite(logits).all():
                raise ValueError("Invalid cross-encoder scores")
            scores.extend(logits[:, 0].tolist())
        return scores


def rerank(client, collection, model, question, hits):
    """Score only the prefix. Keep the tail for full-ranking evaluation."""
    pool = hits[:POOL]
    if not pool:
        return []
    records = client.retrieve(collection, ids=[h.id for h in pool])
    payloads = {r.id: r.payload for r in records}
    if set(payloads) != {h.id for h in pool}:
        raise RuntimeError("Missing candidate passages")
    passages = [passage_text(payloads[h.id], model.labels) for h in pool]
    scores = model.predict(question, passages)
    rescored = [
        Hit(hit.id, score, dict(hit.payload, hybrid_rank=rank, rrf_score=hit.score))
        for rank, (hit, score) in enumerate(zip(pool, scores, strict=True), 1)
    ]
    return sorted(rescored, key=lambda hit: -hit.score) + hits[POOL:]
