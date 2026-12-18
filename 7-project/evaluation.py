"""Ground truth generation, retrieval metrics and the answer judge.

Question writer and judge run on gpt-oss-20b, a smaller model than the answerer
(gpt-oss-120b) with its own rate-limit bucket. A different family (Qwen) was the
first choice, but Groq's free tier allows it only 100 requests/day.
"""
import random
from typing import Literal

from pydantic import BaseModel, Field

from rag import JUDGE_MODEL


class GeneratedQuestion(BaseModel):
    question: str = Field(description="A pergunta do licitante, terminando com '?'")
    answer: str = Field(description="A resposta afirmativa, com o fato do trecho; nunca outra pergunta")


QUESTION_INSTRUCTIONS = """
Você é um empresário que vai participar de uma licitação e está lendo o edital.
A partir do TRECHO, escreva UMA pergunta que um licitante faria e que o trecho responde,
e a resposta correta, curta, com base apenas no trecho.

- Use palavras suas; não copie frases inteiras do trecho.
- A pergunta deve fazer sentido sozinha para quem escolheu este edital (não diga "segundo o trecho").
- Prefira fatos concretos: prazos, valores, documentos exigidos, condições, penalidades.
- Se o trecho não tem nenhum fato útil (sumário, cabeçalho, assinatura), pergunte sobre o objeto da licitação.
""".strip()


class AnswerVerdict(BaseModel):
    verdict: Literal["CORRECT", "PARTLY_CORRECT", "INCORRECT"]
    explanation: str


JUDGE_INSTRUCTIONS = """
Você avalia respostas de um assistente sobre editais de licitação.
Compare a RESPOSTA GERADA com a RESPOSTA DE REFERÊNCIA para a PERGUNTA.

- CORRECT: contém a informação da referência (mesmos valores, prazos, documentos); detalhes extras corretos são aceitáveis.
- PARTLY_CORRECT: parte da informação está certa, mas falta algo importante ou há imprecisão.
- INCORRECT: contradiz a referência, responde outra coisa ou diz que não encontrou a informação.

Diferenças só de formato (ex.: "5 dias" vs "cinco dias") não tornam a resposta errada.
""".strip()


def sample_chunks(chunks, per_tender=3, min_chars=800, seed=42):
    """A few substantive chunks from every edital, so no single long PDF dominates."""
    rng = random.Random(seed)
    by_tender = {}
    for chunk in chunks:
        if len(chunk["text"]) >= min_chars:
            by_tender.setdefault(chunk["tender_id"], []).append(chunk)
    sample = []
    for tender_chunks in by_tender.values():
        sample.extend(rng.sample(tender_chunks, min(per_tender, len(tender_chunks))))
    return sample


def generate_question(client, chunk, model=JUDGE_MODEL):
    response = client.chat.completions.parse(
        model=model,
        messages=[
            {"role": "system", "content": QUESTION_INSTRUCTIONS},
            {"role": "user", "content": f'OBJETO DA LICITAÇÃO: {chunk["object"]}\n\nTRECHO:\n{chunk["text"]}'},
        ],
        response_format=GeneratedQuestion,
    )
    return response.choices[0].message.parsed


def judge_answer(client, question, reference, answer, model=JUDGE_MODEL):
    response = client.chat.completions.parse(
        model=model,
        messages=[
            {"role": "system", "content": JUDGE_INSTRUCTIONS},
            {"role": "user", "content": (
                f"PERGUNTA: {question}\n\nRESPOSTA DE REFERÊNCIA: {reference}\n\nRESPOSTA GERADA: {answer}"
            )},
        ],
        response_format=AnswerVerdict,
    )
    return response.choices[0].message.parsed


def hit_rate(relevance):
    return sum(1 in line for line in relevance) / len(relevance)


def mrr(relevance):
    return sum(
        next((1 / (rank + 1) for rank, rel in enumerate(line) if rel), 0) for line in relevance
    ) / len(relevance)


def evaluate_retrieval(ground_truth, search_fn):
    """search_fn(record) -> chunks; a hit is the chunk the question was written from."""
    relevance = [[int(c["id"] == q["chunk_id"]) for c in search_fn(q)] for q in ground_truth]
    return {"hit_rate": round(hit_rate(relevance), 3), "mrr": round(mrr(relevance), 3)}
