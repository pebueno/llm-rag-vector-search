"""Streamlit dashboard over the stored conversations (lessons 07 and 10).

    uv run streamlit run dashboard.py --server.port 8502
"""
import pandas as pd
import streamlit as st

from db import get_conversations, get_feedback_stats, get_stats

st.title("Course Assistant Dashboard")

stats = get_stats()

col1, col2, col3, col4 = st.columns(4)
col1.metric("Total conversations", stats.total)
col2.metric("Avg response time", f"{stats.avg_response_time:.2f}s")
col3.metric("Total cost", f"${stats.total_cost:.4f}")
col4.metric("Avg tokens", f"{stats.avg_tokens:.0f}")

df = pd.DataFrame(get_conversations(limit=100))

if df.empty:
    st.info("No conversations yet. Ask something in the chat app first.")
    st.stop()

st.subheader("Cost over time")
st.line_chart(df, x="timestamp", y="cost")

st.subheader("Response time over time")
st.line_chart(df, x="timestamp", y="response_time")

st.subheader("Completion vs reasoning tokens")
st.line_chart(df, x="timestamp", y=["completion_tokens", "reasoning_tokens"])

feedback = get_feedback_stats()

st.subheader("Judge relevance")
st.bar_chart(pd.Series(feedback["relevance"], name="count"))

st.subheader("User feedback")
col1, col2 = st.columns(2)
col1.metric("👍", feedback["thumbs_up"])
col2.metric("👎", feedback["thumbs_down"])

st.subheader("Recent conversations")
for row in df.head(20).itertuples():
    st.write(f"**{row.question[:80]}**")
    st.write(f"{row.answer[:200]}...")
    st.caption(f"{row.response_time:.2f}s · ${row.cost:.5f}")
    st.divider()
