"""Chunking logic shared by the command-line ingest (ingest.py) and the ingest Lambda.

A markdown document is turned into chunks like this:
  1. Parse it into a tree of sections by heading (## and deeper; # lines give the title).
  2. Pack the tree: a section that fits in MAX_TOKENS stays whole; otherwise its
     sub-sections are grouped greedily, and text that is still too long is split
     on paragraphs/lines with OVERLAP_TOKENS of overlap.
  3. Merge any piece under MIN_TOKENS into a neighbour.
  4. Prefix each piece with a context header (document, type, section) and hash it.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

import tiktoken
from botocore.exceptions import ClientError
from openai import OpenAI

EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIM = 1536
OPENAI_SECRET_ID = "insurellm-rag/openai"   # Secrets Manager secret holding {"OPENAI_API_KEY": "..."}

MAX_TOKENS = 500       # max body tokens per chunk (header not counted)
OVERLAP_TOKENS = 60    # carried over when a long section is split
MIN_TOKENS = 60        # smaller pieces are merged into a neighbour
ENCODING = "cl100k_base"  # tokenizer used by text-embedding-3-small

_enc = tiktoken.get_encoding(ENCODING)

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
RULE_RE = re.compile(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$")   # --- dividers, signature lines


def count_tokens(text: str) -> int:
    return len(_enc.encode(text))


# ---------- Data ----------

@dataclass
class Chunk:
    doc_path: str       # e.g. products/Bizllm.md
    doc_type: str       # company | contracts | employees | products
    title: str          # e.g. Bizllm
    heading: str        # e.g. Pricing
    chunk_index: int
    content: str        # context header + body; this is what gets embedded
    token_count: int    # tokens in content
    content_hash: str   # sha256 of content


@dataclass
class _Section:
    level: int                                   # 1 = document root, 2..6 = ## .. ######
    title: str
    lines: list[str] = field(default_factory=list)
    children: list[_Section] = field(default_factory=list)


@dataclass
class _Piece:
    path: list[str]     # heading path, e.g. ["Features", "3. Cyber Risk Assessment"]
    text: str


# ---------- 1. Parse ----------

def _parse(markdown: str) -> tuple[str, _Section]:
    """Return (title from the last # heading, section tree)."""
    root = _Section(level=1, title="")
    stack = [root]
    h1s: list[str] = []
    in_fence = False

    for line in markdown.replace("\r\n", "\n").split("\n"):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        if not in_fence:
            m = HEADING_RE.match(line)
            if m:
                level, text = len(m.group(1)), m.group(2).strip()
                if level == 1:
                    h1s.append(text)    # "# Product Summary", "# Bizllm" -> title is the last one
                    continue
                while stack[-1].level >= level:
                    stack.pop()
                section = _Section(level, text)
                stack[-1].children.append(section)
                stack.append(section)
                continue
            if RULE_RE.match(line):
                continue
        stack[-1].lines.append(line)

    return (h1s[-1] if h1s else ""), root


def _own_text(s: _Section) -> str:
    """The section's heading line plus the text directly under it (not its sub-sections)."""
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(s.lines)).strip()
    if s.level == 1:
        return body
    head = f"{'#' * s.level} {s.title}"
    return f"{head}\n{body}" if body else head


def _full_text(s: _Section) -> str:
    parts = [_own_text(s)] + [_full_text(c) for c in s.children]
    return "\n\n".join(p for p in parts if p)


# ---------- 2. Pack ----------

def _split_long_text(text: str) -> list[str]:
    """Split text over MAX_TOKENS on paragraphs, then lines, then raw tokens, with overlap."""
    units: list[tuple[str, str]] = []   # (separator before, text)
    for block in re.split(r"\n\s*\n", text):
        block = block.strip("\n")
        if not block.strip():
            continue
        if count_tokens(block) <= MAX_TOKENS:
            units.append(("\n\n", block))
            continue
        for i, line in enumerate(block.split("\n")):
            sep = "\n\n" if i == 0 else "\n"
            if count_tokens(line) <= MAX_TOKENS:
                units.append((sep, line))
            else:
                ids = _enc.encode(line)
                for j in range(0, len(ids), MAX_TOKENS - OVERLAP_TOKENS):
                    units.append((sep if j == 0 else "\n", _enc.decode(ids[j:j + MAX_TOKENS])))

    def render(us: list[tuple[str, str]]) -> str:
        return "".join((sep if i else "") + t for i, (sep, t) in enumerate(us))

    def indent(line: str) -> int:
        return len(line) - len(line.lstrip())

    def overlap_tail(us: list[tuple[str, str]]) -> list[tuple[str, str]]:
        """Last whole lines of the previous chunk, up to OVERLAP_TOKENS.

        If the overlap starts inside an indented list, the parent item lines above it
        (e.g. '5. **Catastrophe Modeling Integration:**') are added in front, so the
        sub-bullets keep their meaning even when that goes slightly over OVERLAP_TOKENS.
        """
        lines = render(us).split("\n")
        start, total = len(lines), 0
        while start > 0:
            n = count_tokens(lines[start - 1])
            if total + n > OVERLAP_TOKENS:
                break
            start -= 1
            total += n
        while start < len(lines) and not lines[start].strip():
            start += 1                  # skip leading blank lines
        tail = lines[start:]
        if not tail:
            return []

        parents: list[str] = []
        level = indent(tail[0])
        for line in reversed(lines[:start]):
            if level == 0:
                break
            if line.strip() and indent(line) < level:
                parents.insert(0, line)
                level = indent(line)

        text = "\n".join(parents + tail).rstrip()
        return [("", text)] if text.strip() else []

    chunks: list[str] = []
    current: list[tuple[str, str]] = []
    for unit in units:
        if current and count_tokens(render(current + [unit])) > MAX_TOKENS:
            chunks.append(render(current))
            current = overlap_tail(current)
            if current and count_tokens(render(current + [unit])) > MAX_TOKENS:
                current = []
        current.append(unit)
    if current:
        chunks.append(render(current))
    return chunks


def _pack(s: _Section, path: list[str]) -> list[_Piece]:
    if s.level > 1:
        path = path + [s.title]
    whole = _full_text(s)
    if not whole:
        return []
    if count_tokens(whole) <= MAX_TOKENS:
        return [_Piece(path, whole)]

    # Too big: the section's own text and each sub-section become units, grouped greedily.
    units: list[tuple[str | None, str, _Section | None]] = []
    own = _own_text(s)
    if own:
        units.append((None, own, None))
    units += [(c.title, _full_text(c), c) for c in s.children]

    pieces: list[_Piece] = []
    group: list[tuple[str | None, str, _Section | None]] = []

    def flush() -> None:
        if not group:
            return
        titles = [t for t, _, _ in group if t]
        label = [] if not titles else [titles[0]] if len(titles) == 1 else [f"{titles[0]} … {titles[-1]}"]
        pieces.append(_Piece(path + label, "\n\n".join(text for _, text, _ in group)))
        group.clear()

    for unit in units:
        _, text, child = unit
        if count_tokens(text) > MAX_TOKENS:
            flush()
            if child is not None:
                pieces.extend(_pack(child, path))
            else:
                pieces.extend(_Piece(path, part) for part in _split_long_text(text))
            continue
        if group and count_tokens("\n\n".join([t for _, t, _ in group] + [text])) > MAX_TOKENS:
            flush()
        group.append(unit)
    flush()
    return pieces


# ---------- 3. Merge small pieces ----------

def _merge_small(pieces: list[_Piece]) -> list[_Piece]:
    def joined(a: _Piece, b: _Piece) -> _Piece:
        ha, hb = " > ".join(a.path), " > ".join(b.path)
        path = a.path if ha == hb else [f"{ha} | {hb}" if ha else hb]
        return _Piece(path, f"{a.text}\n\n{b.text}")

    out = list(pieces)
    i = 0
    while i < len(out):
        if len(out) > 1 and count_tokens(out[i].text) < MIN_TOKENS:
            if i + 1 < len(out) and count_tokens(out[i].text + out[i + 1].text) <= MAX_TOKENS:
                out[i:i + 2] = [joined(out[i], out[i + 1])]
                continue
            if i > 0 and count_tokens(out[i - 1].text + out[i].text) <= MAX_TOKENS:
                out[i - 1:i + 1] = [joined(out[i - 1], out[i])]
                i -= 1
                continue
        i += 1
    return out


# ---------- Embedding ----------

def openai_client(session) -> OpenAI:
    """OpenAI client using the key stored in Secrets Manager. `session` is a boto3.Session."""
    secret = session.client("secretsmanager").get_secret_value(SecretId=OPENAI_SECRET_ID)
    api_key = json.loads(secret["SecretString"])["OPENAI_API_KEY"]
    return OpenAI(api_key=api_key, max_retries=5)


def embed_texts(client: OpenAI, texts: list[str], batch_size: int = 100) -> list[list[float]]:
    """Embed texts in batches; returns one 1536-number vector per text, in the same order."""
    vectors: list[list[float]] = []
    for i in range(0, len(texts), batch_size):
        resp = client.embeddings.create(model=EMBEDDING_MODEL, input=texts[i:i + batch_size])
        vectors += [d.embedding for d in sorted(resp.data, key=lambda d: d.index)]
    return vectors


# ---------- S3 (source of truth) ----------

KB_BUCKET = os.environ.get("KB_BUCKET", "insurellm-rag-kb-chamod-2026")
KB_PREFIX = "knowledge-base/"


def doc_path_from_key(key: str) -> str | None:
    """'knowledge-base/products/Bizllm.md' -> 'products/Bizllm.md'; None if not a KB markdown file."""
    if not key.startswith(KB_PREFIX) or not key.lower().endswith(".md"):
        return None
    return key[len(KB_PREFIX):]


def list_s3_keys(s3, bucket: str = KB_BUCKET) -> list[str]:
    """All markdown object keys under the knowledge-base prefix."""
    keys: list[str] = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=KB_PREFIX):
        keys += [o["Key"] for o in page.get("Contents", []) if doc_path_from_key(o["Key"])]
    return sorted(keys)


def read_s3_text(s3, key: str, bucket: str = KB_BUCKET) -> str:
    return s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8")


# ---------- Database (Aurora PostgreSQL via the RDS Data API) ----------

DB_CLUSTER_ID = "insurellm-rag-db"
DB_NAME = "rag"


def _to_params(values: dict[str, Any]) -> list[dict]:
    """Python values -> Data API typed parameters."""
    out = []
    for name, v in values.items():
        if v is None:
            val = {"isNull": True}
        elif isinstance(v, bool):
            val = {"booleanValue": v}
        elif isinstance(v, int):
            val = {"longValue": v}
        elif isinstance(v, float):
            val = {"doubleValue": v}
        else:
            val = {"stringValue": str(v)}
        out.append({"name": name, "value": val})
    return out


def _from_field(f: dict) -> Any:
    return None if f.get("isNull") else next(iter(f.values()))


@dataclass
class Db:
    """Small wrapper around the Data API: typed parameters, transactions, and
    waiting while an auto-paused cluster resumes."""
    client: Any         # boto3 "rds-data" client
    cluster_arn: str
    secret_arn: str
    database: str = DB_NAME

    @classmethod
    def from_session(cls, session) -> Db:
        """ARNs come from env vars (Lambda) or are looked up from the cluster name (laptop)."""
        cluster_arn = os.environ.get("DB_CLUSTER_ARN")
        secret_arn = os.environ.get("DB_SECRET_ARN")
        if not (cluster_arn and secret_arn):
            cluster = session.client("rds").describe_db_clusters(
                DBClusterIdentifier=os.environ.get("DB_CLUSTER_ID", DB_CLUSTER_ID))["DBClusters"][0]
            cluster_arn = cluster["DBClusterArn"]
            secret_arn = cluster["MasterUserSecret"]["SecretArn"]
        return cls(session.client("rds-data"), cluster_arn, secret_arn, os.environ.get("DB_NAME", DB_NAME))

    def _call(self, fn, **kwargs) -> dict:
        for attempt in range(1, 13):        # up to ~60 s while the database wakes up
            try:
                return fn(resourceArn=self.cluster_arn, secretArn=self.secret_arn, **kwargs)
            except ClientError as e:
                err = e.response.get("Error", {})
                resuming = err.get("Code") == "DatabaseResumingException" or "resuming" in err.get("Message", "").lower()
                if not resuming or attempt == 12:
                    raise
                if attempt == 1:
                    print("  database is resuming from auto-pause, waiting ...")
                time.sleep(5)
        raise RuntimeError("unreachable")

    def execute(self, sql: str, params: dict[str, Any] | None = None, tx: str | None = None) -> list[list]:
        kwargs: dict[str, Any] = {"database": self.database, "sql": sql, "parameters": _to_params(params or {})}
        if tx:
            kwargs["transactionId"] = tx
        resp = self._call(self.client.execute_statement, **kwargs)
        return [[_from_field(f) for f in rec] for rec in resp.get("records", [])]

    def execute_batch(self, sql: str, param_sets: list[dict[str, Any]], tx: str) -> None:
        self._call(self.client.batch_execute_statement, database=self.database, sql=sql,
                   parameterSets=[_to_params(p) for p in param_sets], transactionId=tx)

    def begin(self) -> str:
        return self._call(self.client.begin_transaction, database=self.database)["transactionId"]

    def commit(self, tx: str) -> None:
        self._call(self.client.commit_transaction, transactionId=tx)

    def rollback(self, tx: str) -> None:
        self._call(self.client.rollback_transaction, transactionId=tx)


UPSERT_SQL = """
INSERT INTO chunks (doc_path, doc_type, title, heading, chunk_index, content, token_count,
                    content_hash, embedding_model, embedding, updated_at)
VALUES (:doc_path, :doc_type, :title, :heading, :chunk_index, :content, :token_count,
        :content_hash, :embedding_model, CAST(:embedding AS vector), now())
ON CONFLICT (doc_path, chunk_index) DO UPDATE SET
    doc_type = EXCLUDED.doc_type, title = EXCLUDED.title, heading = EXCLUDED.heading,
    content = EXCLUDED.content, token_count = EXCLUDED.token_count,
    content_hash = EXCLUDED.content_hash, embedding_model = EXCLUDED.embedding_model,
    embedding = EXCLUDED.embedding, updated_at = now()
"""


def _vector_literal(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in v) + "]"


@dataclass
class StoreResult:
    chunks: int = 0
    embedded: int = 0
    unchanged: int = 0
    deleted: int = 0
    tokens_embedded: int = 0


def store_document(db: Db, oai: OpenAI, doc_path: str, chunks: list[Chunk]) -> StoreResult:
    """Make the database match `chunks` for one document.

    Only chunks whose hash or embedding model changed are embedded. Writes happen in one
    transaction under a per-document advisory lock: upsert changed chunks, then delete
    chunks beyond the new count. Running it again with the same input changes nothing.
    """
    existing = {row[0]: (row[1], row[2]) for row in db.execute(
        "SELECT chunk_index, content_hash, embedding_model FROM chunks WHERE doc_path = :p",
        {"p": doc_path})}
    changed = [c for c in chunks if existing.get(c.chunk_index) != (c.content_hash, EMBEDDING_MODEL)]
    stale = [i for i in existing if i >= len(chunks)]
    result = StoreResult(chunks=len(chunks), embedded=len(changed),
                         unchanged=len(chunks) - len(changed), deleted=len(stale),
                         tokens_embedded=sum(c.token_count for c in changed))
    if not changed and not stale:
        return result

    vectors = embed_texts(oai, [c.content for c in changed]) if changed else []

    tx = db.begin()
    try:
        db.execute("SELECT 1 FROM pg_advisory_xact_lock(hashtextextended(:p, 0))", {"p": doc_path}, tx)
        rows = [{
            "doc_path": c.doc_path, "doc_type": c.doc_type, "title": c.title, "heading": c.heading,
            "chunk_index": c.chunk_index, "content": c.content, "token_count": c.token_count,
            "content_hash": c.content_hash, "embedding_model": EMBEDDING_MODEL,
            "embedding": _vector_literal(v),
        } for c, v in zip(changed, vectors)]
        for i in range(0, len(rows), 10):
            db.execute_batch(UPSERT_SQL, rows[i:i + 10], tx)
        db.execute("DELETE FROM chunks WHERE doc_path = :p AND chunk_index >= :n",
                   {"p": doc_path, "n": len(chunks)}, tx)
        db.commit(tx)
    except Exception:
        try:
            db.rollback(tx)
        except Exception:
            pass
        raise
    return result


def list_db_documents(db: Db) -> set[str]:
    return {row[0] for row in db.execute("SELECT DISTINCT doc_path FROM chunks")}


def delete_document(db: Db, doc_path: str) -> int:
    """Remove every chunk of one document (under the same advisory lock). Returns rows deleted."""
    tx = db.begin()
    try:
        db.execute("SELECT 1 FROM pg_advisory_xact_lock(hashtextextended(:p, 0))", {"p": doc_path}, tx)
        deleted = len(db.execute("DELETE FROM chunks WHERE doc_path = :p RETURNING 1", {"p": doc_path}, tx))
        db.commit(tx)
        return deleted
    except Exception:
        try:
            db.rollback(tx)
        except Exception:
            pass
        raise


# ---------- 4. Public API ----------

def chunk_document(doc_path: str, markdown: str) -> list[Chunk]:
    """Chunk one markdown document. doc_path is relative to the knowledge base, e.g. 'products/Bizllm.md'."""
    p = PurePosixPath(doc_path)
    doc_type = p.parts[0] if len(p.parts) > 1 else "general"
    h1_title, root = _parse(markdown)
    title = h1_title or p.stem

    chunks: list[Chunk] = []
    for i, piece in enumerate(_merge_small(_pack(root, []))):
        heading = " > ".join(piece.path) or "Overview"
        content = f"Document: {title} ({doc_type})\nSection: {heading}\n\n{piece.text}"
        chunks.append(Chunk(
            doc_path=doc_path,
            doc_type=doc_type,
            title=title,
            heading=heading,
            chunk_index=i,
            content=content,
            token_count=count_tokens(content),
            content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        ))
    return chunks
