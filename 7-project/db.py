"""PostgreSQL storage for conversations and feedback (same design as module 5).

    uv run python db.py          # create tables (keeps data)
    uv run python db.py --drop   # recreate them empty
"""
import os
import sys
from datetime import datetime

import psycopg

DB_TIMEZONE = datetime.now().astimezone().tzinfo


def get_db_connection():
    return psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5432"),
        dbname=os.getenv("POSTGRES_DB", "edital_qa"),
        user=os.getenv("POSTGRES_USER", "user"),
        password=os.getenv("POSTGRES_PASSWORD", "password"),
    )


def init_db(drop=False):
    with get_db_connection() as conn:
        if drop:
            conn.execute("DROP TABLE IF EXISTS feedback")
            conn.execute("DROP TABLE IF EXISTS conversations")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id SERIAL PRIMARY KEY,
                tender_id TEXT,
                question TEXT NOT NULL,
                rewritten_query TEXT,
                answer TEXT NOT NULL,
                chunk_ids TEXT NOT NULL,
                model TEXT NOT NULL,
                prompt_variant TEXT NOT NULL,
                retrieval TEXT NOT NULL,
                prompt_tokens INTEGER NOT NULL,
                completion_tokens INTEGER NOT NULL,
                response_time FLOAT NOT NULL,
                cost FLOAT NOT NULL,
                timestamp TIMESTAMP WITH TIME ZONE NOT NULL
            )
        """)
        # source: "user" (score +1/-1) or "judge" (relevance + explanation)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS feedback (
                id SERIAL PRIMARY KEY,
                conversation_id INTEGER REFERENCES conversations(id),
                source TEXT NOT NULL,
                relevance TEXT,
                explanation TEXT,
                score INTEGER,
                timestamp TIMESTAMP WITH TIME ZONE NOT NULL
            )
        """)


def save_conversation(result, tender_id, timestamp=None):
    with get_db_connection() as conn:
        row = conn.execute(
            """
            INSERT INTO conversations (
                tender_id, question, rewritten_query, answer, chunk_ids, model,
                prompt_variant, retrieval, prompt_tokens, completion_tokens,
                response_time, cost, timestamp
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                tender_id,
                result.question,
                result.rewritten_query,
                result.answer,
                ",".join(c["id"] for c in result.chunks),
                result.model,
                result.prompt_variant,
                result.retrieval,
                result.prompt_tokens,
                result.completion_tokens,
                result.response_time,
                result.cost,
                timestamp or datetime.now(DB_TIMEZONE),
            ),
        ).fetchone()
    return row[0]


def save_feedback(conversation_id, source, relevance=None, explanation=None, score=None):
    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT INTO feedback (conversation_id, source, relevance, explanation, score, timestamp)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (conversation_id, source, relevance, explanation, score, datetime.now(DB_TIMEZONE)),
        )


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv(".env")
    init_db(drop="--drop" in sys.argv)
    print("Database initialized")
