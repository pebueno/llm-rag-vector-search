"""Stream synthetic conversations and feedback into Postgres (lesson 11).

Dashboards need data to look at before real traffic exists. Unlike the course
version, tokens are drawn so that total = prompt + completion and cost follows
the same price table as real calls, so the panels show internally consistent numbers.

    uv run python generate_data.py             # one row per second until Ctrl+C
    uv run python generate_data.py --backfill 500   # 500 rows spread over the last 24h
"""
import random
import sys
import time
from datetime import datetime, timedelta

from db import DB_TIMEZONE, save_conversation, save_feedback
from metrics import PRICES, LLMCallRecord

MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-120b", "openai/gpt-oss-20b"]

SAMPLE = [
    ("How do I install Docker?", "Download Docker Desktop from the official website."),
    ("Can I still join the course?", "Yes, as a self-paced learner. Materials stay available."),
    ("What are the prerequisites?", "Basic Python and familiarity with the command line."),
    ("How do I submit homework?", "Through the course management platform before the deadline."),
    ("When are the office hours?", "Office hours are weekly. Check the calendar for details."),
]

RELEVANCE = ["RELEVANT"] * 6 + ["PARTLY_RELEVANT"] * 3 + ["NON_RELEVANT"]


def fake_record(question, answer):
    model = random.choice(MODELS)
    prompt_tokens = random.randint(500, 1500)
    completion_tokens = random.randint(100, 700)
    input_price, output_price = PRICES[model]
    return LLMCallRecord(
        model=model,
        prompt=question,
        instructions="",
        answer=answer,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        reasoning_tokens=random.randint(30, completion_tokens // 2),
        total_tokens=prompt_tokens + completion_tokens,
        response_time=random.lognormvariate(0.2, 0.5),
        cost=(prompt_tokens * input_price + completion_tokens * output_price) / 1_000_000,
    )


def generate_one(timestamp=None):
    question, answer = random.choice(SAMPLE)
    record = fake_record(question, answer)
    conversation_id = save_conversation(record, question, "synthetic", timestamp)

    if random.random() < 0.7:
        relevance = random.choice(RELEVANCE)
        save_feedback(
            conversation_id,
            "judge",
            relevance=relevance,
            explanation=f"Synthetic verdict: {relevance.lower()}.",
            timestamp=timestamp,
        )

    if random.random() < 0.3:
        score = random.choice([1, 1, 1, 1, -1])
        save_feedback(conversation_id, "user", score=score, timestamp=timestamp)


def backfill(n, hours=24):
    now = datetime.now(DB_TIMEZONE)
    for i in range(n):
        generate_one(now - timedelta(hours=hours) * (1 - i / n))
    print(f"Inserted {n} synthetic conversations over the last {hours}h")


def generate_live():
    print("Starting live data generation (Ctrl+C to stop)...", flush=True)
    while True:
        generate_one()
        time.sleep(1)


if __name__ == "__main__":
    if "--backfill" in sys.argv:
        backfill(int(sys.argv[sys.argv.index("--backfill") + 1]))
    else:
        try:
            generate_live()
        except KeyboardInterrupt:
            print("Stopped.")
