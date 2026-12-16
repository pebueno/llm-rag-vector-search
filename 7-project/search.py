"""Retrieval over edital chunks: text (minsearch), vector (multilingual-e5) and hybrid.

The corpus is Portuguese, so the embedder is multilingual-e5-small (ONNX, 384 dims,
512 tokens), not the English MiniLM used in modules 2-6. e5 expects "query: " and
"passage: " prefixes; without them its retrieval quality drops.

    uv run python download.py      # model into models/ (once)
"""
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
from minsearch import Index
from tokenizers import Tokenizer

CHUNKS_FILE = Path("data/chunks.jsonl")
VECTORS_FILE = Path("data/vectors.npy")
MODEL_PATH = Path("models/Xenova/multilingual-e5-small")


def load_chunks(path=CHUNKS_FILE):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


class Embedder:
    def __init__(self, path=MODEL_PATH, max_length=512):
        self.tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=max_length)
        self.tokenizer.enable_padding()
        self.session = ort.InferenceSession(
            str(path / "model.onnx"), providers=["CPUExecutionProvider"]
        )
        self.input_names = {i.name for i in self.session.get_inputs()}

    def _encode(self, texts):
        encoded = self.tokenizer.encode_batch(texts)
        feed = {
            "input_ids": np.array([e.ids for e in encoded], dtype=np.int64),
            "attention_mask": np.array([e.attention_mask for e in encoded], dtype=np.int64),
            "token_type_ids": np.array([e.type_ids for e in encoded], dtype=np.int64),
        }
        feed = {k: v for k, v in feed.items() if k in self.input_names}
        hidden = self.session.run(None, feed)[0]
        mask = feed["attention_mask"][..., None]
        pooled = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
        return (pooled / np.linalg.norm(pooled, axis=1, keepdims=True)).astype(np.float32)

    def queries(self, texts):
        return self._encode([f"query: {t}" for t in texts])

    def passages(self, texts, batch_size=16):
        return np.vstack([
            self._encode([f"passage: {t}" for t in texts[i : i + batch_size]])
            for i in range(0, len(texts), batch_size)
        ])


def chunk_passage(chunk):
    # The tender object gives every chunk its context ("which edital is this?").
    return f'{chunk["object"]}\n{chunk["text"]}'


def rrf(result_lists, k=60, num_results=5):
    scores, docs = {}, {}
    for results in result_lists:
        for rank, doc in enumerate(results):
            scores[doc["id"]] = scores.get(doc["id"], 0) + 1 / (k + rank + 1)
            docs[doc["id"]] = doc
    ranked = sorted(scores, key=scores.get, reverse=True)[:num_results]
    return [docs[i] for i in ranked]


class EditalSearch:
    """All retrieval approaches over one corpus; `tender_id` restricts to one edital."""

    def __init__(self, chunks, embedder=None, vectors=None):
        self.chunks = chunks
        self.text_index = Index(
            text_fields=["text", "object"], keyword_fields=["tender_id", "uf"]
        )
        self.text_index.fit(chunks)
        self.embedder = embedder
        self.vectors = vectors
        self.tender_ids = np.array([c["tender_id"] for c in chunks])

    @classmethod
    def load(cls, with_vectors=True):
        chunks = load_chunks()
        if not with_vectors:
            return cls(chunks)
        embedder = Embedder()
        if VECTORS_FILE.exists():
            vectors = np.load(VECTORS_FILE)
        else:
            vectors = embedder.passages([chunk_passage(c) for c in chunks])
            np.save(VECTORS_FILE, vectors)
        return cls(chunks, embedder, vectors)

    def text(self, query, tender_id=None, num_results=5, boost=None):
        filters = {"tender_id": tender_id} if tender_id else {}
        return self.text_index.search(
            query,
            filter_dict=filters,
            boost_dict=boost or {"text": 1.0, "object": 0.5},
            num_results=num_results,
        )

    def vector(self, query, tender_id=None, num_results=5):
        scores = self.vectors @ self.embedder.queries([query])[0]
        if tender_id:
            scores = np.where(self.tender_ids == tender_id, scores, -np.inf)
        top = np.argsort(-scores)[:num_results]
        return [self.chunks[i] for i in top if np.isfinite(scores[i])]

    def hybrid(self, query, tender_id=None, num_results=5, depth=10, k=60):
        return rrf(
            [
                self.text(query, tender_id, num_results=depth),
                self.vector(query, tender_id, num_results=depth),
            ],
            k=k,
            num_results=num_results,
        )
