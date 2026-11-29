"""Hybrid retrieval: vector search + keyword search, merged with Reciprocal Rank Fusion (RRF).

One SQL statement does all of it:
  semantic : top VEC_K chunks by cosine distance to the question's embedding   (meaning)
  keyword  : top KW_K chunks by full-text match on the question's words         (exact terms)
  merge    : score = 1/(RRF_K + vector rank) + 1/(RRF_K + keyword rank); keep the best TOP_N

Keyword ordering, in two groups:
  1. chunks that contain ALL of the question's words   ('ceo' & 'insurellm')
  2. chunks that contain SOME of them                   ('ceo' | 'insurellm')
  each group ordered by ts_rank_cd.
PostgreSQL's ranking doesn't know how rare a word is, so with OR alone a word that appears
everywhere ('insurellm', 'contract') drowns out the rare word that matters ('ceo', a contract
number). Putting full matches first fixes that, and the OR group still finds chunks when no
chunk has every word ("How much does Bizllm cost?" - no chunk contains 'cost').
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, replace

from openai import OpenAI

from ingest_core import Db, _vector_literal, embed_texts

log = logging.getLogger(__name__)

VEC_K = 20     # candidates from vector search
KW_K = 20      # candidates from keyword search
RRF_K = 60     # RRF damping constant (standard value)
TOP_N = 25     # candidates passed on to the reranker
RERANK_TOP = 8  # chunks kept after reranking (given to the answer model)
MAX_PER_DOC = 2  # at most this many of those chunks from the same document (room for list answers)
RERANK_MODEL_ARN = os.environ.get(
    "RERANK_MODEL_ARN", "arn:aws:bedrock:us-east-1::foundation-model/cohere.rerank-v3-5:0")

_ALL_TERMS = "websearch_to_tsquery('english', :qtext)"
_ANY_TERM = f"replace({_ALL_TERMS}::text, ' & ', ' | ')::tsquery"

HYBRID_SQL = f"""
WITH semantic AS (
    SELECT id, row_number() OVER (ORDER BY embedding <=> CAST(:qvec AS vector)) AS r
    FROM chunks
    ORDER BY embedding <=> CAST(:qvec AS vector)
    LIMIT :vec_k
), keyword AS (
    SELECT c.id,
           (c.tsv @@ q.all_terms) AS all_match,
           row_number() OVER (ORDER BY (c.tsv @@ q.all_terms) DESC, ts_rank_cd(c.tsv, q.any_term) DESC) AS r
    FROM chunks c, (SELECT {_ALL_TERMS} AS all_terms, {_ANY_TERM} AS any_term) q
    WHERE c.tsv @@ q.any_term
    ORDER BY (c.tsv @@ q.all_terms) DESC, ts_rank_cd(c.tsv, q.any_term) DESC
    LIMIT :kw_k
)
SELECT c.id, c.doc_path, c.chunk_index, c.doc_type, c.title, c.heading, c.content,
       s.r AS vec_rank, k.r AS kw_rank, k.all_match,
       (coalesce(1.0 / (:rrf_k + s.r), 0) + coalesce(1.0 / (:rrf_k + k.r), 0))::float8 AS rrf_score
FROM semantic s
FULL OUTER JOIN keyword k ON s.id = k.id
JOIN chunks c ON c.id = coalesce(s.id, k.id)
ORDER BY rrf_score DESC, c.id
LIMIT :top_n
"""


@dataclass
class Candidate:
    id: int
    doc_path: str
    chunk_index: int
    doc_type: str
    title: str
    heading: str
    content: str
    vec_rank: int | None      # position in the vector list (1 = closest), None if not in it
    kw_rank: int | None       # position in the keyword list, None if not in it
    kw_all: bool | None       # True if the chunk contains all of the question's words
    rrf_score: float
    rrf_pos: int = 0                    # 1-based position after RRF
    rerank_score: float | None = None   # 0..1 relevance from the reranker (None if not reranked)


def keyword_query(db: Db, question: str) -> str:
    """The OR query the keyword side searches with (for display/debugging)."""
    return db.execute(f"SELECT {_ANY_TERM}::text", {"qtext": question})[0][0] or ""


def hybrid_search(db: Db, oai: OpenAI, question: str, top_n: int = TOP_N) -> list[Candidate]:
    qvec = embed_texts(oai, [question])[0]
    rows = db.execute(HYBRID_SQL, {
        "qvec": _vector_literal(qvec), "qtext": question,
        "vec_k": VEC_K, "kw_k": KW_K, "rrf_k": RRF_K, "top_n": top_n,
    })
    return [Candidate(*row[:10], rrf_score=float(row[10]), rrf_pos=i) for i, row in enumerate(rows, 1)]


def _limit_per_doc(ranked: list[Candidate], top_n: int, max_per_doc: int) -> list[Candidate]:
    """Best-first, but skip a chunk once its document already has max_per_doc chunks."""
    kept: list[Candidate] = []
    per_doc: dict[str, int] = {}
    for c in ranked:
        if per_doc.get(c.doc_path, 0) >= max_per_doc:
            continue
        kept.append(c)
        per_doc[c.doc_path] = per_doc.get(c.doc_path, 0) + 1
        if len(kept) == top_n:
            break
    return kept


def rerank(client, question: str, candidates: list[Candidate], top_n: int = RERANK_TOP,
           max_per_doc: int = MAX_PER_DOC) -> tuple[list[Candidate], bool]:
    """Re-order candidates with Cohere Rerank 3.5 on Bedrock and keep the best top_n.

    `client` is a boto3 "bedrock-agent-runtime" client. The model reads the question together
    with each chunk and scores how well the chunk answers it (rerank_score, 0..1).
    All candidates are scored (same price: billing is per query, up to 100 documents), then at
    most max_per_doc chunks per document are kept, so one long document can't fill every slot.
    If Bedrock fails for any reason, the RRF order is used instead, so search keeps working.
    Returns (chunks, reranked) where reranked=False means the fallback was used.
    """
    if not candidates:
        return [], True
    try:
        resp = client.rerank(
            queries=[{"type": "TEXT", "textQuery": {"text": question}}],
            sources=[{"type": "INLINE",
                      "inlineDocumentSource": {"type": "TEXT", "textDocument": {"text": c.content}}}
                     for c in candidates],
            rerankingConfiguration={
                "type": "BEDROCK_RERANKING_MODEL",
                "bedrockRerankingConfiguration": {
                    "numberOfResults": len(candidates),
                    "modelConfiguration": {"modelArn": RERANK_MODEL_ARN},
                },
            },
        )
        ranked = [replace(candidates[r["index"]], rerank_score=r["relevanceScore"]) for r in resp["results"]]
        return _limit_per_doc(ranked, top_n, max_per_doc), True
    except Exception as e:  # noqa: BLE001 - any failure falls back to RRF order
        log.warning("rerank failed, using RRF order: %s", e)
        return _limit_per_doc(candidates, top_n, max_per_doc), False
