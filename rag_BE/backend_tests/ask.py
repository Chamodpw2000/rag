"""Ask questions from the command line with the full pipeline (read-only; nothing is written).

    python ask.py "How much does Bizllm cost?" --profile rag
    python ask.py --chat --profile rag          # conversation with follow-up questions; type 'exit' to quit

Shows the search query (rewritten when there is history), the timing of each stage, the streamed
answer with [n] citations, and the numbered sources.
"""
import argparse
import time

import boto3

import _lambda_path  # noqa: F401  (puts ../backend_lambda on sys.path)
from ingest_core import Db, openai_client
from pipeline import retrieve, sources_of, stream_answer


def ask(db, oai, bedrock, question: str, history: list[dict]) -> str:
    r = retrieve(db, oai, bedrock, question, history)
    if r.search_query != question:
        print(f"Search query : {r.search_query}   (rewritten)")
    t = r.timings
    print(f"Retrieved    : {len(r.chunks)} passages ({'reranked' if r.reranked else 'RRF order - reranker failed'})"
          f"   [rewrite {t['rewrite']:.1f}s, search {t['search']:.1f}s, rerank {t['rerank']:.1f}s]\n")

    start = time.perf_counter()
    parts = []
    for piece in stream_answer(oai, r, history):
        print(piece, end="", flush=True)
        parts.append(piece)
    print(f"\n\nSources:   [answer {time.perf_counter() - start:.1f}s]")
    for s in sources_of(r.chunks):
        score = f"{s['score']:.2f}" if s["score"] is not None else " -  "
        print(f"  [{s['n']}] {score}  {s['doc_path']}  ›  {s['heading']}")
    return "".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask the Insurellm knowledge base.")
    parser.add_argument("question", nargs="?", help="a single question (omit with --chat)")
    parser.add_argument("--chat", action="store_true", help="interactive conversation with history")
    parser.add_argument("--profile", help="AWS CLI profile, e.g. rag")
    args = parser.parse_args()
    if not args.chat and not args.question:
        parser.error("give a question, or use --chat")

    session = boto3.Session(profile_name=args.profile)
    db = Db.from_session(session)
    oai = openai_client(session)
    bedrock = session.client("bedrock-agent-runtime")

    if not args.chat:
        ask(db, oai, bedrock, args.question, [])
        return

    history: list[dict] = []
    print("Chat mode - type 'exit' to quit.\n")
    while True:
        try:
            question = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if question.lower() in ("exit", "quit"):
            break
        if not question:
            continue
        print()
        answer = ask(db, oai, bedrock, question, history)
        history += [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]
        print("\n" + "-" * 80 + "\n")


if __name__ == "__main__":
    main()
