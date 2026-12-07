"""Per-call metrics for the RAG assistant (lesson 04).

Groq returns OpenAI chat-completions usage (prompt/completion tokens), not the
Responses API's input/output tokens. gpt-oss-120b is a reasoning model: its hidden
reasoning is billed inside completion_tokens (module 3), so cost comes from the
reported usage, never from the answer's length.
"""
import time
from dataclasses import dataclass, field
from datetime import datetime

from rag_helper import RAGBase

# USD per 1M tokens (input, output), from groq.com/pricing.
# Groq raised gpt-oss prices on 2026-12-01 (120b was 0.15 / 0.60, 20b was
# 0.075 / 0.30); rows stored before that keep the cost computed at the old price.
PRICES = {
    "openai/gpt-oss-120b": (0.33, 0.71),
    "openai/gpt-oss-20b": (0.17, 0.36),
}


@dataclass
class LLMCallRecord:
    model: str
    prompt: str
    instructions: str
    answer: str
    prompt_tokens: int
    completion_tokens: int
    reasoning_tokens: int
    total_tokens: int
    response_time: float
    cost: float
    timestamp: datetime = field(default_factory=datetime.now)


def calculate_cost(model, usage):
    input_price, output_price = PRICES.get(model, (0.0, 0.0))
    return (
        usage.prompt_tokens * input_price + usage.completion_tokens * output_price
    ) / 1_000_000


def reasoning_tokens(usage):
    details = getattr(usage, "completion_tokens_details", None)
    return (getattr(details, "reasoning_tokens", None) or 0) if details else 0


class RAGWithMetrics(RAGBase):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_call: LLMCallRecord | None = None

    def llm(self, prompt):
        start_time = time.time()
        response = super().llm(prompt)
        response_time = time.time() - start_time
        self.last_call = self._record(prompt, response, response_time)
        return response

    def _record(self, prompt, response, response_time):
        usage = response.usage
        return LLMCallRecord(
            model=self.model,
            prompt=prompt,
            instructions=self.instructions,
            answer=response.choices[0].message.content,
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            reasoning_tokens=reasoning_tokens(usage),
            total_tokens=usage.total_tokens,
            response_time=response_time,
            cost=calculate_cost(self.model, usage),
        )
