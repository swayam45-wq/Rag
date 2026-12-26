"""Frozen page-bounded BGE baseline. No labels or company filters at index time."""
from contextlib import closing
from dataclasses import dataclass
from collections.abc import Callable
from hashlib import sha256
from itertools import batched
import json
from pathlib import Path
from urllib.request import urlopen

import numpy as np
import onnxruntime as ort
import pymupdf
from qdrant_client import QdrantClient, models
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
MODEL = "Xenova/bge-small-en-v1.5"
REVISION = "ea104dacec62c0de699686887e3f920caeb4f3e3"
FILES = {
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "onnx/model_quantized.onnx": "6c9c6101a956d62dfb5e7190c538226c0c5bb9cb27b651234b6df063ee7dbfe4",
}
PREFIX = "Represent this sentence for searching relevant passages: "
SIZE, OVERLAP, BATCH = 256, 32, 16
COLLECTION = "dense_v1"
MANIFEST = ROOT / "data/manifest.json"
SETTINGS = dict(model=MODEL, revision=REVISION, files=FILES, pooling="CLS", dimensions=384,
                query_prefix=PREFIX, chunk_tokens=SIZE, overlap=OVERLAP, batch_size=BATCH,
                extraction="PyMuPDF sorted text, whitespace collapsed, one page at a time",
                search="Qdrant local exact cosine", collection=COLLECTION,
                manifest_sha256=sha256(MANIFEST.read_bytes().replace(b"\r\n", b"\n")).hexdigest())


def model_path(name, fetch, *, folder="bge", model=MODEL, revision=REVISION, files=FILES):
    path = LOCAL / folder / Path(name).name
    if not path.exists():
        if not fetch:
            raise FileNotFoundError(f"Missing {path}. Run the index command for your method first.")
        path.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://huggingface.co/{model}/resolve/{revision}/{name}"
        with urlopen(url, timeout=120) as response:
            content = response.read()
        if sha256(content).hexdigest() != files[name]:
            raise ValueError(f"Unexpected model file: {name}")
        path.write_bytes(content)
    if sha256(path.read_bytes()).hexdigest() != files[name]:
        raise ValueError(f"Invalid checksum: {path}")
    return str(path)


class InvalidQuestion(ValueError):
    """The question cannot be represented by the local encoder."""


class Encoder:
    def __init__(self, fetch=False):
        self.tokenizer = Tokenizer.from_file(model_path("tokenizer.json", fetch))
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        self.session = ort.InferenceSession(model_path("onnx/model_quantized.onnx", fetch),
                                            options, providers=["CPUExecutionProvider"])

    def embed(self, sequences):
        ids = np.zeros((len(sequences), max(map(len, sequences))), dtype=np.int64)
        mask = np.zeros_like(ids)
        for i, seq in enumerate(sequences):
            ids[i, :len(seq)] = seq
            mask[i, :len(seq)] = 1
        inputs = dict(input_ids=ids, attention_mask=mask, token_type_ids=np.zeros_like(ids))
        vectors = self.session.run(["last_hidden_state"], inputs)[0][:, 0, :]
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)

    def query(self, question):
        ids = self.tokenizer.encode(PREFIX + question).ids
        if len(ids) > 512 or not question.strip():
            raise InvalidQuestion("Supply a nonempty question fitting the 512-token model limit")
        return self.embed([ids])[0].tolist()


def page_chunks(tokenizer, text, document_id, page):
    text = " ".join(text.split())
    encoded = tokenizer.encode(text, add_special_tokens=False)
    tokens, offsets = encoded.ids, encoded.offsets
    for start in range(0, len(tokens), SIZE - OVERLAP):
        end = min(start + SIZE, len(tokens))
        payload = dict(document_id=document_id, page=page, start_token=start,
                       text=text[offsets[start][0]:offsets[end - 1][1]])
        # Use the original token IDs, even when a window starts mid-word.
        yield [tokenizer.token_to_id("[CLS]"), *tokens[start:end], tokenizer.token_to_id("[SEP]")], payload
        if end == len(tokens):
            break


@dataclass(frozen=True)
class Pipeline:
    settings: dict
    chunker: Callable

    @property
    def collection(self):
        return self.settings["collection"]

    @property
    def index(self):
        key = sha256(json.dumps(self.settings).encode()).hexdigest()[:16]
        return LOCAL / self.collection / key


DENSE = Pipeline(SETTINGS, page_chunks)


def corpus(tokenizer, stats, pipeline):
    for report in json.loads(MANIFEST.read_text(encoding="utf8")):
        path = ROOT / "data/raw" / report["file"]
        if sha256(path.read_bytes()).hexdigest() != report["sha256"]:
            raise ValueError(f"PDF changed: {path}")
        print(f"Indexing {report['id']}", flush=True)
        with pymupdf.open(path) as pdf:
            for number, page in enumerate(pdf, 1):
                chunks = list(pipeline.chunker(tokenizer, page.get_text(sort=True), report["id"], number))
                if chunks:
                    stats["indexed_pages"] += 1
                else:
                    stats["empty_pages"].append([report["id"], number])
                for ids, payload in chunks:
                    if "kind" in payload:
                        counts = stats.setdefault("chunk_types", {})
                        kind = payload["kind"]
                        counts[kind] = counts.get(kind, 0) + 1
                        if payload.get("section"):
                            stats["with_section"] = stats.get("with_section", 0) + 1
                    yield ids, payload


def build(pipeline=DENSE):
    encoder = Encoder(fetch=True)
    stats = dict(indexed_pages=0, empty_pages=[], chunks=0)
    collection = pipeline.collection
    with closing(QdrantClient(path=str(pipeline.index))) as client:
        marker = pipeline.index / "ready.json"
        if marker.exists():
            print(read_stats(client, pipeline))
            return
        # An interrupted build has no marker. Only recreate this dedicated collection.
        if client.collection_exists(collection):
            client.delete_collection(collection)
        client.create_collection(collection, vectors_config=models.VectorParams(
            size=SETTINGS["dimensions"], distance=models.Distance.COSINE))
        for batch in batched(corpus(encoder.tokenizer, stats, pipeline), BATCH):
            sequences, payloads = zip(*batch)
            vectors = encoder.embed(sequences)
            points = [models.PointStruct(id=stats["chunks"] + i, vector=v.tolist(), payload=p)
                      for i, (v, p) in enumerate(zip(vectors, payloads, strict=True))]
            client.upsert(collection, points)
            stats["chunks"] += len(points)
        if not stats["chunks"] or client.count(collection).count != stats["chunks"]:
            raise RuntimeError("Index is incomplete")
        marker.write_text(json.dumps(stats), encoding="utf8")
    print(stats)


def read_stats(client, pipeline=DENSE):
    marker = pipeline.index / "ready.json"
    if not marker.exists():
        raise RuntimeError(f"Build the {pipeline.collection} index first")
    stats = json.loads(marker.read_text(encoding="utf8"))
    if client.count(pipeline.collection).count != stats["chunks"]:
        raise RuntimeError("Index count differs from the completed build")
    return stats
