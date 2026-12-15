# Insurellm RAG: Knowledge Assistant on AWS

**[Live demo →](https://rag-smoky-nine.vercel.app/)**

A production retrieval-augmented generation (RAG) chatbot that answers questions about **Insurellm**, a fictional insurance-tech company. Its knowledge base is 76 markdown documents covering the company, its products, its contracts and its employees. Answers stream back word by word, cite their sources, and say "I don't know" when the documents don't contain the answer.

- **Serverless on AWS:** event-driven ingestion, Aurora PostgreSQL + pgvector, and a streaming chat API on Lambda.
- **Hybrid retrieval:** vector + keyword search, merged with Reciprocal Rank Fusion and reranked by Cohere on Bedrock.
- **Measured quality:** a 53-case evaluation suite (results below).
- **Docs as code:** a push to `main` publishes knowledge-base changes automatically through GitHub Actions (OIDC, no stored keys).
- **Near-zero idle cost:** Aurora scales to zero, and everything else is billed per request.


![Insurellm Knowledge Assistant chat UI](docs/screenshots/chat-ui.png)

---

## Architecture

### Ingestion pipeline

![Ingestion pipeline](docs/diagrams/ingestion_pipeline.png)

1. A commit that touches `knowledge-base/*.md` on `main` triggers the **GitHub Actions** workflow `sync-knowledge-base.yml`. It assumes an AWS role through OIDC, uploads the changed files and removes deleted ones. A manual run does a full sync.
2. The **S3 bucket** is versioned and is the source of truth. Each `ObjectCreated` or `ObjectRemoved` event invokes the **ingestion Lambda**.
3. **ObjectCreated:** the Lambda reads the file and splits it into chunks of at most 500 tokens, with a contextual header on each. It embeds only the chunks that changed, using OpenAI `text-embedding-3-small`. It then upserts them and deletes any leftover chunks of that document.
4. **ObjectRemoved:** the Lambda deletes every chunk of that document.
5. Writes go to **Aurora Serverless v2 (PostgreSQL + pgvector)** through the RDS Data API, so neither Lambda needs a VPC.
6. If an event still fails after 2 retries, it is parked in an **SQS queue**, and a CloudWatch alarm sends an email.

### Query pipeline

![Query pipeline](docs/diagrams/query_pipeline.png)

1. The browser calls the Next.js route `/api/chat`, which runs on the server. That route signs the request with **SigV4**, so the AWS keys never reach the browser.
2. The **Lambda Function URL** (`AWS_IAM` auth, `RESPONSE_STREAM` mode) invokes the chat Lambda.
3. Inside the Lambda, the **Lambda Web Adapter** turns the invoke into a plain HTTP request to a **FastAPI** app, which runs the pipeline:
   1. **Rewrite** the question into a standalone query when there is chat history (gpt-4.1-mini).
   2. **Hybrid search:** vector search (top 20 by meaning) and keyword search (top 20 by words), in one SQL query.
   3. **Merge** the two lists with **RRF** (k = 60) and keep the best 25.
   4. **Rerank** with **Cohere Rerank 3.5 on Bedrock**, keeping the best 8 with at most 2 per document.
   5. **Generate** a grounded answer with `[n]` citations (gpt-4.1-mini).
4. The answer streams back as server-sent events (SSE) through the adapter, the Function URL and Next.js: tokens first, then sources, then `[DONE]`.

The reasoning behind every choice is recorded in the design document, as 18 decisions: [docs/RAG-design-decisions.pdf](docs/RAG-design-decisions.pdf).

---

## Evaluation

[`rag_BE/backend_tests/evaluate.py`](rag_BE/backend_tests/evaluate.py) runs 53 hand-written cases:

| Category | Cases |
| --- | --- |
| Facts | 15 |
| Pricing | 8 |
| Unanswerable | 8 |
| Contract details | 5 |
| Follow-ups | 5 |
| Look-alike names | 4 |
| Identifiers | 3 |
| Lists | 3 |
| Ambiguous | 1 |
| Negative | 1 |

The retrieval metrics are computed exactly, by comparing document paths. A `gpt-4.1` judge scores the answers.

| Metric | Result |
| --- | --- |
| hit@25 (search found an expected document) | **100%** |
| hit@8 (the answer model saw it) | **100%** |
| recall@8 | **0.98** |
| MRR@8 | **0.93** |
| Answer correctness | **0.98** |
| Faithful to the passages | **52 / 53** |
| Unanswerable questions correctly declined | **8 / 8** |
| Median latency (warm) | **2.8 s** |

---

## Tech stack

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16 (App Router), React 19, Tailwind CSS 4, [`rag-ui-cpw`](https://www.npmjs.com/package/rag-ui-cpw) chat UI package |
| Hosting | Vercel (frontend), AWS us-east-1 (backend) |
| API | FastAPI on AWS Lambda (Python 3.13, arm64) with the Lambda Web Adapter, Function URL with response streaming |
| Database | Aurora Serverless v2, PostgreSQL 17 + pgvector, full-text search, RDS Data API |
| Models | OpenAI `text-embedding-3-small` and `gpt-4.1-mini`; Cohere Rerank 3.5 on Amazon Bedrock |
| Storage and events | S3 (versioned), S3 event notifications, SQS on-failure destination |
| Secrets | AWS Secrets Manager |
| CI/CD | GitHub Actions with OIDC role assumption |
| Monitoring | CloudWatch Logs (30-day retention), a custom metric filter for chat errors, alarms, SNS email, an AWS Budget alarm |

---

## Repository layout

```
.
├── chatbot_FE/              Next.js frontend (chat UI + signed /api/chat proxy)
├── rag_BE/
│   ├── backend_lambda/      Everything packaged into the two Lambdas, plus build scripts
│   │   ├── ingest_core.py   Parse, chunk, embed, store (shared logic)
│   │   ├── lambda_ingest.py S3 event handler (ingestion Lambda)
│   │   ├── app.py           FastAPI chat API (chat Lambda)
│   │   ├── pipeline.py      Rewrite → retrieve → generate
│   │   └── retrieval.py     Hybrid search, RRF, rerank
│   ├── backend_tests/       Local tools: ingest/search/ask CLIs, evaluation set and runner
│   └── README.md            How to build the Lambda zips
├── knowledge-base/          76 markdown documents (company, products, contracts, employees)
├── docs/
│   ├── RAG-design-decisions.pdf   Full design document
│   └── diagrams/            Architecture diagrams and their generator
└── .github/workflows/
    └── sync-knowledge-base.yml    Publishes knowledge-base changes to S3
```

---

## Try it

**Live demo: [rag-smoky-nine.vercel.app](https://rag-smoky-nine.vercel.app/)**

Ask anything about Insurellm, for example:

- *Who is the CEO of Insurellm?*
- *What does Bizllm cost?*, then the follow-up *Which clients use it?*
- *What are the payment terms in the FastTrack contract?*
- *What is Insurellm's stock price?* (not in the documents, so it should say it doesn't know)

The first answer after a quiet period can take about 20 seconds while the database wakes up.

## Updating the knowledge base

Edit, add or delete files in `knowledge-base/`, then push to `main`. GitHub Actions syncs the changes to S3, and the ingestion Lambda re-indexes only the documents that changed. Changes are usually searchable within about a minute.

---

## Operations and cost

- **Alerts:**
  - A failed ingestion lands in SQS, and an alarm sends an email.
  - Chat errors are counted from structured logs by a metric filter, and an alarm sends an email. A metric filter is needed because errors can happen after the stream has already returned `200 OK`.
- **Security:**
  - The Function URL requires IAM auth, and the frontend signs with an invoke-only IAM user.
  - Secrets live in Secrets Manager.
  - CI uses OIDC, so no long-lived keys are stored in GitHub.
- **Cost:**
  - When idle, the cost is close to zero: Aurora pauses, and Lambda, Bedrock and OpenAI are billed per request.
  - Embedding the whole knowledge base costs under $0.01.
  - A $10/month AWS Budget alarm guards against surprises.
- **Cold start:** the first request after an idle period takes about 20 seconds while Aurora resumes. Warm answers complete in about 3 seconds.

---

## Diagrams

[`docs/diagrams/make_diagrams.py`](docs/diagrams/make_diagrams.py) generates both diagrams.

- The AWS icons are the official [AWS Architecture Icons](https://aws.amazon.com/architecture/icons/).
- The brand logos come from [Simple Icons](https://simpleicons.org/) (CC0).
