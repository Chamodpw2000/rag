"""Evaluate the pipeline against eval/cases.json, stage by stage (read-only; nothing is written to AWS).

    python evaluate.py --profile rag                  # all cases, with the LLM judge   (~$0.50)
    python evaluate.py --profile rag --no-judge       # retrieval metrics only           (~$0.10)
    python evaluate.py --profile rag --only list      # one category, or one case id

Retrieval (cases that list expected_docs):
    hit@25    an expected document is among the 25 RRF candidates
    hit@8     an expected document is among the 8 reranked passages given to the answer model
    recall@8  share of the expected documents found in those 8 (matters for "list" questions)
    MRR@8     1 / position of the first expected document after reranking (1.0 = always first)
Answer (LLM judge):
    correct   1 / 0.5 / 0 against the expected answer (unanswerable cases: did it decline?)
    faithful  every claim in the answer is supported by the passages it was given

Each run is saved to eval/results/<timestamp>.json so runs can be compared after changes.
"""
import argparse
import json
import re
import statistics
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import boto3

import _lambda_path  # noqa: F401  (puts ../backend_lambda on sys.path)
import retrieval
from ingest_core import Db, openai_client
from pipeline import CHAT_MODEL, Retrieved, _context_block, rewrite_question, stream_answer
from retrieval import hybrid_search, rerank

HERE = Path(__file__).parent
CASES = HERE / "eval" / "cases.json"
RESULTS = HERE / "eval" / "results"
JUDGE_MODEL = "gpt-4.1"

JUDGE_SYSTEM = """You grade answers from a retrieval-augmented assistant for Insurellm, an insurance \
technology company. You get the conversation so far (if any), the question, the expected answer \
(written by a human), the assistant's answer, and the context passages the assistant was given.

Return JSON: {"correct": 1 | 0.5 | 0, "unsupported_claims": ["<claim>", ...], "faithful": true | false, \
"reason": "<one short sentence>"}

correct:
- 1: contains the key facts of the expected answer and nothing that contradicts it. Extra correct detail is fine.
- 0.5: partly right - some key facts missing, or a minor error.
- 0: wrong, contradicts the expected answer, or misses the point.
- If the expected answer says the question is unanswerable or out of scope: 1 only if the assistant \
says it doesn't know / the documents don't cover it; 0 if it gives an answer.
- Follow any notes in parentheses in the expected answer.
- Judge against the question that was asked: details in the expected answer that go beyond what the \
question asks for are optional. If the answer fully answers the question, score 1 even if it leaves \
out those extra details.
unsupported_claims: every factual claim in the answer that NO passage supports. A claim is supported \
if ANY single passage states it - even if other passages give a different value (e.g. one client \
contract has a different price than the product page). Check each claim against all passages before \
listing it. Leave the list empty if all claims are supported; declining to answer has no claims.
faithful: true if unsupported_claims is empty, otherwise false."""


BULLET_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+\S")
CITE_RE = re.compile(r"\[\d+\]")


def bullet_citations(answer: str) -> tuple[int, int]:
    """(bullet lines, bullet lines that carry their own [n] citation)."""
    bullets = [line for line in answer.splitlines() if BULLET_RE.match(line)]
    return len(bullets), sum(bool(CITE_RE.search(line)) for line in bullets)


def judge(oai, case: dict, answer: str, passages: str) -> dict:
    history = "\n".join(f"{m['role']}: {m['content']}" for m in case.get("history", [])) or "(none)"
    user = (f"Conversation so far:\n{history}\n\nQuestion: {case['question']}\n\n"
            f"Expected answer: {case['expected_answer']}\n\nAssistant's answer:\n{answer}\n\n"
            f"Context passages given to the assistant:\n{passages}")
    resp = oai.chat.completions.create(
        model=JUDGE_MODEL, temperature=0, response_format={"type": "json_object"},
        messages=[{"role": "system", "content": JUDGE_SYSTEM}, {"role": "user", "content": user}],
    )
    data = json.loads(resp.choices[0].message.content)
    unsupported = [str(c) for c in data.get("unsupported_claims") or []]
    reason = data.get("reason", "")
    if unsupported:
        reason += "  Unsupported: " + "; ".join(unsupported)
    return {"correct": float(data.get("correct", 0)), "faithful": not unsupported,
            "unsupported_claims": unsupported, "reason": reason}


def run_case(case: dict, db, oai, bedrock, use_judge: bool) -> dict:
    history = case.get("history", [])
    start = time.perf_counter()
    search_query = rewrite_question(oai, case["question"], history)
    candidates = hybrid_search(db, oai, search_query)
    chunks, reranked = rerank(bedrock, search_query, candidates)
    retrieved = Retrieved(case["question"], search_query, chunks, reranked)
    answer = "".join(stream_answer(oai, retrieved, history))
    latency = time.perf_counter() - start

    cand_docs = [c.doc_path for c in candidates]
    top_docs = [c.doc_path for c in chunks]
    bullets, bullets_cited = bullet_citations(answer)
    result = {"id": case["id"], "category": case["category"], "question": case["question"],
              "search_query": search_query, "reranked": reranked, "answer": answer,
              "latency_s": round(latency, 2), "top_docs": top_docs,
              "bullets": bullets, "bullets_cited": bullets_cited}

    expected = set(case.get("expected_docs", []))
    if expected:
        rank = next((i for i, d in enumerate(top_docs, 1) if d in expected), None)
        result.update({"hit25": any(d in expected for d in cand_docs),
                       "hit8": rank is not None,
                       "recall8": round(len(expected & set(top_docs)) / len(expected), 3),
                       "rank": rank})
    if use_judge:
        result.update(judge(oai, case, answer, _context_block(chunks)))
    return result


def pct(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else "-"


def summarize(results: list[dict], use_judge: bool) -> None:
    ret = [r for r in results if "hit8" in r]
    print("\n" + "=" * 90)
    print(f"RETRIEVAL  ({len(ret)} cases with expected documents)")
    if ret:
        print(f"  hit@25    {pct(sum(r['hit25'] for r in ret), len(ret))}")
        print(f"  hit@8     {pct(sum(r['hit8'] for r in ret), len(ret))}")
        print(f"  recall@8  {statistics.mean(r['recall8'] for r in ret):.2f}")
        print(f"  MRR@8     {statistics.mean(1 / r['rank'] if r['rank'] else 0 for r in ret):.2f}")
    if use_judge:
        judged = [r for r in results if "correct" in r]
        scores = [r["correct"] for r in judged]
        print(f"\nANSWERS  ({len(judged)} judged by {JUDGE_MODEL})")
        print(f"  correct   avg {statistics.mean(scores):.2f}   "
              f"(1: {scores.count(1.0)}, 0.5: {scores.count(0.5)}, 0: {scores.count(0.0)})")
        print(f"  faithful  {pct(sum(r['faithful'] for r in judged), len(judged))}")

    total_b = sum(r["bullets"] for r in results)
    cited_b = sum(r["bullets_cited"] for r in results)
    print(f"\nCITATIONS\n  bullet points with their own [n]: {pct(cited_b, total_b)}"
          f"  across {sum(1 for r in results if r['bullets'])} answers that use bullets")

    print(f"\nBY CATEGORY\n  {'category':<13} {'n':>3}  {'hit@8':>6}  {'recall@8':>8}  {'correct':>7}")
    for cat in sorted({r["category"] for r in results}):
        rs = [r for r in results if r["category"] == cat]
        rr = [r for r in rs if "hit8" in r]
        hit = f"{sum(r['hit8'] for r in rr)}/{len(rr)}" if rr else "-"
        rec = f"{statistics.mean(r['recall8'] for r in rr):.2f}" if rr else "-"
        cor = f"{statistics.mean(r['correct'] for r in rs):.2f}" if use_judge else "-"
        print(f"  {cat:<13} {len(rs):>3}  {hit:>6}  {rec:>8}  {cor:>7}")

    lat = sorted(r["latency_s"] for r in results)
    print(f"\nLATENCY (whole pipeline incl. full answer)  median {statistics.median(lat):.1f}s, "
          f"max {lat[-1]:.1f}s")

    failures = [r for r in results
                if ("hit8" in r and not r["hit8"]) or r.get("correct", 1) < 1 or r.get("faithful") is False
                or r["bullets_cited"] < r["bullets"]]
    print(f"\nTO LOOK AT  ({len(failures)})")
    for r in failures:
        flags = []
        if "hit8" in r and not r["hit8"]:
            flags.append("not in top 8" + ("" if r["hit25"] else ", not even in top 25"))
        if "correct" in r and r["correct"] < 1:
            flags.append(f"correct={r['correct']:g}")
        if r.get("faithful") is False:
            flags.append("UNFAITHFUL")
        if r["bullets_cited"] < r["bullets"]:
            flags.append(f"{r['bullets'] - r['bullets_cited']} of {r['bullets']} bullets uncited")
        print(f"  - {r['id']}  [{', '.join(flags)}]")
        if r.get("reason"):
            print(f"      judge: {r['reason']}")
        if r["search_query"] != r["question"]:
            print(f"      search query: {r['search_query']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate retrieval and answers against eval/cases.json.")
    parser.add_argument("--profile", help="AWS CLI profile, e.g. rag")
    parser.add_argument("--only", help="run only this category or case id")
    parser.add_argument("--no-judge", action="store_true", help="skip the LLM judge (retrieval metrics only)")
    parser.add_argument("--workers", type=int, default=4, help="cases run in parallel (default 4)")
    args = parser.parse_args()

    cases = json.loads(CASES.read_text(encoding="utf-8"))
    if args.only:
        cases = [c for c in cases if args.only in (c["category"], c["id"])]
        if not cases:
            raise SystemExit(f"No case or category named {args.only!r}")

    session = boto3.Session(profile_name=args.profile)
    db = Db.from_session(session)
    oai = openai_client(session)
    bedrock = session.client("bedrock-agent-runtime")
    use_judge = not args.no_judge

    db.execute("SELECT 1")   # wake the database before running cases in parallel
    print(f"Running {len(cases)} cases ({'with' if use_judge else 'without'} judge, {args.workers} in parallel)\n")

    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(run_case, c, db, oai, bedrock, use_judge): c for c in cases}
        for i, fut in enumerate(as_completed(futures), 1):
            case = futures[fut]
            try:
                r = fut.result()
            except Exception as e:  # noqa: BLE001 - record and continue
                r = {"id": case["id"], "category": case["category"], "question": case["question"],
                     "search_query": case["question"], "answer": "", "latency_s": 0.0,
                     "error": f"{type(e).__name__}: {e}"}
            results.append(r)
            bits = [f"rank {r['rank']}" if r.get("rank") else ("MISS" if "hit8" in r else "")]
            if "correct" in r:
                bits.append(f"correct {r['correct']:g}" + ("" if r["faithful"] else " UNFAITHFUL"))
            if "error" in r:
                bits.append(f"ERROR {r['error']}")
            print(f"[{i:>2}/{len(cases)}] {r['id']:<28} {'  '.join(b for b in bits if b)}")

    order = {c["id"]: i for i, c in enumerate(cases)}
    results.sort(key=lambda r: order[r["id"]])
    ok = [r for r in results if "error" not in r]
    summarize(ok, use_judge)

    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps({
        "settings": {"vec_k": retrieval.VEC_K, "kw_k": retrieval.KW_K, "rrf_k": retrieval.RRF_K,
                     "top_n": retrieval.TOP_N, "rerank_top": retrieval.RERANK_TOP,
                     "chat_model": CHAT_MODEL, "judge_model": JUDGE_MODEL if use_judge else None},
        "results": results}, indent=2), encoding="utf-8")
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()
