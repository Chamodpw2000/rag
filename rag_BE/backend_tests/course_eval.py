"""Retrieval evaluation with the course's 150 questions and the course's own metrics (no LLM judge).

    python course_eval.py --profile rag
    python course_eval.py --profile rag --show 5      # also print the 5 worst questions in detail
    python course_eval.py --profile rag --answers     # also answer each question and judge it like the course

Questions: eval/course_tests.jsonl, copied from the course (week5/evaluation/tests.jsonl). Nine of them
were adapted to this knowledge base: each has a "changed" note and its "course_original" values.

Metrics, copied from the course's evaluation/eval.py: for each keyword, a passage is relevant if it
contains the keyword (case-insensitive).
- MRR: 1 / rank of the first passage with the keyword, averaged over the question's keywords
- nDCG@10: binary relevance, averaged over the keywords
- keyword coverage: % of keywords found in any retrieved passage

Two lists are scored per question:
- final: the 8 passages the answer model receives (hybrid search -> Cohere rerank). The headline score.
- hybrid@10: the top 10 of hybrid search before reranking, the same k as the course's retriever.

Without --answers no generative LLM is used: there is no chat history, so the question is not rewritten.
Searching does use the OpenAI embedding model and the Cohere reranker on Bedrock.

--answers: each question is answered by the production pipeline (gpt-4.1-mini, the app's answer prompt,
the final 8 passages), then judged like the course: the course's judge prompt
and AnswerEval schema (accuracy, completeness, relevance, 1-5), copied from week5/evaluation/eval.py. The
course's judge model, gpt-4.1-nano, has been retired, so JUDGE_MODEL uses its successor gpt-5.4-nano.

Results go to eval/results/.
"""
import argparse
import json
import math
import statistics
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from concurrent.futures import ThreadPoolExecutor

import boto3
from pydantic import BaseModel, Field

import _lambda_path  # noqa: F401  (puts ../backend_lambda on sys.path)
from ingest_core import Db, openai_client
from pipeline import Retrieved, stream_answer
from retrieval import hybrid_search, rerank

HERE = Path(__file__).parent
TESTS = HERE / "eval" / "course_tests.jsonl"
RESULTS = HERE / "eval" / "results"
K = 10

JUDGE_MODEL = "gpt-5.4-nano"   # the course used gpt-4.1-nano, which OpenAI has retired (404); this is its successor
WORKERS = 4

# The course's colour thresholds (week5/evaluator.py).
GREEN = {"mrr": 0.9, "ndcg": 0.9, "coverage": 90.0, "answer": 4.5}
AMBER = {"mrr": 0.75, "ndcg": 0.75, "coverage": 75.0, "answer": 4.0}


# ---- the course's LLM judge, copied from week5/evaluation/eval.py ----------------------------------
class AnswerEval(BaseModel):
    """LLM-as-a-judge evaluation of answer quality."""

    feedback: str = Field(
        description="Concise feedback on the answer quality, comparing it to the reference answer and evaluating based on the retrieved context"
    )
    accuracy: float = Field(
        description="How factually correct is the answer compared to the reference answer? 1 (wrong. any wrong answer must score 1) to 5 (ideal - perfectly accurate). An acceptable answer would score 3."
    )
    completeness: float = Field(
        description="How complete is the answer in addressing all aspects of the question? 1 (very poor - missing key information) to 5 (ideal - all the information from the reference answer is provided completely). Only answer 5 if ALL information from the reference answer is included."
    )
    relevance: float = Field(
        description="How relevant is the answer to the specific question asked? 1 (very poor - off-topic) to 5 (ideal - directly addresses question and gives no additional information). Only answer 5 if the answer is completely relevant to the question and gives no additional information."
    )


def judge(oai, question: str, generated_answer: str, reference_answer: str) -> AnswerEval:
    judge_messages = [
        {
            "role": "system",
            "content": "You are an expert evaluator assessing the quality of answers. Evaluate the generated answer by comparing it to the reference answer. Only give 5/5 scores for perfect answers.",
        },
        {
            "role": "user",
            "content": f"""Question:
{question}

Generated Answer:
{generated_answer}

Reference Answer:
{reference_answer}

Please evaluate the generated answer on three dimensions:
1. Accuracy: How factually correct is it compared to the reference answer? Only give 5/5 scores for perfect answers.
2. Completeness: How thoroughly does it address all aspects of the question, covering all the information from the reference answer?
3. Relevance: How well does it directly answer the specific question asked, giving no additional information?

Provide detailed feedback and scores from 1 (very poor) to 5 (ideal) for each dimension. If the answer is wrong, then the accuracy score must be 1.""",
        },
    ]
    resp = oai.chat.completions.parse(model=JUDGE_MODEL, messages=judge_messages, response_format=AnswerEval)
    return resp.choices[0].message.parsed
# -----------------------------------------------------------------------------------------------------


# ---- the course's metrics, unchanged apart from taking plain strings -------------------------------
def calculate_mrr(keyword: str, docs: list[str]) -> float:
    k = keyword.lower()
    for rank, doc in enumerate(docs, start=1):
        if k in doc.lower():
            return 1.0 / rank
    return 0.0


def calculate_dcg(relevances: list[int], k: int) -> float:
    return sum(relevances[i] / math.log2(i + 2) for i in range(min(k, len(relevances))))


def calculate_ndcg(keyword: str, docs: list[str], k: int = K) -> float:
    kw = keyword.lower()
    relevances = [1 if kw in d.lower() else 0 for d in docs[:k]]
    idcg = calculate_dcg(sorted(relevances, reverse=True), k)
    return calculate_dcg(relevances, k) / idcg if idcg > 0 else 0.0


def score(keywords: list[str], docs: list[str]) -> dict:
    mrrs = [calculate_mrr(k, docs) for k in keywords]
    ndcgs = [calculate_ndcg(k, docs) for k in keywords]
    found = sum(1 for m in mrrs if m > 0)
    return {"mrr": sum(mrrs) / len(mrrs), "ndcg": sum(ndcgs) / len(ndcgs),
            "found": found, "total": len(keywords), "coverage": 100.0 * found / len(keywords),
            "missing": [k for k, m in zip(keywords, mrrs) if m == 0]}
# -----------------------------------------------------------------------------------------------------


def run_one(i: int, t: dict, db, oai, bedrock, answers: bool) -> dict:
    start = time.perf_counter()
    candidates = hybrid_search(db, oai, t["question"])
    final, reranked = rerank(bedrock, t["question"], candidates)
    row = {
        "n": i, "question": t["question"], "category": t["category"], "keywords": t["keywords"],
        "changed": t.get("changed"), "reranked": reranked,
        "final": score(t["keywords"], [c.content for c in final]),
        "hybrid": score(t["keywords"], [c.content for c in candidates[:K]]),
        "docs": [c.doc_path for c in final],
    }
    if answers:
        answer = "".join(stream_answer(oai, Retrieved(t["question"], t["question"], final, reranked)))
        row["seconds"] = time.perf_counter() - start
        row["answer"] = answer
        row["reference_answer"] = t["reference_answer"]
        row["judge"] = judge(oai, t["question"], answer, t["reference_answer"]).model_dump()
    else:
        row["seconds"] = time.perf_counter() - start
    return row


def colour(metric: str, value: float) -> str:
    return "green" if value >= GREEN[metric] else "amber" if value >= AMBER[metric] else "red"


def summary(rows: list[dict], key: str) -> dict:
    return {"mrr": statistics.mean(r[key]["mrr"] for r in rows),
            "ndcg": statistics.mean(r[key]["ndcg"] for r in rows),
            "coverage": 100.0 * sum(r[key]["found"] for r in rows) / sum(r[key]["total"] for r in rows)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--profile", help="AWS CLI profile, e.g. rag")
    ap.add_argument("--show", type=int, default=0, help="print the N worst questions in detail")
    ap.add_argument("--answers", action="store_true", help="also answer and judge each question (course's LLM judge)")
    args = ap.parse_args()

    session = boto3.Session(profile_name=args.profile)
    db, oai, bedrock = Db.from_session(session), openai_client(session), session.client("bedrock-agent-runtime")
    tests = [json.loads(line) for line in TESTS.open(encoding="utf-8") if line.strip()]

    done = 0

    def task(it):
        nonlocal done
        row = run_one(*it, db, oai, bedrock, args.answers)
        done += 1
        print(f"\r{done}/{len(tests)}", end="", flush=True)
        return row

    db.execute("SELECT 1", {})  # wake the database once before the parallel run
    with ThreadPoolExecutor(WORKERS) as pool:
        rows = sorted(pool.map(task, enumerate(tests)), key=lambda r: r["n"])
    print()

    print(f"\n{len(rows)} questions ({sum(1 for r in rows if r['changed'])} adapted), "
          f"reranker failed on {sum(1 for r in rows if not r['reranked'])}\n")
    print(f"{'':22}{'MRR':>8}{'nDCG':>8}{'coverage':>10}")
    for key, label in (("final", "final 8 (reranked)"), ("hybrid", "hybrid@10 (no rerank)")):
        s = summary(rows, key)
        print(f"{label:22}{s['mrr']:8.3f}{s['ndcg']:8.3f}{s['coverage']:9.1f}%   "
              f"[{colour('mrr', s['mrr'])} / {colour('ndcg', s['ndcg'])} / {colour('coverage', s['coverage'])}]")

    print(f"\nBy category (final 8):\n{'category':14}{'n':>4}{'MRR':>8}{'nDCG':>8}{'coverage':>10}")
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r)
    for cat, rs in sorted(by_cat.items(), key=lambda kv: -len(kv[1])):
        s = summary(rs, "final")
        print(f"{cat:14}{len(rs):4}{s['mrr']:8.3f}{s['ndcg']:8.3f}{s['coverage']:9.1f}%")

    if args.answers:
        print(f"\nAnswer evaluation (judge {JUDGE_MODEL}, the course's prompt):")
        for m in ("accuracy", "completeness", "relevance"):
            v = statistics.mean(r["judge"][m] for r in rows)
            print(f"  {m:13}{v:5.2f}/5   [{colour('answer', v)}]")
        print(f"\nBy category:\n{'category':14}{'n':>4}{'accuracy':>10}{'complete':>10}{'relevance':>10}")
        for cat, rs in sorted(by_cat.items(), key=lambda kv: -len(kv[1])):
            print(f"{cat:14}{len(rs):4}" + "".join(f"{statistics.mean(r['judge'][m] for r in rs):10.2f}"
                                                   for m in ("accuracy", "completeness", "relevance")))
        low = sorted((r for r in rows if r["judge"]["accuracy"] < 4), key=lambda r: r["judge"]["accuracy"])
        print(f"\nAccuracy below 4: {len(low)} question(s)")
        for r in low:
            j = r["judge"]
            print(f"  #{r['n']:<3} acc {j['accuracy']:.0f} comp {j['completeness']:.0f} rel {j['relevance']:.0f}  {r['question']}"
                  f"\n        judge: {j['feedback'][:300]}")

    missed = [r for r in rows if r["final"]["missing"]]
    print(f"\nQuestions with a keyword not found in the final 8: {len(missed)}")
    for r in missed:
        print(f"  #{r['n']:<3} [{r['category']}] {r['question']}\n        missing: {r['final']['missing']}")

    if args.show:
        print(f"\nLowest MRR (final 8):")
        for r in sorted(rows, key=lambda r: r["final"]["mrr"])[:args.show]:
            print(f"  #{r['n']} MRR {r['final']['mrr']:.2f}  {r['question']}\n     keywords {r['keywords']}\n     docs {r['docs']}")

    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"course_eval_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps({"final": summary(rows, "final"), "hybrid": summary(rows, "hybrid"), "rows": rows},
                              indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\nmedian {statistics.median(r['seconds'] for r in rows):.1f} s per question; details: {out}")


if __name__ == "__main__":
    main()
