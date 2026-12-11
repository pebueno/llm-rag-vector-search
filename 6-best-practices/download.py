"""Download the ONNX export of the course's embedding model (no PyTorch needed).

    uv run python download.py
"""
import logging
import os
import shutil
from pathlib import Path

from huggingface_hub import hf_hub_download

os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
logging.getLogger("huggingface_hub").setLevel(logging.ERROR)

# Course: sentence-transformers/multi-qa-MiniLM-L6-cos-v1 (384 dims, 512 max tokens).
REPO = "Xenova/multi-qa-MiniLM-L6-cos-v1"


def download(repo=REPO, dest="models"):
    dest = Path(dest) / repo
    dest.mkdir(parents=True, exist_ok=True)
    for remote, local in [("tokenizer.json", "tokenizer.json"), ("onnx/model.onnx", "model.onnx")]:
        target = dest / local
        if target.exists():
            print(f"  exists {target}")
            continue
        shutil.copy2(hf_hub_download(repo_id=repo, filename=remote), target)
        print(f"  saved {target}")


if __name__ == "__main__":
    download()
