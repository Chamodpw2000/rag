"""Try hybrid retrieval from the command line (read-only; nothing is written).

    python search.py "Who is the CEO of Insurellm?" --profile rag
    python search.py "How much does Bizllm cost?" --profile rag --top 10

For each candidate it shows where it came from: its rank in the vector list, its rank in the
keyword list ('-' = not in that list), and the merged RRF score.
"""
import argparse

import boto3

from ingest_core import Db, openai_client
from retrieval import KW_K, RRF_K, TOP_N, VEC_K, hybrid_search, keyword_query


def main() -> None:
    parser = argparse.ArgumentParser(description="Hybrid search over the chunks table.")
    parser.add_argument("question")
    parser.add_argument("--top", type=int, default=TOP_N, help=f"rows to show (default {TOP_N})")
    parser.add_argument("--profile", help="AWS CLI profile, e.g. rag")
    args = parser.parse_args()

    session = boto3.Session(profile_name=args.profile)
    db = Db.from_session(session)
    oai = openai_client(session)

    results = hybrid_search(db, oai, args.question, top_n=args.top)
    in_vec = sum(r.vec_rank is not None for r in results)
    in_kw = sum(r.kw_rank is not None for r in results)
    in_both = sum(r.vec_rank is not None and r.kw_rank is not None for r in results)

    print(f"Question : {args.question}")
    print(f"Keyword  : {keyword_query(db, args.question) or '(no searchable words)'}")
    print(f"Settings : vector top {VEC_K}, keyword top {KW_K}, RRF k={RRF_K}")
    print(f"Shown    : {len(results)} candidates ({in_vec} from vector, {in_kw} from keyword, {in_both} in both)\n")
    print(f"{'#':>2}  {'RRF':>6}  {'vec':>3}  {'kw':>3}  document  [section]")
    for i, r in enumerate(results, 1):
        vec = r.vec_rank if r.vec_rank is not None else "-"
        kw = r.kw_rank if r.kw_rank is not None else "-"
        print(f"{i:>2}  {r.rrf_score:.4f}  {vec:>3}  {kw:>3}  {r.doc_path} #{r.chunk_index}  [{r.heading}]")


if __name__ == "__main__":
    main()
