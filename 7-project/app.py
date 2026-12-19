"""Edital Q&A: Streamlit UI (text in pt-BR, like the editais).

    uv run streamlit run app.py
"""
import json
from typing import Literal

import streamlit as st
from dotenv import load_dotenv
from pydantic import BaseModel

from db import init_db, save_conversation, save_feedback
from rag import JUDGE_MODEL, EditalRAG, groq_client
from search import EditalSearch

load_dotenv(".env")


class RelevanceVerdict(BaseModel):
    relevance: Literal["NON_RELEVANT", "PARTLY_RELEVANT", "RELEVANT"]
    explanation: str


RELEVANCE_INSTRUCTIONS = (
    "Você avalia um assistente de editais de licitação. Classifique se a RESPOSTA atende à PERGUNTA: "
    "RELEVANT (responde), PARTLY_RELEVANT (responde em parte) ou NON_RELEVANT (não responde ou "
    "diz que não encontrou). Explique em uma frase."
)


@st.cache_resource
def load():
    init_db()
    search = EditalSearch.load()
    with open("data/tenders.jsonl", encoding="utf-8") as f:
        tenders = [json.loads(line) for line in f]
    return search, tenders, groq_client()


def judge_relevance(client, question, answer):
    """Online judge: no reference answer exists in production, so it rates relevance only."""
    response = client.chat.completions.parse(
        model=JUDGE_MODEL,
        messages=[
            {"role": "system", "content": RELEVANCE_INSTRUCTIONS},
            {"role": "user", "content": f"PERGUNTA: {question}\n\nRESPOSTA: {answer}"},
        ],
        response_format=RelevanceVerdict,
    )
    return response.choices[0].message.parsed


search, tenders, client = load()
rag = EditalRAG(search, client=client)

st.set_page_config(page_title="Edital Q&A", page_icon="📄")
st.title("📄 Edital Q&A")
st.caption("Pergunte sobre editais de licitação de TI abertos no PNCP. As respostas citam o trecho e a página.")

labels = {t["tender_id"]: f'{t["agency"]} ({t["uf"]}): {t["object"][:90]}' for t in tenders}
tender_id = st.selectbox("Edital", options=list(labels), format_func=labels.get)
tender = next(t for t in tenders if t["tender_id"] == tender_id)
st.markdown(f'[Ver no PNCP]({tender["pncp_url"]}) · propostas até {(tender.get("proposals_close") or "?")[:10]}')

question = st.text_input("Sua pergunta", placeholder="Ex.: Qual o prazo de vigência do contrato?")

if st.button("Perguntar", type="primary") and question:
    with st.spinner("Buscando no edital..."):
        result = rag.answer(question, tender_id=tender_id)

    st.markdown(result.answer)
    with st.expander("Trechos usados"):
        for i, chunk in enumerate(result.chunks, start=1):
            st.markdown(f'**[{i}] p. {chunk["page"]}**')
            st.text(chunk["text"])
    st.caption(
        f"{result.response_time:.1f}s · {result.prompt_tokens} + {result.completion_tokens} tokens · "
        f"US$ {result.cost:.5f} · busca {result.retrieval}, prompt {result.prompt_variant}"
    )

    conversation_id = save_conversation(result, tender_id)
    st.session_state.conversation_id = conversation_id

    verdict = judge_relevance(client, question, result.answer)
    save_feedback(conversation_id, "judge", relevance=verdict.relevance, explanation=verdict.explanation)

conversation_id = st.session_state.get("conversation_id")
if conversation_id is not None:
    st.write("A resposta ajudou?")
    col1, col2, _ = st.columns([1, 1, 6])
    if col1.button("👍", key=f"up_{conversation_id}"):
        save_feedback(conversation_id, "user", score=1)
        st.toast("Obrigado!")
    if col2.button("👎", key=f"down_{conversation_id}"):
        save_feedback(conversation_id, "user", score=-1)
        st.toast("Obrigado pelo retorno!")
