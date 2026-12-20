FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /uvx /bin/

WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev

# Embedding model (multilingual-e5-small, ONNX) baked into the image.
ADD https://huggingface.co/Xenova/multilingual-e5-small/resolve/main/tokenizer.json models/Xenova/multilingual-e5-small/tokenizer.json
ADD https://huggingface.co/Xenova/multilingual-e5-small/resolve/main/onnx/model.onnx models/Xenova/multilingual-e5-small/model.onnx

COPY data/tenders.jsonl data/chunks.jsonl data/
COPY search.py ./
# Embed the corpus at build time (~5 min on CPU) so the app starts ready.
RUN python -c "from search import EditalSearch; EditalSearch.load()"
COPY rag.py db.py app.py ./

EXPOSE 8501
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
