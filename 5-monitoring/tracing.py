"""Homework 5: OpenTelemetry traces for the course-lessons RAG.

The course starter (gitsource + minsearch over the 72 lesson pages at commit
8c1834d) with three changes for this repo:
- Groq chat.completions instead of the Responses API, so usage fields are
  prompt_tokens/completion_tokens; they are recorded as the homework's
  input_tokens/output_tokens attribute names.
- RAGTraced wraps rag(), search() and llm() in spans (Q1) and sets tokens,
  reasoning tokens and cost on the llm span (Q2).
- SQLiteSpanExporter (Q4) also stores trace_id and the parent span, so a query
  can tell which llm span belongs to which rag call.
"""
import sqlite3

from gitsource import GithubRepositoryDataReader
from minsearch import Index
from opentelemetry import trace
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult

from metrics import calculate_cost, reasoning_tokens
from rag_helper import RAGBase

COMMIT = "8c1834d"
QUERY = "How does the agentic loop keep calling the model until it stops?"


def load_lessons():
    reader = GithubRepositoryDataReader(
        repo_owner="DataTalksClub",
        repo_name="llm-zoomcamp",
        commit_id=COMMIT,
        allowed_extensions={"md"},
        filename_filter=lambda path: "/lessons/" in path,
    )
    return [file.parse() for file in reader.read()]


def build_index(documents):
    index = Index(text_fields=["content"], keyword_fields=["filename"])
    index.fit(documents)
    return index


class LessonsRAG(RAGBase):
    """The starter's RAGBase: plain text search over lesson pages."""

    def search(self, query, num_results=5):
        return self.index.search(query, num_results=num_results)

    def build_context(self, search_results):
        lines = []
        for doc in search_results:
            lines.append(doc["filename"])
            lines.append(doc["content"])
            lines.append("")
        return "\n".join(lines).strip()


class RAGTraced(LessonsRAG):
    """Pass tracer= to send spans to a specific TracerProvider; the default is
    the global one. OTel allows setting the global provider only once per
    process, so the notebook uses one provider per exporter instead."""

    def __init__(self, *args, tracer=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.tracer = tracer or trace.get_tracer("llm-zoomcamp")

    def search(self, query, num_results=5):
        with self.tracer.start_as_current_span("search") as span:
            span.set_attribute("query", query)
            results = super().search(query, num_results=num_results)
            span.set_attribute("num_results", len(results))
            return results

    def llm(self, prompt):
        with self.tracer.start_as_current_span("llm") as span:
            response = super().llm(prompt)
            usage = response.usage
            span.set_attribute("model", self.model)
            span.set_attribute("input_tokens", usage.prompt_tokens)
            span.set_attribute("output_tokens", usage.completion_tokens)
            span.set_attribute("reasoning_tokens", reasoning_tokens(usage))
            span.set_attribute("cost", calculate_cost(self.model, usage))
            return response

    def rag(self, query):
        with self.tracer.start_as_current_span("rag") as span:
            span.set_attribute("query", query)
            return super().rag(query)


class SQLiteSpanExporter(SpanExporter):

    def __init__(self, db_path="traces.db"):
        # The span processor may call export from another thread.
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS spans (
                trace_id TEXT,
                span_id TEXT,
                parent_id TEXT,
                name TEXT,
                start_time INTEGER,
                end_time INTEGER,
                input_tokens INTEGER,
                output_tokens INTEGER,
                reasoning_tokens INTEGER,
                cost REAL
            )
        """)
        self.conn.commit()

    def export(self, spans):
        for span in spans:
            attrs = dict(span.attributes or {})
            self.conn.execute(
                "INSERT INTO spans VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    format(span.context.trace_id, "032x"),
                    format(span.context.span_id, "016x"),
                    format(span.parent.span_id, "016x") if span.parent else None,
                    span.name,
                    span.start_time,
                    span.end_time,
                    attrs.get("input_tokens"),
                    attrs.get("output_tokens"),
                    attrs.get("reasoning_tokens"),
                    attrs.get("cost"),
                ),
            )
        self.conn.commit()
        return SpanExportResult.SUCCESS

    def shutdown(self):
        self.conn.close()

    def force_flush(self, timeout_millis=30000):
        return True
