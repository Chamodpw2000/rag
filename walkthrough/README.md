# Demo video

This folder records the narrated demo video of the live assistant, https://rag-smoky-nine.vercel.app/. The storyboard and narration are in [VIDEO_PLAN.md](VIDEO_PLAN.md).

## Run

```
npm install
echo OPENAI_API_KEY=sk-... > .env      # used only for the voice; .env is gitignored
npm run all                            # tts -> record -> video
```

You can also run the three steps one at a time:

| Step | What it does | Writes |
|---|---|---|
| `node tts.mjs` | Generates one OpenAI `gpt-4o-mini-tts` clip per sentence. Clips are cached, so only changed sentences cost anything. | `audio/*.wav`, `audio/durations.json` |
| `node record.mjs` | Plays the demo in headless Chrome: it asks the live site the questions, then shows the slides and diagrams from `stage.html`. It sends one warm-up question first, so the database cold start is never filmed. | `videos/raw/*.webm`, `videos/timeline.json` (beat times and every answer) |
| `node make-video.mjs` | Cuts each beat at its sync flash, holds the last frame while the voice finishes, then adds the voice and the subtitle band. | `output/Insurellm_RAG_Demo.mp4`, `output/contact.png` |

To try out part of the video, set `ONLY`, for example `ONLY=app,ingest node record.mjs`.

## How it fits together

- **Narration and scenes** live in [script.mjs](script.mjs).
  - Each beat has its own narration lines, and the length of the narration sets the beat's length.
  - `SAY` fixes the pronunciation of product names, the contract number and abbreviations.
- **Sync flashes.** Every beat starts with a magenta flash in dead time.
  - Playwright's recording drifts against the clock by about 1 s per minute.
  - `make-video.mjs` therefore re-syncs at every flash.
- **Live answers can change from run to run.** After recording, read the answers in `videos/timeline.json` and check that they match the narration before you publish.
