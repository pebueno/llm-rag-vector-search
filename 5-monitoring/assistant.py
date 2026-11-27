"""Build the monitored assistant; run one question from the command line.

    uv run python assistant.py "How do I join the course?"
"""
import sys

from dotenv import load_dotenv

from db import save_conversation

from ingest import build_index, load_faq_data
from metrics import RAGWithMetrics
from rag_helper import groq_client


def create_assistant():
    load_dotenv()
    index = build_index(load_faq_data())
    return RAGWithMetrics(index=index, llm_client=groq_client())


if __name__ == "__main__":
    query = sys.argv[1] if len(sys.argv) > 1 else "How do I join the course?"

    assistant = create_assistant()
    print(assistant.rag(query))
    print(assistant.last_call)

    conversation_id = save_conversation(assistant.last_call, query, assistant.course)
    print(f"Saved conversation {conversation_id}")
