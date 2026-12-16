"""Download the ONNX export of multilingual-e5-small into models/ (no PyTorch).

    uv run python download.py
"""
import logging
import os
import shutil
from pathlib import Path

from huggingface_hub import hf_hub_download

os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
logging.getLogger("huggingface_hub").setLevel(logging.ERROR)

REPO = "Xenova/multilingual-e5-small"


def download(repo=REPO, dest="models"):
    dest = Path(dest) / repo
    dest.mkdir(parents=True, exist_ok=True)
    for remote, local in [("tokenizer.json", "tokenizer.json"), ("onnx/model.onnx", "model.onnx")]:
        target = dest / local
        if not target.exists():
            shutil.copy2(hf_hub_download(repo_id=repo, filename=remote), target)
        print(f"  {target}")


if __name__ == "__main__":
    download()
