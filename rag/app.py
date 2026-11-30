"""Chat API: answers questions with the RAG pipeline, streamed as server-sent events (SSE).

POST /chat/stream
    Request : {"message": "how much does it cost?",
               "history": [{"role": "user" | "assistant", "content": "..."}, ...]}
    Response: text/event-stream
        data: {"content": "..."}                      many - the answer, piece by piece
        data: {"sources": [{"n", "doc_path", "title", "heading", "score", "snippet"}, ...]}
        data: {"error": "..."}                        only if something failed
        data: [DONE]
GET /health -> {"status": "ok"}




Same request/response shape as the v1 backend, so the existing chat page works unchanged
(it ignores the new "sources" event until the page is updated to show it).

Deployed as a Lambda behind the Lambda Web Adapter (which streams the response), with a Function
URL using AuthType AWS_IAM. Callers sign requests (SigV4); the Next.js server route does that with
the keys of an IAM user that may only invoke this function. The function's own IAM role does the rest.
Environment: ALLOWED_ORIGINS (comma-separated, default http://localhost:3000),
             DB_CLUSTER_ARN, DB_SECRET_ARN (in Lambda; looked up by cluster name locally).
"""
import json
import logging
import os
import threading
import time
from collections.abc import Iterator
from typing import Literal

# The tokenizer file is bundled in the Lambda zip, so nothing is downloaded at runtime.
_HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.isdir(os.path.join(_HERE, "tiktoken_cache")):
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", os.path.join(_HERE, "tiktoken_cache"))

import boto3  # noqa: E402
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import StreamingResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from ingest_core import Db, openai_client  # noqa: E402
from pipeline import retrieve, sources_of, stream_answer  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("chat")

MAX_MESSAGE_CHARS = 2000      # longer questions are rejected (422)
MAX_HISTORY = 20              # messages; the pipeline itself only uses the last few
SNIPPET_CHARS = 600           # passage text sent with each source, for the UI

ALLOWED_ORIGINS = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "http://localhost:3000").split(",")
                   if o.strip()]

app = FastAPI(title="Insurellm RAG Chat API")
app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS, allow_credentials=False,
                   allow_methods=["GET", "POST", "OPTIONS"], allow_headers=["Content-Type"])


class HistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=8000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)
    history: list[HistoryItem] = Field(default_factory=list, max_length=MAX_HISTORY)


# Clients are created on the first request and reused while the process (or Lambda container) lives.
_clients: dict = {}
_lock = threading.Lock()


def _get_clients():
    with _lock:
        if not _clients:
            session = boto3.Session()
            _clients["db"] = Db.from_session(session)
            _clients["oai"] = openai_client(session)
            _clients["bedrock"] = session.client("bedrock-agent-runtime")
    return _clients["db"], _clients["oai"], _clients["bedrock"]


def _sse(payload) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def _chat_events(req: ChatRequest) -> Iterator[str]:
    history = [h.model_dump() for h in req.history]
    question = req.message.strip()
    start = time.perf_counter()
    entry: dict = {"event": "chat", "question": question, "history_messages": len(history)}
    try:
        db, oai, bedrock = _get_clients()
        r = retrieve(db, oai, bedrock, question, history)
        entry.update(search_query=r.search_query, reranked=r.reranked,
                     timings={k: round(v, 2) for k, v in r.timings.items()},
                     passages=[f"{c.doc_path}#{c.chunk_index} ({c.rerank_score})" for c in r.chunks])

        first_token = None
        for piece in stream_answer(oai, r, history):
            if first_token is None:
                first_token = time.perf_counter() - start
            yield _sse({"content": piece})

        sources = [dict(s, snippet=c.content.split("\n\n", 1)[-1][:SNIPPET_CHARS])
                   for s, c in zip(sources_of(r.chunks), r.chunks)]
        yield _sse({"sources": sources})
        entry["first_token_s"] = round(first_token, 2) if first_token is not None else None
    except Exception as e:  # noqa: BLE001 - the 200 status is already sent, so report in-stream
        log.exception("chat request failed")
        entry["error"] = f"{type(e).__name__}: {e}"
        # Don't leak internal details to the browser; the full error is in the logs.
        yield _sse({"error": "Sorry, something went wrong while answering. Please try again."})
    finally:
        entry["total_s"] = round(time.perf_counter() - start, 2)
        log.info(json.dumps(entry))
    yield "data: [DONE]\n\n"


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/chat/stream")
def chat_stream(req: ChatRequest):
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="message must not be empty")
    return StreamingResponse(_chat_events(req), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
