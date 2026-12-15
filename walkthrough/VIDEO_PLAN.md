# Video plan: Insurellm RAG demo with voiceover

**Format:** about 5 minutes, 1366×768, with an OpenAI `gpt-4o-mini-tts` voiceover (a calm, clear technical narrator). It is recorded automatically with Playwright against the live site, https://rag-smoky-nine.vercel.app/, and assembled with ffmpeg.

**Same look as the Renewi walkthroughs:**
- The pointer is always visible and glides between moves, with an orange ripple on each click.
- Captions sit bottom-centre: a navy box with an orange chapter pill. They now also serve as subtitles of the narration.
- Intro and thank-you slides.

**New in this video: the "How RAG got it right" panel.** After each correct answer, the browser freezes and dims, and a panel slides in from the right. The panel shows:
- the theory, in 2–3 points;
- the **real search ranks** for that question, taken from `search.py` against the live database.

The narration explains the panel. Then the panel slides out and the demo continues.

**Timing:** the narration sets it. Each scene's audio is generated first, then the scene is recorded to last as long as its audio. Waiting for answers is fast-forwarded and marked `▶▶`.

**Before recording:** send one warm-up question so that Aurora's ~20-second cold start is never filmed.

---

## Storyboard

| # | Scene | ~Time | On screen |
|---|---|---|---|
| 0 | Intro slide | 0:00–0:10 | Title, subtitle, byline, AI-voice note |
| 1 | The live app | 0:10–0:25 | The hosted UI, with the sidebar and starter questions highlighted |
| 2 | Where vector search matters | 0:25–1:05 | Ask the breadwinner question → answer streams → panel |
| 3 | Where keyword search matters | 1:05–1:40 | Ask about contract HL-2025-0124 → answer → panel |
| 4 | Follow-ups: rewriting with history | 1:40–2:20 | "What is Bizllm?", then "How much does it cost?" → panel |
| 5 | Tricky questions | 2:20–3:20 | Look-alike name, ambiguous name, unanswerable question; one short panel after each |
| 6 | Ingestion pipeline | 3:20–4:05 | `docs/diagrams/ingestion_pipeline.png`, panning and zooming to each part as it is narrated |
| 7 | Query pipeline | 4:05–5:00 | `docs/diagrams/query_pipeline.png`, the same way |
| 8 | Thank-you slide | 5:00–5:08 | Live demo link, repository |

---

## Evidence: real ranks from `search.py` (15 Dec 2026)

| Question | Vector | Keyword | After rerank |
|---|---|---|---|
| *Which product protects a family if the breadwinner passes away?* | Lifellm contract **#1** | Lifellm: **not found** (the top hit is an unrelated employee) | 6 of the top 8 are Lifellm, all found only by vector search; Homellm, #1 after RRF, drops to #4 |
| *Which client has contract number HL-2025-0124?* | #3. Vector's #1 is the **wrong** Healthllm contract (United Healthcare Alliance) | **#1**, exact match on `HL-2025-0124` | Advantage Medical Coverage |
| *Who is the CEO of Insurellm?* (backup for scene 3) | #9 | **#1** | |
| *What does Maya Thompson do and where is she based?* | #1 | #1 | Maxine Thompson ranks 2nd to 4th, so the model must not mix them up |
| *What is Alex's job title?* | | | Alex Thomson, Alex Harper and Alex Chen are all in the top 5 |

---

## Narration script

About 720 words, which is roughly 5 minutes at a calm pace. Parts in *[brackets]* are stage directions and are not spoken.

### 0 · Intro slide
*[Title: "Insurellm RAG: Knowledge Assistant on AWS". Subtitle: "Hybrid retrieval · reranking · streaming on serverless AWS". Byline: "By Chamod Wanigasekara". Small print: "Narration: AI-generated voice".]*

> This is Insurellm RAG: a knowledge assistant that answers questions about a fictional insurance company from its own documents, built on serverless AWS.

### 1 · The live app
*[The site opens. A highlight moves over the sidebar, then the chat panel.]*

> Here is the live app. It knows 76 documents: eight products, thirty-two client contracts, thirty-two employee profiles and four company guides. Every answer is grounded in those documents and cites its sources. Let's put it through some tests.

### 2 · Where vector search matters
*[The question is typed: "Which product protects a family if the breadwinner passes away?" The answer streams in: Lifellm, with citations.]*

> First, a question in everyday language. No document uses the word "breadwinner", and it correctly answers Lifellm.

*[The page freezes. Panel: **Why it worked: semantic search**.]*
- Embeddings turn text into vectors, so similar meanings land close together.
- Cosine similarity finds the Lifellm passages even though no words match.
- Evidence: vector search ranked a Lifellm contract #1. Keyword search found no Lifellm passage at all.

> Here's why. Every chunk is stored as an embedding, a vector that captures its meaning. "Breadwinner passes away" lands close to "life insurance" and "beneficiaries", so vector search ranks a Lifellm contract first. Keyword search found nothing useful, because the words simply aren't there. That's the strength of semantic search.

### 3 · Where keyword search matters
*[The question is typed: "Which client has contract number HL-2025-0124?" The answer streams: Advantage Medical Coverage.]*

> Now the opposite: an exact contract number.

*[Panel: **Why it worked: keyword search**.]*
- Embeddings blur identifiers: every Healthllm contract looks alike.
- PostgreSQL full-text search matches `HL-2025-0124` exactly.
- Evidence: vector search's #1 was the wrong contract. Keyword search ranked the right one #1.

> Embeddings are poor at identifiers. To vector search, all the Healthllm contracts look almost the same, and its top result was the wrong client. Postgres full-text search matches the exact number and ranks the right contract first. Running both searches and merging them gives us the best of each.

### 4 · Follow-ups: rewriting with history
*[The question is typed: "What is Bizllm?" The answer streams. Then: "How much does it cost?" The pricing streams.]*

> Real conversations have follow-ups. "How much does it cost?" means nothing on its own.

*[Panel: **Why it worked: query rewriting**.]*
- The last six messages are sent with the question.
- `gpt-4.1-mini` rewrites it into a standalone query: "How much does Bizllm cost?"
- Search uses the rewritten query; the answer uses the original question and the history.

> Before searching, the model rewrites the question into a standalone query using the recent history. So "it" becomes Bizllm, and search finds the pricing section. Without this step, the search would have nothing to go on.

### 5 · Tricky questions
*[The question is typed: "What does Maya Thompson do and where is she based?"]*

> Now some tricky ones. Insurellm has both a Maya and a Maxine Thompson.

*[Short panel: **Look-alikes: the reranker**. Maxine's chunks rank 2nd to 4th; Cohere Rerank reads the question and each passage together and keeps the right person.]*

> Search returns both, but the reranker, a cross-encoder that reads the question and each passage together, keeps the right person, and the answer stays about Maya.

*[The question is typed: "What is Alex's job title?"]*

> There are three people called Alex.

*[Short panel: **Ambiguity**. All three Alexes are retrieved, at most two passages per document, so the model sees all of them and lists each one rather than guessing.]*

> Because we keep at most two passages per document, all three Alexes reach the model, and it lists each one instead of guessing.

*[The question is typed: "What is Insurellm's stock price?" The answer says it doesn't know.]*

> And when the answer isn't in the documents, it says so.

*[Short panel: **Grounding**. The model may answer only from the retrieved passages, with [n] citations; the evaluation set's 8 unanswerable questions were all declined.]*

> The model may answer only from the retrieved passages. In our 53-case evaluation, every unanswerable question was declined.

### 6 · Ingestion pipeline
*[The ingestion diagram appears full screen, then zooms to each part as it is named.]*

> How do the documents get in? The knowledge base lives in Git. A push to main runs GitHub Actions, which signs in to AWS with OIDC, so no keys are stored, and syncs only the changed files to a versioned S3 bucket. Each file event triggers the ingestion Lambda. For a new or changed file, it splits the document into chunks of up to 500 tokens, adds a context header to each, and embeds only the chunks whose content changed. It then upserts them into Aurora PostgreSQL with pgvector. A deleted file removes its chunks. If a file fails twice, the event is parked in a queue and an alarm emails me.

### 7 · Query pipeline
*[The query diagram appears, then zooms along the numbered path.]*

> And a question's round trip. The browser calls a Next.js route on Vercel, which signs the request with SigV4, so the keys never leave the server. The Lambda Function URL invokes the chat function, and the Lambda Web Adapter hands it to a normal FastAPI app. Inside, the pipeline runs in five steps. Rewrite the question. Search by meaning and by keywords in a single SQL query. Merge the two lists with Reciprocal Rank Fusion: each chunk scores one over sixty plus its rank in each list, so a chunk that ranks well in both rises to the top. Rerank the best twenty-five with Cohere on Bedrock and keep eight. Then generate the answer. The tokens stream back through the adapter and the Function URL as they're written, so the answer appears word by word.

### 8 · Thank-you slide
*[Thank you · live demo link · github.com/Chamodpw2000/rag]*

> Thanks for watching. The live demo and the full design document are linked below.

---

## Decisions and checks

- **Answers are live:** the exact wording can differ from run to run. After recording, each answer is checked to make sure it is correct and matches the narration (Lifellm, Advantage Medical Coverage, the Bizllm price, Maya, three Alexes, "don't know"). If one is wrong, the scene is re-recorded.
- **Exact phrasing:** the questions are typed exactly as listed above, because the evidence ranks were measured for those strings.
- **Cost:** about 10 chat requests plus the TTS for roughly 720 words, which comes to a few cents.
- **Byline:** "By Chamod Wanigasekara", with no company name.
- **The OpenAI key:** it is read from `walkthrough/.env`, which is gitignored and never committed.
