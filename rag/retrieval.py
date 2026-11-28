"""Hybrid retrieval: vector search + keyword search, merged with Reciprocal Rank Fusion (RRF).

One SQL statement does all of it:
  semantic : top VEC_K chunks by cosine distance to the question's embedding   (meaning)
  keyword  : top KW_K chunks by full-text rank for the question's words         (exact terms)
  merge    : score = 1/(RRF_K + vector rank) + 1/(RRF_K + keyword rank); keep the best TOP_N

The keyword side ORs the question's words ('bizllm' | 'cost') instead of the default AND, so a
chunk doesn't need every word to be found; chunks with more (and rarer) matches still rank higher.
Precision comes later from RRF and the reranker.
"""
from __future__ import annotations

from dataclasses import dataclass

from openai import OpenAI

from ingest_core import Db, _vector_literal, embed_texts

VEC_K = 20     # candidates from vector search
KW_K = 20      # candidates from keyword search
RRF_K = 60     # RRF damping constant (standard value)
TOP_N = 25     # candidates passed on to the reranker

_TSQUERY = "replace(websearch_to_tsquery('english', :qtext)::text, ' & ', ' | ')::tsquery"

HYBRID_SQL = f"""
WITH semantic AS (
    SELECT id, row_number() OVER (ORDER BY embedding <=> CAST(:qvec AS vector)) AS r
    FROM chunks
    ORDER BY embedding <=> CAST(:qvec AS vector)
    LIMIT :vec_k
), keyword AS (
    SELECT c.id, row_number() OVER (ORDER BY ts_rank_cd(c.tsv, q.tsq) DESC) AS r
    FROM chunks c, (SELECT {_TSQUERY} AS tsq) q
    WHERE c.tsv @@ q.tsq
    ORDER BY ts_rank_cd(c.tsv, q.tsq) DESC
    LIMIT :kw_k
)
SELECT c.id, c.doc_path, c.chunk_index, c.doc_type, c.title, c.heading, c.content,
       s.r AS vec_rank, k.r AS kw_rank,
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
    vec_rank: int | None    # position in the vector list (1 = closest), None if not in it
    kw_rank: int | None     # position in the keyword list, None if not in it
    rrf_score: float


def keyword_query(db: Db, question: str) -> str:
    """The tsquery the keyword side actually searches for (for display/debugging)."""
    return db.execute(f"SELECT {_TSQUERY}::text", {"qtext": question})[0][0] or ""


def hybrid_search(db: Db, oai: OpenAI, question: str, top_n: int = TOP_N) -> list[Candidate]:
    qvec = embed_texts(oai, [question])[0]
    rows = db.execute(HYBRID_SQL, {
        "qvec": _vector_literal(qvec), "qtext": question,
        "vec_k": VEC_K, "kw_k": KW_K, "rrf_k": RRF_K, "top_n": top_n,
    })
    return [Candidate(*row[:9], rrf_score=float(row[9])) for row in rows]
