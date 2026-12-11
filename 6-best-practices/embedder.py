"""ONNX sentence embedder (mean pooling + L2 norm), from module 4's embedder.py.

One change, from module 4's truncation finding: the maximum sequence length is
set explicitly. The Xenova tokenizer.json ships with a 128-token truncation, and
"question + text" FAQ records often run longer; the model itself accepts 512.
"""
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

MODEL_PATH = "models/Xenova/multi-qa-MiniLM-L6-cos-v1"


class Embedder:
    def __init__(self, path=MODEL_PATH, max_length=512):
        path = Path(path)
        self.tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=max_length)
        self.tokenizer.enable_padding()
        self.session = ort.InferenceSession(
            str(path / "model.onnx"), providers=["CPUExecutionProvider"]
        )
        self.input_names = {inp.name for inp in self.session.get_inputs()}

    def encode(self, text):
        return self.encode_batch([text])[0]

    def encode_batch(self, texts):
        encoded = self.tokenizer.encode_batch(texts)
        feed = {
            "input_ids": np.array([e.ids for e in encoded], dtype=np.int64),
            "attention_mask": np.array([e.attention_mask for e in encoded], dtype=np.int64),
            "token_type_ids": np.array([e.type_ids for e in encoded], dtype=np.int64),
        }
        feed = {name: value for name, value in feed.items() if name in self.input_names}
        hidden = self.session.run(None, feed)[0]
        mask = feed["attention_mask"][..., None]
        pooled = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
        return pooled / np.linalg.norm(pooled, axis=1, keepdims=True)
