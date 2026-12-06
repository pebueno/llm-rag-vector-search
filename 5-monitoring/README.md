# Module 5 — Monitoring

> LLM Zoomcamp 2026 · [course module](https://github.com/DataTalksClub/llm-zoomcamp/tree/main/05-monitoring) · [homework spec](https://github.com/DataTalksClub/llm-zoomcamp/blob/main/cohorts/2026/05-monitoring/homework.md)

Offline evaluation ([module 4](../4-evaluation/)) can't show how a RAG system behaves with real users. This module
wraps the FAQ RAG in a Streamlit chat. Every call's tokens, cost and latency go to PostgreSQL, next to thumbs up/down
and a built-in LLM judge's verdict. Streamlit and Grafana dashboards read from that table. The homework does the same
with **OpenTelemetry** traces stored in SQLite.

---

## What's in this folder

| File | What it does | Course lessons |
|------|--------------|----------------|
| [`rag_helper.py`](rag_helper.py) | FAQ RAG on Groq; `llm()` returns the raw response so subclasses can read usage | 02 |
| [`ingest.py`](ingest.py) | Loads the DataTalks.Club FAQ (1,525 records, 7 courses) into minsearch | 02 |
| [`metrics.py`](metrics.py) | `LLMCallRecord`, `RAGWithMetrics`, Groq price table, reasoning-token extraction | 04 |
| [`assistant.py`](assistant.py) | Builds the monitored assistant; CLI that answers one question and saves it | 02, 05 |
| [`db.py`](db.py) | `conversations` and `feedback` tables, save and query functions, stats | 05, 06, 08 |
| [`judge.py`](judge.py) | Relevance judge (structured output); `python judge.py` runs a calibration check | 09 |
| [`app.py`](app.py) | Streamlit chat: answer, metrics, judge verdict, 👍/👎 | 03, 08, 09 |
| [`dashboard.py`](dashboard.py) | Streamlit dashboard: totals, cost/latency/tokens over time, relevance, thumbs | 07, 10 |
| [`generate_data.py`](generate_data.py) | Synthetic traffic, live or `--backfill N` over the last 24h | 11 |
| [`grafana/`](grafana/) | Provisioned datasource and a 7-panel dashboard, no UI setup | 12 |
| [`Dockerfile`](Dockerfile), [`docker-compose.yaml`](docker-compose.yaml) | Postgres + Grafana + the chat app | 13 |
| [`tracing.py`](tracing.py) | Homework: `RAGTraced` (spans for rag/search/llm) and `SQLiteSpanExporter` | — |
| [`homework.ipynb`](homework.ipynb) | Homework 5, executed | — |

Lesson 14 (next steps: Logfire, Langfuse, Phoenix, alerting) was read; the homework covers the OTel part.

---

## Homework 5 results

| Q | Measured | Answer |
|---|----------|--------|
| 1 | One trace with 3 spans: `search`, `llm`, `rag` (children finish first) | **3** |
| 2 | 7,174 input tokens on the first run | **7000** |
| 3 | API call without rate-limit waits: 1.0–1.4 s over 7 calls; `search` ~1 ms | **500-2000ms** |
| 4 | `rag`, `search`, `llm` | **`rag`, `search`, and `llm`** |
| 5 | `llm` 58.4 s total vs `search` 2.6 ms | **`llm`** |
| 6 | Same prompt every run (verified by hash); Groq reported 10,502–11,270 input tokens (7.3% spread) | **They're identical** (see finding 1) |

---

## Findings

### 1. The provider's token count is not stable, even for a byte-identical prompt
Q6 expects identical input tokens, since minsearch is deterministic and the prompt doesn't change. The prompt was
in fact identical (same SHA-1 every run), but Groq reported **7,174, 10,502, 10,758, 11,014 and 11,270** prompt tokens
for it. The values differ by exact multiples of 256. In a separate probe the rate limiter's `x-ratelimit-remaining-tokens`
header dropped by about 7.7k for a call reported as 11,270 prompt tokens. That matches the 7,174 count plus the
completion, not the reported usage.

Consequences for monitoring:
- An "input tokens changed" alert has to tolerate provider noise, or compare a hash of the prompt instead.
- Cost computed from reported usage carries the same noise (+57% on the high readings). Usage is still the right
  source, because it is what gets billed, but day-to-day cost swings aren't necessarily caused by the app.

### 2. SDK retries hide inside the span
Most `llm` spans in Q3 took **30–60 s**, while the API call itself takes 1.0–1.4 s. The free tier allows 8,000
tokens/minute and each call is ~7.5k, so nearly every call hits a 429. The `openai` client then retries with backoff by
itself (`max_retries=2` by default), and all of that waiting lands inside the `llm` span. The span is right about what
the user waited for. It is wrong if you read it as model latency. Fix: set `max_retries=0` and retry in your own loop,
with each attempt as a child span or span event, so rate limiting shows up as its own series.

### 3. Reasoning tokens are a steady ~15–20% of output
`gpt-oss-120b` reasons before answering. Across the chat and homework runs, 72–133 of every 400–750 completion tokens
were reasoning (79/394, 103/536, 91/486). They're billed as output and never shown, so `metrics.py` stores
`reasoning_tokens` as a separate column and both dashboards plot it next to completion tokens.

### 4. The judge was calibrated before its numbers went on a dashboard
Module 4's rule: a judge has to fail obvious negatives first. `python judge.py` feeds it a correct answer, an
off-topic answer and a near-miss. It returned RELEVANT / NON_RELEVANT / NON_RELEVANT as expected, so its verdicts
became the dashboard's relevance panel.

---

## Decisions and deviations

| Decision | Why |
|----------|-----|
| Groq `chat.completions` (`prompt_tokens` / `completion_tokens`) | Course uses OpenAI's Responses API (`input_tokens` / `output_tokens`); Groq has chat completions only. Homework attributes keep the course's names. |
| Answer-weighted boost (`answer: 2.0`) in `search()` | The best boost in module 4's validated grid search; the course keeps `question: 3.0`. |
| One `db.py` instead of `db_init` / `db_save` / `db_query` / `db_feedback` | Same connection settings everywhere; `CREATE TABLE IF NOT EXISTS` so re-running init keeps data (`--drop` to reset). |
| `reasoning_tokens` column | Finding 3: hidden output that is billed. |
| Synthetic data with `total = prompt + completion` and price-table cost | The course generator draws all three independently, so its token and cost panels contradict each other. |
| Grafana datasource and dashboard provisioned from files | Starting the stack gives a working dashboard; the course builds the panels by hand in the UI. |
| `RAGTraced(tracer=...)` with one `TracerProvider` per exporter | OTel lets the global provider be set once per process; the homework swaps console → SQLite in the same notebook. |
| `trace_id` / `parent_id` columns in the span table | Lets SQL join an `llm` span to its `rag` call (the homework schema has neither). |
| `APP_PORT` for the Streamlit container | Windows (Hyper-V) reserves ports 8393–8992, so 8501 can't be bound; 8301 works. |

---

## Running

```bash
cd 5-monitoring
cp .env.example .env            # GROQ_API_KEY; set APP_PORT=8301 on Windows if 8501 is reserved
uv sync

docker compose up -d            # postgres :5432, grafana :3000 (admin/admin), chat app :APP_PORT
uv run python db.py             # create tables
uv run python generate_data.py --backfill 300    # optional: data for the dashboards

uv run streamlit run app.py                         # chat on the host (or use the container)
uv run streamlit run dashboard.py --server.port 8502
```

Grafana opens at `http://localhost:3000/d/course-assistant`.

Homework: `uv run jupyter notebook homework.ipynb` (no Docker; spans go to `traces.db`).

---

## Where this shows up in Sentinel AI

[Sentinel AI](https://github.com/pebueno/sentinel-ai) already logs to Postgres and has a Grafana dashboard and an LLM
judge. This module suggests three checks there:
- [`src/monitoring/database.py`](https://github.com/pebueno/sentinel-ai/blob/master/src/monitoring/database.py) stores
  input and output tokens only. Reasoning tokens (finding 3) are mixed into output and can't be charted on their own.
- Its judge rejected 100% of answers in two prompt variants ([module 4](../4-evaluation/README.md#where-this-shows-up-in-sentinel-ai)).
  The calibration script here is the missing test before that panel can be trusted.
- [`src/agent/loop.py`](https://github.com/pebueno/sentinel-ai/blob/master/src/agent/loop.py) times the whole agent loop
  with `perf_counter`, so finding 2 applies: SDK retries are counted as response time.

---

## References

- Course module: [05-monitoring](https://github.com/DataTalksClub/llm-zoomcamp/tree/main/05-monitoring)
- [OpenTelemetry Python: traces](https://opentelemetry.io/docs/languages/python/instrumentation/)
- [Grafana provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/)
- [Groq rate limits](https://console.groq.com/docs/rate-limits) and [pricing](https://groq.com/pricing)
