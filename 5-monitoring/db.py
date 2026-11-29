"""PostgreSQL storage for conversations (lessons 05-06).

The course splits this into db_init/db_save/db_query; one module here, since every
function shares the same connection settings.

    uv run python db.py          # create tables (keeps existing data)
    uv run python db.py --drop   # recreate them empty
"""
import os
import sys
from dataclasses import dataclass
from datetime import datetime

import psycopg
from dotenv import load_dotenv

load_dotenv()

DB_TIMEZONE = datetime.now().astimezone().tzinfo


@dataclass
class Stats:
    total: int
    avg_response_time: float
    total_cost: float
    avg_tokens: float


def get_db_connection():
    return psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5432"),
        dbname=os.getenv("POSTGRES_DB", "course_assistant"),
        user=os.getenv("POSTGRES_USER", "user"),
        password=os.getenv("POSTGRES_PASSWORD", "password"),
    )


def init_db(drop=False):
    with get_db_connection() as conn:
        if drop:
            conn.execute("DROP TABLE IF EXISTS conversations CASCADE")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id SERIAL PRIMARY KEY,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                course TEXT NOT NULL,
                model TEXT NOT NULL,
                instructions TEXT NOT NULL,
                prompt TEXT NOT NULL,
                prompt_tokens INTEGER NOT NULL,
                completion_tokens INTEGER NOT NULL,
                reasoning_tokens INTEGER NOT NULL,
                total_tokens INTEGER NOT NULL,
                response_time FLOAT NOT NULL,
                cost FLOAT NOT NULL,
                timestamp TIMESTAMP WITH TIME ZONE NOT NULL
            )
        """)
        if drop:
            conn.execute("DROP TABLE IF EXISTS feedback")
        # source is "user" (thumbs, score +1/-1) or "judge" (relevance + explanation).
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


def save_feedback(
    conversation_id, source, relevance=None, explanation=None, score=None, timestamp=None
):
    timestamp = timestamp or datetime.now(DB_TIMEZONE)
    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT INTO feedback (
                conversation_id, source, relevance, explanation, score, timestamp
            ) VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (conversation_id, source, relevance, explanation, score, timestamp),
        )


def save_conversation(record, question, course, timestamp=None):
    timestamp = timestamp or datetime.now(DB_TIMEZONE)
    with get_db_connection() as conn:
        row = conn.execute(
            """
            INSERT INTO conversations (
                question, answer, course, model, instructions, prompt,
                prompt_tokens, completion_tokens, reasoning_tokens, total_tokens,
                response_time, cost, timestamp
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                question,
                record.answer,
                course,
                record.model,
                record.instructions,
                record.prompt,
                record.prompt_tokens,
                record.completion_tokens,
                record.reasoning_tokens,
                record.total_tokens,
                record.response_time,
                record.cost,
                timestamp,
            ),
        ).fetchone()
    return row[0]


def get_conversations(limit=10):
    """Latest conversations as dicts (id, question, answer and metrics), newest first."""
    with get_db_connection() as conn:
        cur = conn.execute(
            """
            SELECT id, question, answer, course, model,
                   prompt_tokens, completion_tokens, reasoning_tokens, total_tokens,
                   response_time, cost, timestamp
            FROM conversations
            ORDER BY timestamp DESC
            LIMIT %s
            """,
            (limit,),
        )
        columns = [c.name for c in cur.description]
        return [dict(zip(columns, row)) for row in cur.fetchall()]


def get_stats():
    with get_db_connection() as conn:
        row = conn.execute("""
            SELECT COUNT(*),
                   COALESCE(AVG(response_time), 0),
                   COALESCE(SUM(cost), 0),
                   COALESCE(AVG(total_tokens), 0)
            FROM conversations
        """).fetchone()
    return Stats(
        total=row[0],
        avg_response_time=row[1],
        total_cost=row[2],
        avg_tokens=float(row[3]),
    )


def get_feedback_stats():
    """Judge relevance counts and user thumbs up/down (lesson 10)."""
    with get_db_connection() as conn:
        relevance = dict(conn.execute("""
            SELECT relevance, COUNT(*) FROM feedback
            WHERE source = 'judge' GROUP BY relevance
        """).fetchall())
        thumbs_up, thumbs_down = conn.execute("""
            SELECT COUNT(*) FILTER (WHERE score > 0), COUNT(*) FILTER (WHERE score < 0)
            FROM feedback WHERE source = 'user'
        """).fetchone()
    return {"relevance": relevance, "thumbs_up": thumbs_up, "thumbs_down": thumbs_down}


if __name__ == "__main__":
    init_db(drop="--drop" in sys.argv)
    print("Database initialized")
