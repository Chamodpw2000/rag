"""Command-line ingestion.

Source (pick one):
    --local ..\\..\\knowledge-base     markdown files in a local folder
    --s3                          markdown files under s3://<bucket>/knowledge-base/ (the source of truth)

Mode (pick one):
    --preview                     chunk only and write chunks_preview.md (no OpenAI, no database)
    --search-test "question"      embed everything in memory and print the top 5 chunks (nothing stored)
    --store                       embed new/changed chunks and write them to Aurora (safe to re-run)
    --store --prune               ...and also delete chunks of documents that no longer exist in the source

Examples:
    python ingest.py --local ..\\..\\knowledge-base --preview
    python ingest.py --s3 --store --prune --profile rag
"""
import argparse
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import _lambda_path  # noqa: F401  (puts ../backend_lambda on sys.path)
from ingest_core import (EMBEDDING_DIM, EMBEDDING_MODEL, KB_BUCKET, KB_PREFIX, MAX_TOKENS, MIN_TOKENS,
                         Chunk, Db, StoreResult, chunk_document, count_tokens, delete_document,
                         doc_path_from_key, embed_texts, list_db_documents, list_s3_keys,
                         openai_client, read_s3_text, store_document)


# ---------- Loading ----------

def load_documents(args, session) -> dict[str, str]:
    """doc_path -> markdown, from the local folder or from S3."""
    if args.local:
        files = sorted(args.local.rglob("*.md"))
        return {f.relative_to(args.local).as_posix(): f.read_text(encoding="utf-8") for f in files}

    s3 = session.client("s3")
    keys = list_s3_keys(s3, args.bucket)
    print(f"Reading {len(keys)} documents from s3://{args.bucket}/{KB_PREFIX} ...")
    return {doc_path_from_key(k): read_s3_text(s3, k, args.bucket) for k in keys}


def chunk_all(docs: dict[str, str], verbose: bool = False) -> dict[str, list[Chunk]]:
    by_doc: dict[str, list[Chunk]] = {}
    for doc_path, markdown in sorted(docs.items()):
        by_doc[doc_path] = chunk_document(doc_path, markdown)
        if verbose:
            print(f"{len(by_doc[doc_path]):3d} chunks  {doc_path}")
    return by_doc


# ---------- Modes ----------

def preview(by_doc: dict[str, list[Chunk]], out_file: Path) -> None:
    all_chunks = [c for chunks in by_doc.values() for c in chunks]
    if not all_chunks:
        sys.exit("No chunks: the source has no markdown documents.")
    sizes = [c.token_count for c in all_chunks]
    bodies = [count_tokens(c.content.split("\n\n", 1)[1]) for c in all_chunks]
    print()
    print(f"Documents : {len(by_doc)}")
    print(f"Chunks    : {len(all_chunks)}")
    print(f"Tokens    : min {min(sizes)}, median {int(statistics.median(sizes))}, "
          f"max {max(sizes)}, total {sum(sizes)} (with headers)")
    print(f"Oversized : {sum(b > MAX_TOKENS for b in bodies)} bodies over {MAX_TOKENS} tokens")
    print(f"Tiny      : {sum(b < MIN_TOKENS for b in bodies)} bodies under {MIN_TOKENS} tokens")

    with out_file.open("w", encoding="utf-8") as fh:
        for c in all_chunks:
            fh.write(f"\n{'=' * 100}\n{c.doc_path}  #{c.chunk_index}  "
                     f"({c.token_count} tokens, hash {c.content_hash[:12]})\n{'=' * 100}\n")
            fh.write(c.content + "\n")
    print(f"\nPreview written to {out_file.resolve()}")


def search_test(by_doc: dict[str, list[Chunk]], question: str, session) -> None:
    chunks = [c for cs in by_doc.values() for c in cs]
    client = openai_client(session)

    print(f"Embedding {len(chunks)} chunks with {EMBEDDING_MODEL} ...")
    vectors = embed_texts(client, [c.content for c in chunks])
    q = embed_texts(client, [question])[0]
    print(f"Vector size: {len(q)} (expected {EMBEDDING_DIM}); first values: {[round(x, 4) for x in q[:5]]}")

    # OpenAI embeddings have length 1, so the dot product equals cosine similarity.
    scored = sorted(((sum(a * b for a, b in zip(q, v)), c) for v, c in zip(vectors, chunks)),
                    key=lambda t: t[0], reverse=True)

    print(f"\nTop 5 chunks for: {question!r}\n")
    for rank, (score, c) in enumerate(scored[:5], 1):
        body = c.content.split("\n\n", 1)[1].replace("\n", " ")
        print(f"{rank}. {score:.3f}  {c.doc_path}  #{c.chunk_index}  [{c.heading}]")
        print(f"   {body[:160]}...\n")


def store(by_doc: dict[str, list[Chunk]], session, prune: bool, assume_yes: bool) -> None:
    db = Db.from_session(session)
    oai = openai_client(session)

    total = StoreResult()
    for doc_path, chunks in by_doc.items():
        r = store_document(db, oai, doc_path, chunks)
        print(f"{r.chunks:3d} chunks | {r.embedded:3d} embedded | {r.unchanged:3d} unchanged | "
              f"{r.deleted:2d} deleted  {doc_path}")
        for field in ("chunks", "embedded", "unchanged", "deleted", "tokens_embedded"):
            setattr(total, field, getattr(total, field) + getattr(r, field))

    pruned_docs = pruned_chunks = 0
    if prune:
        orphans = sorted(list_db_documents(db) - set(by_doc))
        if not orphans:
            print("\nPrune: nothing to remove; every document in the database exists in the source.")
        elif not by_doc:
            print("\nPrune skipped: the source has no documents, refusing to empty the database.")
        else:
            print(f"\nPrune: {len(orphans)} document(s) are in the database but not in the source:")
            for p in orphans:
                print(f"   - {p}")
            answer = "y" if assume_yes else input("Delete their chunks? [y/N] ").strip().lower()
            if answer == "y":
                for p in orphans:
                    pruned_chunks += delete_document(db, p)
                    pruned_docs += 1
                print(f"Deleted {pruned_chunks} chunks from {pruned_docs} document(s).")
            else:
                print("Nothing deleted.")

    rows = db.execute("SELECT count(*), count(DISTINCT doc_path) FROM chunks")[0]
    print()
    print(f"Documents : {len(by_doc)} in source")
    print(f"Chunks    : {total.chunks} ({total.embedded} embedded, {total.unchanged} unchanged, "
          f"{total.deleted} deleted)")
    if prune:
        print(f"Pruned    : {pruned_docs} document(s), {pruned_chunks} chunks")
    print(f"Tokens    : {total.tokens_embedded} embedded (~${total.tokens_embedded * 0.02 / 1e6:.4f})")
    print(f"Database  : {rows[0]} chunks from {rows[1]} documents in table 'chunks'")


# ---------- CLI ----------

def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest the knowledge base.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--local", type=Path, help="local knowledge-base folder")
    source.add_argument("--s3", action="store_true", help=f"read from s3://<bucket>/{KB_PREFIX}")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", action="store_true", help="only chunk and write a preview file")
    mode.add_argument("--search-test", metavar="QUESTION", help="embed everything and show the top 5 chunks")
    mode.add_argument("--store", action="store_true", help="embed new/changed chunks and write them to Aurora")
    parser.add_argument("--prune", action="store_true", help="with --store: delete documents missing from the source")
    parser.add_argument("--yes", action="store_true", help="with --prune: don't ask for confirmation")
    parser.add_argument("--bucket", default=KB_BUCKET, help=f"S3 bucket (default {KB_BUCKET})")
    parser.add_argument("--out", type=Path, default=Path("chunks_preview.md"))
    parser.add_argument("--profile", help="AWS CLI profile, e.g. rag")
    args = parser.parse_args()

    if args.prune and not args.store:
        parser.error("--prune only works together with --store")

    session = None
    if args.s3 or not args.preview:
        import boto3
        session = boto3.Session(profile_name=args.profile)

    by_doc = chunk_all(load_documents(args, session), verbose=args.preview)

    if args.preview:
        preview(by_doc, args.out)
    elif args.store:
        store(by_doc, session, args.prune, args.yes)
    else:
        search_test(by_doc, args.search_test, session)


if __name__ == "__main__":
    main()
