"""RAG over edital chunks: retrieve, build a cited prompt, answer on Groq.

Two prompt variants are kept for the LLM evaluation (rag_eval.ipynb).
"cited" is the app's default for now; the comparison has not been run yet
(work in progress, see README).
"""
import os
import time
from dataclasses import dataclass, field
from datetime import datetime

from openai import OpenAI

ANSWER_MODEL = "openai/gpt-oss-120b"
JUDGE_MODEL = "openai/gpt-oss-20b"

# USD per 1M tokens (input, output), groq.com/pricing after the 2026-12-01 change.
PRICES = {
    "openai/gpt-oss-120b": (0.33, 0.71),
    "openai/gpt-oss-20b": (0.17, 0.36),
}

PROMPTS = {
    # Course-style baseline, translated to the domain.
    "basic": {
        "instructions": (
            "Você responde perguntas sobre editais de licitação usando apenas o CONTEXTO. "
            'Se a resposta não estiver no contexto, responda "Não encontrei essa informação no edital."'
        ),
        "template": "PERGUNTA: {question}\n\nCONTEXTO:\n{context}",
    },
    # Numbered excerpts with page numbers; the answer must cite them.
    "cited": {
        "instructions": (
            "Você é um analista de licitações. Responda em português, de forma direta, usando apenas "
            "os trechos numerados do edital fornecidos.\n"
            "- Cite os trechos usados no formato [n] e a página (p. X).\n"
            "- Copie valores, prazos e percentuais exatamente como aparecem.\n"
            "- Se os trechos não contêm a resposta, diga \"Não encontrei essa informação no edital.\" "
            "e não use conhecimento geral sobre a Lei 14.133."
        ),
        "template": "PERGUNTA: {question}\n\nTRECHOS DO EDITAL:\n{context}",
    },
}

REWRITE_INSTRUCTIONS = (
    "Reescreva a pergunta do usuário como uma consulta de busca para um edital de licitação: "
    "use os termos que um edital usaria (ex.: 'habilitação', 'garantia contratual', "
    "'prazo de vigência'), sem explicar nada. Responda só com a consulta."
)


def groq_client():
    return OpenAI(
        api_key=os.getenv("GROQ_API_KEY"),
        base_url="https://api.groq.com/openai/v1",
    )


@dataclass
class Answer:
    question: str
    answer: str
    chunks: list
    model: str
    prompt_variant: str
    retrieval: str
    rewritten_query: str | None
    prompt_tokens: int
    completion_tokens: int
    response_time: float
    cost: float
    timestamp: datetime = field(default_factory=datetime.now)


def build_context(chunks):
    return "\n\n".join(
        f'[{i}] (p. {c["page"]}) {c["text"]}' for i, c in enumerate(chunks, start=1)
    )


def cost_of(model, usage):
    input_price, output_price = PRICES.get(model, (0.0, 0.0))
    return (usage.prompt_tokens * input_price + usage.completion_tokens * output_price) / 1e6


class EditalRAG:

    def __init__(self, search, client=None, model=ANSWER_MODEL, prompt_variant="cited",
                 retrieval="hybrid", rewrite=False, num_results=5):
        self.search = search
        self.client = client or groq_client()
        self.model = model
        self.prompt_variant = prompt_variant
        self.retrieval = retrieval
        self.rewrite = rewrite
        self.num_results = num_results

    def rewrite_query(self, question):
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": REWRITE_INSTRUCTIONS},
                {"role": "user", "content": question},
            ],
        )
        return response.choices[0].message.content.strip(), response.usage

    def retrieve(self, query, tender_id=None):
        search_fn = getattr(self.search, self.retrieval)
        return search_fn(query, tender_id=tender_id, num_results=self.num_results)

    def answer(self, question, tender_id=None):
        start = time.time()
        prompt_tokens = completion_tokens = 0
        cost = 0.0

        query, rewritten = question, None
        if self.rewrite:
            rewritten, usage = self.rewrite_query(question)
            query = rewritten
            prompt_tokens, completion_tokens = usage.prompt_tokens, usage.completion_tokens
            cost += cost_of(self.model, usage)

        chunks = self.retrieve(query, tender_id)
        prompt = PROMPTS[self.prompt_variant]
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": prompt["instructions"]},
                {"role": "user", "content": prompt["template"].format(
                    question=question, context=build_context(chunks))},
            ],
        )
        usage = response.usage
        return Answer(
            question=question,
            answer=response.choices[0].message.content,
            chunks=chunks,
            model=self.model,
            prompt_variant=self.prompt_variant,
            retrieval=self.retrieval,
            rewritten_query=rewritten,
            prompt_tokens=prompt_tokens + usage.prompt_tokens,
            completion_tokens=completion_tokens + usage.completion_tokens,
            response_time=time.time() - start,
            cost=cost + cost_of(self.model, usage),
        )
