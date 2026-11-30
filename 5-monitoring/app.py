"""Streamlit chat over the monitored assistant (lessons 03, 08).

    uv run streamlit run app.py
"""
import streamlit as st

from assistant import create_assistant
from db import save_conversation, save_feedback


@st.cache_resource
def get_assistant():
    # Downloading the FAQ and fitting the index takes seconds; do it once per process.
    return create_assistant()


assistant = get_assistant()

st.title("Course Assistant")

user_input = st.text_input("Enter your question:")

if st.button("Ask") and user_input:
    with st.spinner("Processing..."):
        answer = assistant.rag(user_input)

    st.write(answer)

    record = assistant.last_call
    st.caption(
        f"{record.response_time:.2f}s · {record.prompt_tokens} prompt + "
        f"{record.completion_tokens} completion tokens "
        f"({record.reasoning_tokens} reasoning) · ${record.cost:.5f}"
    )

    conversation_id = save_conversation(record, user_input, assistant.course)
    st.session_state.conversation_id = conversation_id


conversation_id = st.session_state.get("conversation_id")

if conversation_id is not None:
    col1, col2 = st.columns(2)

    with col1:
        if st.button("👍", key=f"feedback_up_{conversation_id}"):
            save_feedback(conversation_id, "user", score=1)
            st.success("Thanks!")

    with col2:
        if st.button("👎", key=f"feedback_down_{conversation_id}"):
            save_feedback(conversation_id, "user", score=-1)
            st.success("Thanks for the feedback!")
