"""Try retrieval from the command line (read-only; nothing is written).

    python search.py "Who is the CEO of Insurellm?" --profile rag
    python search.py "Who is the CEO of Insurellm?" --profile rag --rerank

Without --rerank: the hybrid (RRF) candidates. For each one: its rank in the vector list, its
rank in the keyword list ('-' = not in that list; '*' = the chunk contains ALL the question's
words), and the merged RRF score.

With --rerank: all 25 RRF candidates are re-scored by Cohere Rerank 3.5 on Bedrock and the best
8 are shown with their relevance score and the position they had after RRF.
"""
import argparse

import boto3

import _lambda_path  # noqa: F401  (puts ../backend_lambda on sys.path)
from ingest_core import Db, openai_client
from retrieval import (KW_K, RERANK_TOP, RRF_K, TOP_N, VEC_K, Candidate, hybrid_search,
                       keyword_query, rerank)


def _ranks(r: Candidate) -> tuple[str, str]:
    vec = str(r.vec_rank) if r.vec_rank is not None else "-"
    kw = "-" if r.kw_rank is None else f"{r.kw_rank}{'*' if r.kw_all else ''}"
    return vec, kw


def main() -> None:
    parser = argparse.ArgumentParser(description="Hybrid search (and optional rerank) over the chunks table.")
    parser.add_argument("question")
    parser.add_argument("--top", type=int, default=TOP_N, help=f"RRF rows to show (default {TOP_N})")
    parser.add_argument("--rerank", action="store_true", help=f"rerank all {TOP_N} candidates, show the best {RERANK_TOP}")
    parser.add_argument("--profile", help="AWS CLI profile, e.g. rag")
    args = parser.parse_args()

    session = boto3.Session(profile_name=args.profile)
    db = Db.from_session(session)
    oai = openai_client(session)

    candidates = hybrid_search(db, oai, args.question, top_n=TOP_N)
    in_vec = sum(r.vec_rank is not None for r in candidates)
    in_kw = sum(r.kw_rank is not None for r in candidates)
    in_both = sum(r.vec_rank is not None and r.kw_rank is not None for r in candidates)

    print(f"Question : {args.question}")
    print(f"Keyword  : {keyword_query(db, args.question) or '(no searchable words)'}")
    print(f"Settings : vector top {VEC_K}, keyword top {KW_K}, RRF k={RRF_K}")
    print(f"RRF      : {len(candidates)} candidates ({in_vec} from vector, {in_kw} from keyword, {in_both} in both)\n")

    if not args.rerank:
        print(f"{'#':>2}  {'RRF':>6}  {'vec':>3}  {'kw':>4}  document  [section]      (* = has all keywords)")
        for r in candidates[:args.top]:
            vec, kw = _ranks(r)
            print(f"{r.rrf_pos:>2}  {r.rrf_score:.4f}  {vec:>3}  {kw:>4}  {r.doc_path} #{r.chunk_index}  [{r.heading}]")
        return

    ranked, ok = rerank(session.client("bedrock-agent-runtime"), args.question, candidates)
    print("Reranker : Cohere Rerank 3.5" if ok else "Reranker : FAILED - showing RRF order instead (see warning above)")
    print(f"\n{'#':>2}  {'score':>5}  {'was':>3}  {'vec':>3}  {'kw':>4}  document  [section]")
    for i, r in enumerate(ranked, 1):
        vec, kw = _ranks(r)
        score = f"{r.rerank_score:.3f}" if r.rerank_score is not None else "  -  "
        print(f"{i:>2}  {score:>5}  {r.rrf_pos:>3}  {vec:>3}  {kw:>4}  {r.doc_path} #{r.chunk_index}  [{r.heading}]")


if __name__ == "__main__":
    main()
