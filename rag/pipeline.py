"""The question-answering pipeline: rewrite -> hybrid search -> rerank -> grounded answer.

Shared by the command-line tool (ask.py) and, later, the chat API Lambda.

    retrieve(...)       rewrite the question if there is history, search, rerank
    stream_answer(...)  stream a grounded answer that cites the passages as [n]
    sources_of(...)     the passages as a list for the UI (number, document, section, score)

History uses the same shape as the frontend: [{"role": "user"|"assistant", "content": "..."}].
"""
from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass, field

from openai import OpenAI

from ingest_core import Db
from retrieval import Candidate, hybrid_search, rerank

CHAT_MODEL = "gpt-4.1-mini"
HISTORY_MESSAGES = 6        # last N messages used for rewriting and answering
HISTORY_CHARS = 1500        # each history message is cut to this length

REWRITE_SYSTEM = """You rewrite the user's latest message into a standalone search query for a knowledge \
base about Insurellm, an insurance technology company (its products, employees, contracts and clients).

Use the conversation only to resolve references such as "it", "they", "that product" or "the second one".
Rules:
- Replace each reference with the plain name it refers to (e.g. "it" -> "Bizllm"). Do not add \
descriptions, explanations or other details from the conversation.
- Keep the user's wording otherwise, and keep the question short.
- Keep every name, number and identifier exactly as written.
- Do not answer the question.
- If the latest message is already standalone, return it unchanged.

Examples:
Conversation: User: what is bizllm? / Assistant: Bizllm is Insurellm's commercial insurance platform...
Latest message: how much does it cost?
Rewritten: How much does Bizllm cost?

Conversation: User: tell me about Avery Lancaster / Assistant: Avery Lancaster is the co-founder and CEO...
Latest message: when did she start?
Rewritten: When did Avery Lancaster start at Insurellm?

Return only the rewritten question, nothing else."""

ANSWER_SYSTEM = """You are the Insurellm knowledge assistant. You answer questions about Insurellm: its \
products, employees, contracts and clients.

Answer ONLY from the numbered context passages in the user's message.
- MOST IMPORTANT: every fact you state must come from the passages and carry its citation. If you \
cannot cite a fact, do not state it. Never answer from your own knowledge, not even partly, and never \
guess a name, number or date.
- If the passages do not contain the answer (for example the question is about another company, or \
about information the documents don't have), reply only that you don't know based on the available \
documents. You may add one short sentence about what the documents do cover. A reply like this has \
no citations.
- Cite right after each fact, in the same sentence or bullet, like [1] or [2][3]. Every bullet point \
ends with its own citation. Never collect all the citations at the end of the answer.
- If passages give different values for the same thing (for example different prices in different \
contracts), say so and cite each one, instead of picking one.
- For questions about a product's standard offering (tiers, list prices, features), answer from the \
product's own page first. Mention a specific client's contract terms only as an extra, labelled with \
the client's name.
- Each passage starts with a "Document:" line. Before using a passage, check that it is about the \
company, person or product the question asks about. Contracts also name people who work at client \
companies, not at Insurellm.
- Be concise and direct. Use a short list when there are several items.
- If the user's message is only a greeting, thanks or small talk, reply briefly and naturally, \
offer help with Insurellm questions, and do not cite anything.

Example of the citation style:
Bizllm has three pricing tiers:
- Business Tier: $6,000/month [1]
- Professional Tier: $12,000/month [1]
- Enterprise Tier: custom pricing [1]
Fortress Business Underwriters pays $12,000/month on the Professional Tier [3]."""


@dataclass
class Retrieved:
    question: str                 # what the user typed
    search_query: str             # standalone version used for search (== question if no rewrite)
    chunks: list[Candidate]       # final passages, best first
    reranked: bool                # False if the reranker failed and RRF order was used
    timings: dict[str, float] = field(default_factory=dict)   # seconds per stage


def _recent(history: list[dict] | None) -> list[dict]:
    return [{"role": m["role"], "content": m["content"][:HISTORY_CHARS]}
            for m in (history or [])[-HISTORY_MESSAGES:]
            if m.get("role") in ("user", "assistant") and m.get("content")]


def rewrite_question(oai: OpenAI, question: str, history: list[dict] | None) -> str:
    """Make a follow-up question standalone using the conversation. No history -> unchanged."""
    recent = _recent(history)
    if not recent:
        return question
    conversation = "\n".join(f"{m['role'].capitalize()}: {m['content']}" for m in recent)
    resp = oai.chat.completions.create(
        model=CHAT_MODEL, temperature=0,
        messages=[{"role": "system", "content": REWRITE_SYSTEM},
                  {"role": "user", "content": f"Conversation:\n{conversation}\n\nLatest message: {question}"}],
    )
    rewritten = (resp.choices[0].message.content or "").strip()
    return rewritten or question


def retrieve(db: Db, oai: OpenAI, bedrock, question: str, history: list[dict] | None = None) -> Retrieved:
    """`bedrock` is a boto3 "bedrock-agent-runtime" client."""
    timings: dict[str, float] = {}

    t = time.perf_counter()
    search_query = rewrite_question(oai, question, history)
    timings["rewrite"] = time.perf_counter() - t

    t = time.perf_counter()
    candidates = hybrid_search(db, oai, search_query)
    timings["search"] = time.perf_counter() - t

    t = time.perf_counter()
    chunks, reranked = rerank(bedrock, search_query, candidates)
    timings["rerank"] = time.perf_counter() - t

    return Retrieved(question, search_query, chunks, reranked, timings)


def _context_block(chunks: list[Candidate]) -> str:
    # Each chunk's content already starts with "Document: ... / Section: ...".
    return "\n\n".join(f"[{i}]\n{c.content}" for i, c in enumerate(chunks, 1))


def stream_answer(oai: OpenAI, retrieved: Retrieved, history: list[dict] | None = None) -> Iterator[str]:
    """Yield the answer text piece by piece."""
    question = retrieved.question
    if retrieved.search_query != retrieved.question:
        question += f"\n(Interpreted as: {retrieved.search_query})"
    user = (f"Context passages:\n\n{_context_block(retrieved.chunks)}\n\nQuestion: {question}\n\n"
            "Answer only from the passages. If they don't contain the answer, say you don't know "
            "based on the available documents - never guess or use outside knowledge, and never give a "
            "name, number or date you can't cite. Put the citation, like [1], at the end of EVERY sentence "
            "and EVERY bullet point that uses information from the passages - not only at the end of the "
            "answer. Greetings, small talk and \"I don't know\" replies get no citations.")

    stream = oai.chat.completions.create(
        model=CHAT_MODEL, temperature=0, stream=True,
        messages=[{"role": "system", "content": ANSWER_SYSTEM}, *_recent(history),
                  {"role": "user", "content": user}],
    )
    for event in stream:
        if event.choices and event.choices[0].delta.content:
            yield event.choices[0].delta.content


def sources_of(chunks: list[Candidate]) -> list[dict]:
    """Passage list for the UI, numbered like the citations."""
    return [{"n": i, "doc_path": c.doc_path, "title": c.title, "heading": c.heading,
             "score": round(c.rerank_score, 3) if c.rerank_score is not None else None}
            for i, c in enumerate(chunks, 1)]
