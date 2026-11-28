"""AWS Lambda: keep Aurora in sync with the knowledge base in S3.

Triggered by S3 event notifications (ObjectCreated:* and ObjectRemoved:* for knowledge-base/*.md).
For every record it looks at the *current* state of the object instead of trusting the event,
so late, duplicated or out-of-order events still leave the database correct:
    object exists  -> chunk it and store_document()  (only changed chunks are embedded)
    object is gone -> delete_document()
Any exception fails the invocation: Lambda retries it, and after the last retry the event goes
to the on-failure destination (an SQS queue).

Handler: lambda_ingest.handler
Environment: DB_CLUSTER_ARN, DB_SECRET_ARN (optional DB_NAME, KB_BUCKET)

Local test (uses your AWS CLI profile; same code path as in Lambda):
    python lambda_ingest.py "knowledge-base/products/Bizllm.md" --profile rag
"""
import json
import logging
import os
import urllib.parse
from dataclasses import asdict

# The tokenizer file is bundled in the zip (see build_lambda.ps1), so nothing is downloaded at runtime.
_HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.isdir(os.path.join(_HERE, "tiktoken_cache")):
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", os.path.join(_HERE, "tiktoken_cache"))

import boto3  # noqa: E402
from botocore.exceptions import ClientError  # noqa: E402

from ingest_core import (Db, chunk_document, delete_document, doc_path_from_key,  # noqa: E402
                         openai_client, store_document)

log = logging.getLogger()
log.setLevel(logging.INFO)

# Created on first use and reused while the Lambda container stays warm.
_cache: dict = {}


def _clients():
    if not _cache:
        session = boto3.Session()
        _cache["s3"] = session.client("s3")
        _cache["db"] = Db.from_session(session)
        _cache["oai"] = openai_client(session)
    return _cache["s3"], _cache["db"], _cache["oai"]


def _read_current(s3, bucket: str, key: str) -> str | None:
    """Current object text, or None if it no longer exists."""
    try:
        return s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8")
    except ClientError as e:
        if e.response["Error"]["Code"] in ("NoSuchKey", "404"):
            return None
        raise


def handler(event, context):
    processed = []
    for record in event.get("Records", []):
        bucket = record["s3"]["bucket"]["name"]
        key = urllib.parse.unquote_plus(record["s3"]["object"]["key"])   # S3 events URL-encode keys
        doc_path = doc_path_from_key(key)
        if doc_path is None:
            log.info(json.dumps({"action": "skip", "key": key, "reason": "not a knowledge-base .md file"}))
            continue

        s3, db, oai = _clients()
        text = _read_current(s3, bucket, key)
        if text is None:
            deleted = delete_document(db, doc_path)
            entry = {"action": "delete", "doc_path": doc_path, "chunks_deleted": deleted}
        else:
            result = store_document(db, oai, doc_path, chunk_document(doc_path, text))
            entry = {"action": "upsert", "doc_path": doc_path, **asdict(result)}
        entry["event"] = record.get("eventName")
        log.info(json.dumps(entry))
        processed.append(entry)
    return {"processed": processed}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run the handler locally with a fake S3 event.")
    parser.add_argument("key", help='S3 key, e.g. "knowledge-base/products/Bizllm.md"')
    parser.add_argument("--bucket", default=os.environ.get("KB_BUCKET", "insurellm-rag-kb-chamod-2026"))
    parser.add_argument("--profile", help="AWS CLI profile, e.g. rag")
    args = parser.parse_args()

    if args.profile:
        os.environ["AWS_PROFILE"] = args.profile
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    fake_event = {"Records": [{"eventName": "ObjectCreated:Put",
                               "s3": {"bucket": {"name": args.bucket},
                                      "object": {"key": urllib.parse.quote_plus(args.key)}}}]}
    print(json.dumps(handler(fake_event, None), indent=2))
