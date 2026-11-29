"""Built-in LLM judge: rates each answer's relevance online (lesson 09).

Groq structured output via chat.completions.parse (the course uses responses.parse).
Running this file performs the calibration check from module 4: an answer paired
with the wrong question must come back NON_RELEVANT before the judge's numbers are
worth putting on a dashboard.

    uv run python judge.py
"""
import time
from typing import Literal

from dotenv import load_dotenv
from openai import APIStatusError
from pydantic import BaseModel

from rag_helper import DEFAULT_MODEL, groq_client


class RelevanceVerdict(BaseModel):
    relevance: Literal["NON_RELEVANT", "PARTLY_RELEVANT", "RELEVANT"]
    explanation: str


JUDGE_INSTRUCTIONS = """
You are an expert evaluator for a RAG system.
Analyze the relevance of the generated answer to the given question.

Classify the answer as:
- RELEVANT: the answer addresses the question
- PARTLY_RELEVANT: the answer partially addresses the question
- NON_RELEVANT: the answer does not address the question
""".strip()

JUDGE_PROMPT = """
Question: {question}
Generated Answer: {answer}
""".strip()


def evaluate_relevance(question, answer, client=None, model=DEFAULT_MODEL, attempts=3):
    """Return (relevance, explanation). Retries on transient API errors."""
    client = client or groq_client()
    messages = [
        {"role": "system", "content": JUDGE_INSTRUCTIONS},
        {"role": "user", "content": JUDGE_PROMPT.format(question=question, answer=answer)},
    ]
    for attempt in range(attempts):
        try:
            response = client.chat.completions.parse(
                model=model, messages=messages, response_format=RelevanceVerdict
            )
            verdict = response.choices[0].message.parsed
            return verdict.relevance, verdict.explanation
        except APIStatusError:
            if attempt == attempts - 1:
                raise
            time.sleep(2**attempt)


CALIBRATION = [
    # (question, answer, expected)
    (
        "Can I still join the course?",
        "Yes, you can still join as a self-paced learner. All materials stay available.",
        "RELEVANT",
    ),
    (
        "Can I still join the course?",
        "Run `docker compose down -v` to remove the containers and their volumes.",
        "NON_RELEVANT",
    ),
    (
        "How do I get a certificate?",
        "The homework is submitted through the course management platform.",
        "PARTLY_RELEVANT|NON_RELEVANT",
    ),
]


if __name__ == "__main__":
    load_dotenv()
    for question, answer, expected in CALIBRATION:
        relevance, explanation = evaluate_relevance(question, answer)
        status = "ok" if relevance in expected.split("|") else "MISMATCH"
        print(f"[{status}] expected {expected:28} got {relevance:16} | {explanation}")
