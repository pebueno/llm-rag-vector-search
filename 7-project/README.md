# Module 7 — Capstone: Edital Q&A

> LLM Zoomcamp 2026 · [project guidelines](https://github.com/DataTalksClub/llm-zoomcamp/blob/main/project.md)

> **Status: work in progress.** The pipeline runs end to end (ingestion → search → RAG → UI → monitoring) and was
> smoke-tested locally. The retrieval and LLM evaluations are written but **not executed yet**, so this README has no
> results and the "best approach" choices below are provisional. See [What's left](#whats-left).

## Problem

Brazilian public tenders (*licitações*) are published on [PNCP](https://pncp.gov.br) with an *edital*: a PDF of
50–300 pages that sets deadlines, required documents (*habilitação*), guarantees, penalties and technical requirements.
A small company deciding whether to bid has to read many of these to answer a few concrete questions. "What is the
contract term?", "Which certificates prove technical capacity?", "Is there a proof of concept?".

Edital Q&A answers those questions from the edital itself, citing the excerpt and page so the answer can be
checked. The corpus is open IT tenders (software, systems, IT services), which connects it to my
[busca-licitacoes](https://github.com/pebueno) project, which finds tenders a company can bid on.

## Architecture

```
PNCP API ──ingest.py──> data/tenders.jsonl + data/chunks.jsonl (1,500-char chunks, page numbers)
                                   │
              search.py: minsearch (text) + multilingual-e5-small ONNX (vector) + RRF (hybrid)
                                   │
              rag.py: optional query rewriting → retrieval scoped to the chosen edital → cited answer (Groq gpt-oss-120b)
                                   │
              app.py (Streamlit, pt-BR) ──> PostgreSQL (conversations, judge verdicts, 👍/👎) ──> Grafana (11 panels)
```

| File | What it does |
|------|--------------|
| [`ingest.py`](ingest.py) | Lists open pregões on PNCP, keeps IT objects, downloads the edital PDF, extracts text (pypdf), skips scanned PDFs, chunks with overlap |
| `data/tenders.jsonl`, `data/chunks.jsonl` | Corpus snapshot: 40 editais, 8,372 chunks (fetched 2026-12; open tenders change, so the snapshot is committed) |
| [`search.py`](search.py) | `EditalSearch`: `text`, `vector`, `hybrid` (RRF), all filterable by `tender_id`; e5 with `query:`/`passage:` prefixes |
| [`download.py`](download.py) | Downloads `Xenova/multilingual-e5-small` (ONNX, no PyTorch) |
| [`rag.py`](rag.py) | `EditalRAG`: two prompt variants (`basic`, `cited`), optional query rewriting, cost per answer |
| [`evaluation.py`](evaluation.py) | Ground-truth generation, Hit Rate / MRR, answer judge |
| [`retrieval_eval.ipynb`](retrieval_eval.ipynb) | Text vs vector vs hybrid, scoped vs global, RRF sweep, query rewriting (**not executed yet**) |
| [`rag_eval.ipynb`](rag_eval.ipynb) | Prompt `basic` vs `cited` with a calibrated judge, error breakdown (**not executed yet**) |
| [`app.py`](app.py), [`db.py`](db.py) | Streamlit UI: pick an edital, ask, see cited answer + excerpts; online relevance judge and thumbs saved to Postgres |
| [`grafana/`](grafana/) | Provisioned datasource + dashboard: volume, "not found" rate, cost, p95 latency, recent conversations, relevance, feedback, questions per edital, latency/tokens/cost over time |
| [`Dockerfile`](Dockerfile), [`docker-compose.yaml`](docker-compose.yaml) | App (model and corpus embeddings baked in at build time), Postgres, Grafana |

## Evaluation criteria (self-check)

| Criterion | Where | State |
|-----------|-------|-------|
| Problem description | This README | ✅ |
| Retrieval flow | Knowledge base (chunks + vectors) + LLM | ✅ |
| Retrieval evaluation | `retrieval_eval.ipynb`: 4 approaches × 2 scopes, RRF sweep, rewriting | 🟡 written, not run |
| LLM evaluation | `rag_eval.ipynb`: 2 prompts, judge calibration | 🟡 written, not run |
| Interface | Streamlit | ✅ |
| Ingestion pipeline | Python script (`ingest.py`, idempotent, `--offline`) | ✅ (1 pt; no orchestrator) |
| Monitoring | Feedback + judge in Postgres, 11-panel Grafana dashboard | ✅ |
| Containerization | Everything in docker-compose | ✅ |
| Reproducibility | Corpus snapshot committed, pinned deps (`uv.lock`) | 🟡 run instructions below; evaluation outputs pending |
| Best practices | Hybrid search, query rewriting (evaluated in the notebook); reranking via RRF | 🟡 pending results |

## What's left

1. **Run the evaluations.** Groq's free tier allows **100 requests/day per model**
   (`x-ratelimit-limit-requests: 100` on gpt-oss-120b, gpt-oss-20b and qwen3.8-27b). The full evaluation needs ~420
   calls: 120 ground-truth questions, 120 query rewrites, 80 RAG answers, 80 judge verdicts and 20 calibration checks.
   That has to be spread over several days, or run on a paid tier. A first ground-truth attempt with Qwen also wrote
   paraphrased questions into the answer field 28% of the time. Field descriptions in `GeneratedQuestion` fix that
   (checked on a sample).
2. Pick the retrieval and prompt from the measured results and update the defaults in `rag.py` / `app.py`.
3. Screenshots of the UI and the Grafana dashboard.
4. Optional: move ingestion into an orchestrator (Kestra from module 3) for the full ingestion score.

## Running

```bash
cd 7-project
cp .env.example .env               # GROQ_API_KEY
docker compose up -d --build       # app :APP_PORT (8501), grafana :3000 (admin/admin), postgres :5432
```

The image build downloads the e5 model (~470 MB) and embeds the 8,372 chunks once (~11 min on CPU).

Locally, without the app container:

```bash
uv sync
uv run python download.py          # e5 model into models/
docker compose up -d postgres grafana
uv run streamlit run app.py        # first start embeds the corpus into data/vectors.npy
```

Re-fetch the corpus (current open tenders, so results will differ): `uv run python ingest.py --limit 40`.

## Decisions so far

| Decision | Why |
|----------|-----|
| Search scoped to one edital in the UI | The user decides on one tender at a time; scoping removes cross-edital confusion (editais share boilerplate from Lei 14.133). The eval measures both scoped and global search. |
| multilingual-e5-small | The corpus is Portuguese; the English MiniLM from modules 2–6 doesn't fit. 512 tokens covers a 1,500-char chunk (module 4's truncation finding). |
| Chunk = tender object + text when embedding | Boilerplate clauses look alike across editais; the object says which one a chunk belongs to. |
| Answer on gpt-oss-120b; judge and question writer on gpt-oss-20b | Qwen (different family) was the first choice for the judge, but its 100 requests/day ran out on ground-truth generation. |
| Online judge rates relevance only | In production there is no reference answer; the offline judge (with reference) lives in `evaluation.py`. |
| Corpus snapshot in git, vectors not | Open tenders disappear from PNCP's "open" listing; vectors are rebuilt deterministically from the snapshot. |
