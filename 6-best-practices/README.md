# Module 6 — Best Practices

> LLM Zoomcamp 2026 · [course module](https://github.com/DataTalksClub/llm-zoomcamp/tree/main/06-best-practices) (optional, recorded in 2024, no homework)

The lessons list five ways to improve RAG retrieval: small-to-big chunks, metadata, **hybrid search**, query
rewriting and **reranking**. They then implement the two in bold in Elasticsearch. This folder reruns that comparison
on the course FAQ (948 records) against the course ground truth (4,627 generated questions).

---

## What's in this folder

| File | What it does | Course lessons |
|------|--------------|----------------|
| [`hybrid_search.ipynb`](hybrid_search.ipynb) | Index with 3 vector fields; keyword, vector, hybrid (score sum) and manual RRF; RRF sweep; truncation check | 02, 03 |
| [`embedder.py`](embedder.py) | ONNX `multi-qa-MiniLM-L6-cos-v1` (the course's model) with an explicit 512-token limit | — |
| [`download.py`](download.py) | Downloads that model's ONNX export (no PyTorch) | — |
| [`docker-compose.yml`](docker-compose.yml) | Elasticsearch 8.17, single node, security off | 02 |
| `data/` | Course files: `documents-with-ids.json`, `ground-truth-data.csv` | — |

Lesson 04 (the same hybrid query through LangChain's `ElasticsearchRetriever`) was read but not rerun. It wraps the
same request body, so its results would match "hybrid (score sum)" and it would add three LangChain packages.
Lesson 05 (other techniques) has no code.

---

## Results

Hit Rate@5 / MRR@5, 4,627 questions, every search filtered by course:

| Retriever | Hit Rate | MRR |
|-----------|----------|-----|
| Keyword (`question^3`, `text`, `section`) | 0.740 | 0.602 |
| Vector: `question` | 0.774 | 0.666 |
| Vector: `text` | 0.828 | 0.707 |
| **Vector: `question + text`** | **0.917** | **0.824** |
| Hybrid: `query` + `knn` in one request (scores summed) | 0.754 | 0.615 |
| Hybrid: manual RRF, k=60, top 5 from each | 0.901 | 0.761 |
| Hybrid: RRF, k=1, top 20 from each (best fusion) | 0.910 | 0.796 |

Course reference: hybrid 0.917 / 0.824, hybrid + RRF 0.925 / 0.851.

---

## Findings

### 1. In Elasticsearch's native hybrid, BM25 drowns out the vector score
Sending `query` and `knn` together makes Elasticsearch **add** the two scores. BM25 scores are unbounded (often 10–30),
while cosine similarity is at most 1. The keyword side decides the ranking, and the result (0.754) is barely
better than keyword alone (0.740) and far below vector alone (0.917). The lessons don't mention the scale mismatch.
To make a sum work, normalise both scores or scale the keyword side down with `boost`. RRF avoids the problem
because it only uses ranks.

The course's "hybrid without reranking" figure (0.917 / 0.824) is identical to **vector-only** here, to three
decimals. I can't tell from the lesson alone whether that is a coincidence or a sign that its hybrid query was
dominated by the vector side.

### 2. Fusion can't beat the stronger retriever when the other one is much weaker
RRF gives keyword and vector the same weight. Here vector `question + text` is far ahead (MRR 0.824 vs 0.602), so every
fused variant **lowers** MRR. The best fused setting (k=1, 20 candidates per list) reaches 0.796. Deeper lists and a
small `k` help, since they let a strong vector hit outrank a mediocre keyword one, but they don't close the gap.
In [module 4](../4-evaluation/README.md#3-hybrid-search-wins-and-its-k-hardly-matters) hybrid won, because there the
two retrievers were about equally strong and missed different questions. Measure both retrievers alone before fusing
them.

### 3. Truncation only hurts when it removes most of the text
The Xenova `tokenizer.json` for this model cuts at 250 tokens, and 14.7% of FAQ records are longer (p95: 408). For
those, the 250-token vector differs noticeably from the full one (cosine as low as 0.67), yet retrieval barely moves:
0.912 vs 0.917. A FAQ record leads with its question and first sentences, which carry most of the signal. Compare
[module 4](../4-evaluation/README.md#2-keyword-beats-vector-was-partly-a-truncation-artifact), where 2000-character
chunks cut at 128 tokens lost three quarters of their text and vector search dropped sharply. The check is still
cheap and worth doing. Whether the cut matters depends on how the text is structured.

### 4. Index `question + text` together
Vector search on the combined field beats either field alone by 9–14 points of Hit Rate. Short questions alone lack
the vocabulary of the answers, and the answer text alone lacks the phrasing users ask in.

---

## Decisions and deviations

| Decision | Why |
|----------|-----|
| ONNX export of the course's model instead of `sentence-transformers` | Same weights, no PyTorch (~2 GB); reused from module 4's embedder. |
| `tokenizers<1` | 1.0 removed `enable_truncation` / `enable_padding`, which the embedder uses. |
| Manual RRF only | Built-in `rank: {rrf: {}}` needs a paid licence, as the lesson says. |
| Each retriever runs once per question, and all metrics come from the cached lists | ~23k requests in 2 min instead of ~140k; an `assert` checks that cached fusion equals a live `rrf_search`. |
| LangChain lesson not rerun | It wraps the same query (see above); no new result for three extra dependencies. |

---

## Running

```bash
cd 6-best-practices
uv sync
uv run python download.py       # ONNX model into models/
docker compose up -d            # Elasticsearch on :9200 (ES_PORT to change)
uv run jupyter notebook hybrid_search.ipynb
```

---

## Where this shows up in Sentinel AI

[Sentinel AI](https://github.com/pebueno/sentinel-ai) evaluates keyword, vector and hybrid retrieval
([`notebooks/01-retrieval-eval.ipynb`](https://github.com/pebueno/sentinel-ai/blob/master/notebooks/01-retrieval-eval.ipynb)).
Finding 2 shows up there in its extreme form:

| Sentinel retriever | Hit Rate@5 | MRR@5 |
|--------------------|-----------|-------|
| Keyword (minsearch) | 1.000 | 0.955 |
| Vector (pgvector) | 0.068 | 0.037 |
| Hybrid (RRF) | 0.932 | 0.554 |

Its vector search was broken by the IVFFlat bug found in
[module 2](../2-vector-search/README.md#3-ivfflat-pitfalls-in-pgvector-and-the-bug-behind-sentinel-ais-vector-score).
RRF gave that near-random list equal weight, and fusion cut keyword's MRR from 0.955 to 0.554. Once the index is
fixed, the comparison needs to be rerun before choosing hybrid.

---

## References

- Course module: [06-best-practices](https://github.com/DataTalksClub/llm-zoomcamp/tree/main/06-best-practices)
- [Elasticsearch: combining kNN with a query](https://www.elastic.co/guide/en/elasticsearch/reference/current/knn-search.html#_combine_approximate_knn_with_other_features)
- Cormack, Clarke & Büttcher, [Reciprocal Rank Fusion](https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf) (SIGIR 2009)
