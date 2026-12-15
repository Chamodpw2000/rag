// Scenes, beats and narration for the Insurellm RAG demo video. Plan: VIDEO_PLAN.md.
//
// A beat is the unit of sync: it starts with a sync flash in the recording, and its narration (one or more
// sentences) starts with it. Every sentence is one TTS clip; `say` is what the voice reads when it differs from
// the subtitle (product names, the contract number, abbreviations).
//
// Beat kinds (record.mjs): slide · ask (type a question, wait for the answer) · focus (highlight parts of the
// page, one per sentence) · panel ("How RAG got it right", one bullet revealed per sentence) · diagram.

import crypto from 'node:crypto';

export const SITE ='https://rag-smoky-nine.vercel.app/';
export const LEAD = 0.35; // silence before the first sentence of a beat (seconds)
export const GAP = 0.3; // silence between sentences
export const TAIL = 0.6; // silence after the last sentence

// What the voice should say for names the TTS would read badly. Applied to every sentence.
const SAY = [
  [/Insurellm/g, 'Insure L L M'],
  [/Lifellm/g, 'Life L L M'],
  [/Bizllm/g, 'Biz L L M'],
  [/Healthllm/g, 'Health L L M'],
  [/Homellm/g, 'Home L L M'],
  [/HL-2025-0124/g, 'H L, twenty twenty-five, zero one two four'],
  [/SigV4/g, 'Sig V 4'],
  [/pgvector/g, 'P G vector'],
  [/OIDC/g, 'O I D C'],
  [/Next\.js/g, 'Next JS'],
  [/FastAPI/g, 'Fast A P I'],
];
export const spoken = (s) => SAY.reduce((t, [re, v]) => t.replace(re, v), s.say ?? s.text);

export const TTS = {
  model: 'gpt-4o-mini-tts',
  voice: process.env.TTS_VOICE ?? 'ash',
  style: 'Calm, clear technical narrator for a software demo video. Moderate pace, warm and confident, '
    + 'natural pauses at commas. Not salesy.',
  tempo: 1.08, // applied by tts.mjs after download (the cache key is the raw clip)
};
/** Audio file of one sentence: audio/<name>.wav, named by what is spoken and how. */
export const clipName = (line) => crypto.createHash('sha1')
  .update(`${TTS.model}|${TTS.voice}|${TTS.style}|${spoken(line)}`).digest('hex').slice(0, 16);

// Fixed regions of the live app at a 1366x668 viewport (measured from a screenshot).
const APP = {
  stats: { x: 16, y: 100, w: 290, h: 182 },
  products: { x: 16, y: 292, w: 290, h: 322 },
  chat: { x: 352, y: 100, w: 982, h: 536 },
  input: { x: 420, y: 568, w: 846, h: 58 },
};

export const SCENES = [
  {
    id: 'intro', chapter: 'Intro',
    beats: [
      { id: 'intro', kind: 'slide', slide: 'intro', lines: [
        { text: 'This is Insurellm RAG: a knowledge assistant that answers questions about a fictional insurance company from its own documents, built on serverless AWS.' },
      ] },
    ],
  },
  {
    id: 'app', chapter: 'The live app',
    beats: [
      { id: 'app', kind: 'focus', lines: [
        { text: 'Here is the live app.', focus: APP.chat },
        { text: 'It knows 76 documents: eight products, thirty-two client contracts, thirty-two employee profiles and four company guides.', focus: APP.stats },
        { text: 'Every answer is grounded in those documents, and cites its sources.', focus: APP.products },
        { text: "Let's put it through some tests.", focus: APP.input },
      ] },
    ],
  },
  {
    id: 'vector', chapter: 'Where vector search matters',
    beats: [
      { id: 'vector-ask', kind: 'ask', q: 'Which product protects a family if the breadwinner passes away?', lines: [
        { text: 'First, a question in everyday language.' },
      ] },
      { id: 'vector-answer', kind: 'focus', lines: [
        { text: 'No document uses the word "breadwinner", and it correctly answers Lifellm.', focus: 'answer' },
      ] },
      { id: 'vector-panel', kind: 'panel',
        panel: {
          title: 'Semantic (vector) search',
          bullets: [
            'Every chunk is stored as an <b>embedding</b>: a vector that captures its meaning.',
            '<b>Cosine similarity</b> puts "breadwinner passes away" close to life cover and beneficiaries, with no shared words.',
            'Keyword search has nothing to match, because the words are not in the documents.',
          ],
          evidence: [
            ['Vector search', 'a Lifellm contract ranked <b>#1</b>', 'good'],
            ['Keyword search', 'no Lifellm passage found', 'bad'],
            ['After rerank', '<b>6 of the top 8</b> are Lifellm, all found only by vector search', 'good'],
          ],
        },
        lines: [
          { text: "Here's why. Every chunk is stored as an embedding, a vector that captures its meaning.", reveal: 1 },
          { text: '"Breadwinner passes away" lands close to life insurance and beneficiaries, so vector search ranks a Lifellm contract first.', reveal: 2 },
          { text: "Keyword search found nothing useful, because the words simply aren't there.", reveal: 3 },
          { text: "That's the strength of semantic search.", reveal: 4 },
        ] },
    ],
  },
  {
    id: 'keyword', chapter: 'Where keyword search matters',
    beats: [
      { id: 'keyword-ask', kind: 'ask', fresh: true, q: 'Which client has contract number HL-2025-0124?', lines: [
        { text: 'Now the opposite: an exact contract number.' },
      ] },
      { id: 'keyword-answer', kind: 'focus', lines: [
        { text: 'It names the right client: Advantage Medical Coverage.', focus: 'answer' },
      ] },
      { id: 'keyword-panel', kind: 'panel',
        panel: {
          title: 'Keyword (full-text) search',
          bullets: [
            'Embeddings blur identifiers: every Healthllm contract looks almost the same.',
            '<b>PostgreSQL full-text search</b> matches <code>HL-2025-0124</code> exactly.',
            '<b>Hybrid search</b> runs both and merges them, so each covers the other\'s blind spot.',
          ],
          evidence: [
            ['Vector search', '#1 was the <b>wrong</b> contract (United Healthcare Alliance); the right one #3', 'bad'],
            ['Keyword search', 'the right contract ranked <b>#1</b>', 'good'],
          ],
        },
        lines: [
          { text: 'Embeddings are poor at identifiers. To vector search, all the Healthllm contracts look almost the same, and its top result was the wrong client.', reveal: 1 },
          { text: 'Postgres full-text search matches the exact number, and ranks the right contract first.', reveal: 2 },
          { text: 'Running both searches and merging them gives us the best of each.', reveal: 4 },
        ] },
    ],
  },
  {
    id: 'rewrite', chapter: 'Follow-ups: rewriting with history',
    beats: [
      { id: 'rewrite-ask1', kind: 'ask', fresh: true, q: 'What is Bizllm?', lines: [
        { text: 'Real conversations have follow-ups.' },
      ] },
      { id: 'rewrite-ask2', kind: 'ask', q: 'How much does it cost?', lines: [
        { text: '"How much does it cost?" means nothing on its own.' },
      ] },
      { id: 'rewrite-answer', kind: 'focus', lines: [
        { text: 'Yet it answers with the Bizllm pricing tiers.', focus: 'answer' },
      ] },
      { id: 'rewrite-panel', kind: 'panel',
        panel: {
          title: 'Query rewriting with history',
          bullets: [
            'The last six messages are sent with the question.',
            '<code>gpt-4.1-mini</code> rewrites it into a standalone search query.',
            'Search uses the rewritten query; the answer still sees the original question and the history.',
          ],
          evidence: [
            ['Asked', '"How much does it cost?"', ''],
            ['Search query', '"How much does Bizllm cost?" (rewritten)', 'good'],
            ['After rerank', 'Bizllm › Pricing ranked <b>#1</b>', 'good'],
          ],
        },
        lines: [
          { text: 'Before searching, the model rewrites the question into a standalone query, using the recent history.', reveal: 2 },
          { text: 'So "it" becomes Bizllm, and search finds the pricing section.', reveal: 3 },
          { text: 'Without this step, the search would have nothing to go on.', reveal: 4 },
        ] },
    ],
  },
  {
    id: 'tricky', chapter: 'Tricky questions',
    beats: [
      { id: 'maya-ask', kind: 'ask', fresh: true, q: 'What does Maya Thompson do and where is she based?', lines: [
        { text: 'Now some tricky ones. Insurellm has both a Maya and a Maxine Thompson.' },
      ] },
      { id: 'maya-panel', kind: 'panel',
        panel: {
          title: 'Look-alike names: the reranker',
          bullets: [
            'Search returns both people: Maxine Thompson ranks 2nd to 4th.',
            '<b>Cohere Rerank</b> is a cross-encoder: it reads the question and each passage together, and keeps the right person.',
          ],
          evidence: [
            ['Vector and keyword', 'Maya ranked <b>#1</b>; Maxine close behind', ''],
          ],
        },
        lines: [
          { text: 'Search returns both, but the reranker, a cross-encoder that reads the question and each passage together, keeps the right person, and the answer stays about Maya.', reveal: 3 },
        ] },
      { id: 'alex-ask', kind: 'ask', fresh: true, q: "What is Alex's job title?", lines: [
        { text: 'There are three people called Alex.' },
      ] },
      { id: 'alex-panel', kind: 'panel',
        panel: {
          title: 'Ambiguous questions',
          bullets: [
            'All three Alexes are retrieved: Thomson, Harper and Chen are all in the top 5.',
            'At most <b>two passages per document</b>, so no single profile crowds out the others.',
            'The model sees all of them, and lists each one rather than guessing.',
          ],
        },
        lines: [
          { text: 'Because we keep at most two passages per document, all three Alexes reach the model, and it lists each one instead of guessing.', reveal: 3 },
        ] },
      { id: 'stock-ask', kind: 'ask', fresh: true, q: "What is Insurellm's stock price?", lines: [
        { text: "And when the answer isn't in the documents, it says so." },
      ] },
      { id: 'stock-panel', kind: 'panel',
        panel: {
          title: 'Grounding',
          bullets: [
            'The model may answer <b>only</b> from the retrieved passages, and cites them as [n].',
            'No passage mentions a stock price, so it says it does not know.',
          ],
          evidence: [
            ['Evaluation', '<b>8 of 8</b> unanswerable questions declined (53-case test set)', 'good'],
          ],
        },
        lines: [
          { text: 'The model may answer only from the retrieved passages. In our 53-case evaluation, every unanswerable question was declined.', reveal: 3 },
        ] },
    ],
  },
  {
    id: 'ingest', chapter: 'Ingestion pipeline',
    beats: [
      { id: 'ingest', kind: 'diagram', src: 'ingestion_pipeline.svg', size: [1640, 700], lines: [
        { text: 'How do the documents get in?', region: null },
        { text: 'The knowledge base lives in Git.', region: { x: 20, y: 95, w: 250, h: 360 } },
        { text: 'A push to main runs GitHub Actions, which signs in to AWS with OIDC, so no keys are stored, and syncs only the changed files to a versioned S3 bucket.', region: { x: 20, y: 95, w: 510, h: 360 } },
        { text: 'Each file event triggers the ingestion Lambda.', region: { x: 320, y: 150, w: 1040, h: 365 } },
        { text: 'For a new or changed file, it splits the document into chunks of up to 500 tokens, adds a context header to each, and embeds only the chunks whose content changed.', region: { x: 570, y: 210, w: 580, h: 140 } },
        { text: 'It then upserts them into Aurora PostgreSQL with pgvector.', region: { x: 1150, y: 225, w: 445, h: 175 } },
        { text: 'A deleted file removes its chunks.', region: { x: 570, y: 365, w: 320, h: 130 } },
        { text: 'If a file fails twice, the event is parked in a queue, and an alarm emails me.', region: { x: 820, y: 505, w: 270, h: 130 } },
      ] },
    ],
  },
  {
    id: 'query', chapter: 'Query pipeline',
    beats: [
      { id: 'query', kind: 'diagram', src: 'query_pipeline.svg', size: [1860, 1146], lines: [
        { text: "And a question's round trip.", region: { x: 10, y: 80, w: 1840, h: 880 } },
        { text: 'The browser calls a Next.js route on Vercel, which signs the request with SigV4, so the keys never leave the server.', region: { x: 15, y: 105, w: 505, h: 215 } },
        { text: 'The Lambda Function URL invokes the chat function, and the Lambda Web Adapter hands it to a normal FastAPI app.', region: { x: 990, y: 150, w: 850, h: 370 } },
        { text: 'Inside, the pipeline runs in five steps.', region: { x: 585, y: 590, w: 1210, h: 310 } },
        { text: 'Rewrite the question.', region: { x: 595, y: 665, w: 345, h: 135 } },
        { text: 'Search by meaning and by keywords, in a single SQL query.', region: { x: 955, y: 595, w: 200, h: 300 } },
        { text: 'Merge the two lists with Reciprocal Rank Fusion: each chunk scores one over sixty plus its rank in each list, so a chunk that ranks well in both rises to the top.', region: { x: 1165, y: 665, w: 200, h: 135 } },
        { text: 'Rerank the best twenty-five with Cohere on Bedrock, and keep eight.', region: { x: 1380, y: 665, w: 195, h: 135 } },
        { text: 'Then generate the answer.', region: { x: 1590, y: 665, w: 195, h: 135 } },
        { text: "The tokens stream back through the adapter and the Function URL as they're written, so the answer appears word by word.", region: { x: 10, y: 140, w: 1840, h: 640 } },
      ] },
    ],
  },
  {
    id: 'outro', chapter: 'Thank you',
    beats: [
      { id: 'outro', kind: 'slide', slide: 'outro', lines: [
        { text: 'Thanks for watching. The live demo and the full design document are linked below.' },
      ] },
    ],
  },
];

export const BEATS = SCENES.flatMap((s) => s.beats.map((b) => ({ ...b, chapter: s.chapter })));

/** Start time of each sentence inside its beat, and the beat's narration length. `dur` = seconds per sentence. */
export function timing(dur) {
  const starts = [];
  let t = LEAD;
  for (const d of dur) {
    starts.push(t);
    t += d + GAP;
  }
  return { starts, total: t - GAP + TAIL };
}
