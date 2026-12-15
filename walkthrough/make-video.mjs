// Assembles the demo video: cuts each beat out of the recording by its sync strip, holds the last frame while the
// narration is still running, adds the voice and a subtitle band (chapter + current sentence) under the picture.
//
// Run: node make-video.mjs   (after tts.mjs and record.mjs)  ->  output/Insurellm_RAG_Demo.mp4 (1366x768)

import fs from 'node:fs';
import { execFileSync, spawnSync } from 'node:child_process';
import ffmpeg from 'ffmpeg-static';
import { chromium } from 'playwright';
import { BEATS, timing, clipName } from './script.mjs';

const W = 1366;
const H = 660; // picture height kept: the 668 px recording minus the 8 px sync strip
const STRIP = 6; // rows of the strip that are measured (inside its 8 px)
const BAND = 768 - H;
const FPS = 30;
const OUT = 'output/Insurellm_RAG_Demo.mp4';

const { video, beats: recorded } = JSON.parse(fs.readFileSync('videos/timeline.json', 'utf8'));
const durations = JSON.parse(fs.readFileSync('audio/durations.json', 'utf8'));
fs.rmSync('output/work', { recursive: true, force: true });
fs.mkdirSync('output/work/band', { recursive: true });

// --------------------------------------------------------------------------------------- 1. find the beats
// The sync strip (bottom 8 px) is green or blue during a beat, alternating, and magenta in between.
function beatRuns(file) {
  const r = spawnSync(ffmpeg, ['-hide_banner', '-i', file, '-vf', `crop=${W}:${STRIP}:0:${H}+2,scale=64:2,signalstats,metadata=print:file=-`, '-an', '-f', 'null', '-'], { maxBuffer: 1 << 28 });
  const frames = [];
  let cur = null;
  for (const line of r.stdout.toString().split(/\r?\n/)) {
    const m = line.match(/pts_time:([\d.]+)/);
    if (m) { cur = { t: +m[1] }; frames.push(cur); continue; }
    const k = line.match(/lavfi\.signalstats\.(YAVG|UAVG|VAVG)=([\d.]+)/);
    if (k && cur) cur[k[1]] = +k[2];
  }
  const colour = (f) => (f.UAVG < 90 && f.VAVG < 90 ? 0 : f.UAVG > 200 && f.VAVG < 150 ? 1 : null);
  const runs = [];
  frames.forEach((f, i) => {
    const c = colour(f);
    const prev = runs.at(-1);
    const next = frames[i + 1]?.t ?? f.t + 0.04;
    if (c === null) return;
    if (prev && prev.c === c && prev.open) prev.end = next;
    else runs.push({ c, start: f.t, end: next, open: true });
    // a non-beat frame closes the run
    if (colour(frames[i + 1] ?? {}) !== c) runs.at(-1).open = false;
  });
  return runs.filter((r) => r.end - r.start > 0.5);
}
const runs = beatRuns(video);
if (runs.length !== recorded.length) throw new Error(`found ${runs.length} beats in the recording, expected ${recorded.length}`);
console.log(`${runs.length} beats found in the recording`);

// --------------------------------------------------------------------------------------- 2. subtitle band images
const browser = await chromium.launch({ channel: 'chrome' });
const page = await browser.newPage({ viewport: { width: W, height: BAND } });
async function band(chapter, text, file) {
  await page.setContent(`<html><body style="margin:0;width:${W}px;height:${BAND}px;background:#0b1b33;border-top:3px solid #f97316;box-sizing:border-box;
    display:flex;align-items:center;gap:22px;padding:0 34px;font-family:'Segoe UI',Arial,sans-serif;overflow:hidden">
    <div style="flex:none;background:#f97316;color:#fff;font-weight:700;font-size:13px;letter-spacing:.14em;padding:8px 14px;border-radius:999px;text-transform:uppercase">${chapter}</div>
    <div id="t" style="color:#f1f5f9;font-size:22px;line-height:1.32">${text}</div></body></html>`);
  // Shrink long sentences until they fit in two lines.
  await page.evaluate((h) => {
    const t = document.getElementById('t');
    for (let s = 22; s > 15 && t.scrollHeight > h - 22; s--) t.style.fontSize = `${s}px`;
  }, BAND);
  await page.screenshot({ path: file });
}

// --------------------------------------------------------------------------------------- 3. one clip per beat
const run = (args) => execFileSync(ffmpeg, ['-hide_banner', '-v', 'error', '-y', ...args], { stdio: 'inherit' });
const parts = [];
let clock = 0;
for (const [i, rec] of recorded.entries()) {
  const beat = BEATS.find((b) => b.id === rec.id);
  const { starts, total } = timing(durations[beat.id]);
  const from = runs[i].start;
  const got = runs[i].end - runs[i].start;
  // The recording's clock runs a few % off real time; retime the clip to the real length, so actions stay on the voice.
  const len = rec.end - rec.start;
  const T = Math.max(len, total);

  const inputs = ['-ss', from.toFixed(3), '-t', got.toFixed(3), '-i', video];
  const filters = [`[0:v]crop=${W}:${H}:0:0,setpts=(PTS-STARTPTS)*${(len / got).toFixed(5)},fps=${FPS},tpad=stop_mode=clone:stop_duration=${(T - len + 0.5).toFixed(3)},trim=duration=${T.toFixed(3)}[pic]`];
  // Band: sentence k from its start (the first from 0) until the next one starts.
  const bands = [];
  for (const [k, line] of beat.lines.entries()) {
    const file = `output/work/band/${beat.id}-${k}.png`;
    await band(beat.chapter, line.text, file);
    const a = k === 0 ? 0 : starts[k];
    const b = k === beat.lines.length - 1 ? T : starts[k + 1];
    inputs.push('-loop', '1', '-framerate', String(FPS), '-t', (b - a).toFixed(3), '-i', file);
    bands.push(`[${bands.length + 1}:v]setsar=1[b${k}]`);
  }
  filters.push(...bands, `${beat.lines.map((_, k) => `[b${k}]`).join('')}concat=n=${beat.lines.length}:v=1:a=0,trim=duration=${T.toFixed(3)}[band]`, '[pic][band]vstack[v]');
  // Voice: each sentence placed at its start time.
  const first = beat.lines.length + 1;
  beat.lines.forEach((line, k) => {
    inputs.push('-i', `audio/${clipName(line)}.wav`);
    filters.push(`[${first + k}:a]adelay=${Math.round(starts[k] * 1000)}:all=1[a${k}]`);
  });
  filters.push(`${beat.lines.map((_, k) => `[a${k}]`).join('')}amix=inputs=${beat.lines.length}:normalize=0,apad,atrim=duration=${T.toFixed(3)}[a]`);

  const out = `output/work/${String(i).padStart(2, '0')}-${beat.id}.mp4`;
  run([...inputs, '-filter_complex', filters.join(';'), '-map', '[v]', '-map', '[a]', '-r', String(FPS),
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k', '-ar', '48000', '-ac', '2', out]);
  parts.push(out);
  console.log(`${beat.id.padEnd(16)} at ${fmt(clock)}  ${T.toFixed(1).padStart(5)} s  (recorded ${len.toFixed(1)}, in video ${got.toFixed(1)}, voice ${total.toFixed(1)})`);
  clock += T;
}
await browser.close();

// --------------------------------------------------------------------------------------- 4. join + contact sheet
fs.writeFileSync('output/work/list.txt', parts.map((p) => `file '${p.replace('output/work/', '')}'`).join('\n'));
run(['-f', 'concat', '-safe', '0', '-i', 'output/work/list.txt', '-c', 'copy', '-movflags', '+faststart', OUT]);
run(['-i', OUT, '-vf', `fps=1/8,scale=341:192,tile=4x${Math.ceil(clock / 8 / 4)}`, '-frames:v', '1', 'output/contact.png']);
console.log(`\n${OUT}  ${fmt(clock)}`);

function fmt(s) { return `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`; }
