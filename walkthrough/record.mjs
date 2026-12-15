// Records the demo: the live site for the questions, stage.html for slides and diagrams. Plan: VIDEO_PLAN.md.
//
// Run: node tts.mjs first (beat lengths come from audio/durations.json), then node record.mjs.
// Writes videos/raw/*.webm and videos/timeline.json; make-video.mjs cuts and assembles them.
//
// During each beat a coloured sync strip shows at the bottom of the page (make-video cuts by it); a beat runs its
// actions for at least as long as its narration. Page loads and set-up happen in dead time and are cut out.
// The pointer moves only inside beats, so it continues exactly across every cut.

import { chromium } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { SITE, BEATS, timing } from './script.mjs';

const SIZE = { width: 1366, height: 668 };
const STAGE = pathToFileURL(path.resolve('stage.html')).href;
const DIAGRAMS = '../docs/diagrams/';
const durations = JSON.parse(fs.readFileSync('audio/durations.json', 'utf8'));
const ONLY = process.env.ONLY?.split(','); // record only some beats (for trying things out)

const hold = (ms) => new Promise((r) => setTimeout(r, ms));
const t0 = Date.now();
const now = () => (Date.now() - t0) / 1000;

// --------------------------------------------------------------------------------------- warm-up (not recorded)
// Aurora Serverless can take ~20 s to wake up: never on camera.
const browser = await chromium.launch({ channel: 'chrome' });
{
  const warm = await browser.newPage({ viewport: SIZE });
  await warm.goto(SITE, { waitUntil: 'networkidle' });
  const s = Date.now();
  await warm.locator('textarea').fill('Who is the CEO of Insurellm?');
  const was = await answerState(warm);
  await warm.getByRole('button', { name: 'Send' }).click();
  await answerDone(warm, was, 90_000);
  console.log(`warm-up answered in ${((Date.now() - s) / 1000).toFixed(1)} s`);
  await warm.close();
}

function answerState(p) {
  return p.evaluate(() => ({
    n: document.querySelectorAll('.rcu-bubble-assistant').length,
    copies: [...document.querySelectorAll('button, a, span, div')].filter((e) => e.children.length === 0 && e.textContent.trim() === 'Copy').length,
  }));
}
/** Resolves when a new answer (after state `was`) has finished streaming: a new Copy link shows and the text is stable. */
async function answerDone(p, was, timeout = 60_000) {
  const end = Date.now() + timeout;
  let last = -1;
  let stable = 0;
  while (Date.now() < end) {
    const s = await p.evaluate(() => {
      const md = [...document.querySelectorAll('.rcu-bubble-assistant > .rcu-md')];
      const copies = [...document.querySelectorAll('button, a, span, div')].filter((e) => e.children.length === 0 && e.textContent.trim() === 'Copy').length;
      return { n: md.length, len: md.at(-1)?.innerText.length ?? 0, copies };
    });
    if (s.n > was.n && s.copies > was.copies) {
      stable = s.len === last ? stable + 1 : 0;
      if (stable >= 2) return;
    }
    last = s.len;
    await hold(300);
  }
  throw new Error(`the answer did not finish within ${timeout / 1000} s`);
}

// --------------------------------------------------------------------------------------- recording page
function pointer() {
  const install = () => {
    if (document.getElementById('__wt_cursor')) return;
    const c = document.createElement('div');
    c.id = '__wt_cursor';
    c.innerHTML = '<svg width="30" height="30" viewBox="0 0 24 24"><path d="M4 2l6.5 18 2.6-7.4L20.5 10z" fill="#0f172a" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    Object.assign(c.style, {
      position: 'fixed', left: '-100px', top: '-100px', zIndex: 2147483647, pointerEvents: 'none',
      transform: 'translate(-4px,-2px)', transition: 'transform 120ms', filter: 'drop-shadow(0 1px 3px rgba(0,0,0,.45))',
    });
    document.documentElement.appendChild(c);
    addEventListener('mousemove', (e) => { c.style.left = `${e.clientX}px`; c.style.top = `${e.clientY}px`; }, true);
    addEventListener('mousedown', (e) => {
      c.style.transform = 'translate(-4px,-2px) scale(0.82)';
      for (const [delay, size] of [[0, 54], [130, 34]]) {
        const r = document.createElement('div');
        Object.assign(r.style, {
          position: 'fixed', left: `${e.clientX - size / 2}px`, top: `${e.clientY - size / 2}px`,
          width: `${size}px`, height: `${size}px`, borderRadius: '50%', zIndex: 2147483646, pointerEvents: 'none',
          border: '4px solid #f97316', background: 'rgba(249,115,22,.22)', boxSizing: 'border-box',
        });
        document.documentElement.appendChild(r);
        r.animate([{ transform: 'scale(.3)', opacity: 1 }, { transform: 'scale(1.5)', opacity: 0 }],
          { duration: 750, delay, easing: 'ease-out', fill: 'both' }).onfinish = () => r.remove();
      }
    }, true);
    addEventListener('mouseup', () => { c.style.transform = 'translate(-4px,-2px)'; }, true);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', install);
  else install();
}

fs.rmSync('videos/raw', { recursive: true, force: true });
fs.mkdirSync('videos/raw', { recursive: true });
const ctx = await browser.newContext({ viewport: SIZE, deviceScaleFactor: 1, locale: 'en-GB', recordVideo: { dir: 'videos/raw', size: SIZE } });
await ctx.addInitScript(pointer);
const page = await ctx.newPage();
let where = null; // 'app' | 'stage'
let ptr = { x: 900, y: 420 };

async function go(target) {
  if (where === target) return;
  await page.goto(target === 'app' ? SITE : STAGE, { waitUntil: 'networkidle' });
  if (target === 'app') {
    await page.locator('textarea').waitFor();
    await page.evaluate(installOverlays);
  }
  await page.mouse.move(ptr.x + 1, ptr.y);
  await page.mouse.move(ptr.x, ptr.y);
  await sync('dead');
  await hold(600);
  where = target;
}

/** Sync strip: the bottom 8 px of the page, magenta in dead time and green or blue (alternating) during a beat.
 * make-video cuts each beat out by its colour, then crops the strip away. A brief flash is not enough: headless
 * Chrome's screencast can skip frames for a moment, and the flash then never reaches the recording. */
const SYNC = { dead: '#ff00ff', 0: '#00ff00', 1: '#0000ff' };
async function sync(state) {
  await page.evaluate((c) => {
    let el = document.getElementById('__wt_sync');
    if (!el) {
      el = document.createElement('div');
      el.id = '__wt_sync';
      Object.assign(el.style, { position: 'fixed', left: '0', right: '0', bottom: '0', height: '8px', zIndex: 2147483647, pointerEvents: 'none' });
      document.documentElement.appendChild(el);
    }
    el.style.background = c;
  }, SYNC[state]);
}

// --------------------------------------------------------------------------------------- pointer
const ease = (t) => (t < 0.5 ? 2 * t * t : 1 - ((-2 * t + 2) ** 2) / 2);
async function glide(x, y, ms) {
  const from = { ...ptr };
  const dist = Math.hypot(x - from.x, y - from.y);
  const dur = ms ?? Math.min(1000, Math.max(350, dist * 1.1));
  const start = Date.now();
  for (;;) {
    const t = Math.min(1, (Date.now() - start) / dur);
    const e = ease(t);
    ptr = { x: from.x + (x - from.x) * e, y: from.y + (y - from.y) * e };
    await page.mouse.move(ptr.x, ptr.y);
    if (t >= 1) return;
    await hold(16);
  }
}
async function clickAt(x, y) {
  await glide(x, y);
  await hold(120);
  await page.mouse.down();
  await hold(90);
  await page.mouse.up();
}
async function clickOn(locator) {
  const b = await locator.boundingBox();
  await clickAt(b.x + b.width / 2, b.y + b.height / 2);
}

// --------------------------------------------------------------------------------------- overlays in the app page
function installOverlays() {
  if (document.getElementById('__ov_style')) return;
  const st = document.createElement('style');
  st.id = '__ov_style';
  st.textContent = `
    #__hl { position: fixed; z-index: 2147483000; pointer-events: none; border: 3px solid #f97316; border-radius: 14px; opacity: 0;
      box-shadow: 0 0 0 6px rgba(249,115,22,.18); transition: opacity .45s ease, left .7s cubic-bezier(.45,0,.25,1), top .7s cubic-bezier(.45,0,.25,1), width .7s cubic-bezier(.45,0,.25,1), height .7s cubic-bezier(.45,0,.25,1); }
    #__hl.on { opacity: 1; }
    #__dim { position: fixed; inset: 0; z-index: 2147483100; background: rgba(8,20,39,.58); opacity: 0; transition: opacity .5s ease; backdrop-filter: grayscale(.6) blur(1.2px); }
    #__dim.on { opacity: 1; }
    #__dim .chip { position: absolute; left: 28px; top: 24px; color: #fff; font: 600 14px/1 "Segoe UI", Arial, sans-serif; letter-spacing: .12em;
      background: rgba(255,255,255,.12); border: 1px solid rgba(255,255,255,.28); padding: 9px 14px; border-radius: 999px; }
    #__panel { position: fixed; z-index: 2147483200; top: 50%; right: 22px; width: 590px; max-height: 624px; background: #fff; border-radius: 18px;
      box-shadow: 0 24px 60px rgba(0,0,0,.35); border-left: 7px solid #f97316; padding: 30px 34px; font-family: "Segoe UI", Arial, sans-serif; color: #0f172a;
      transform: translate(115%, -50%); transition: transform .6s cubic-bezier(.2,.8,.2,1); }
    #__panel.on { transform: translate(0, -50%); }
    #__panel .k { color: #ea580c; font-weight: 700; font-size: 13px; letter-spacing: .2em; margin-bottom: 10px; }
    #__panel h2 { margin: 0 0 22px; font-size: 29px; line-height: 1.15; color: #0b1b33; }
    #__panel ol { list-style: none; margin: 0; padding: 0; }
    #__panel li { display: flex; gap: 14px; margin: 0 0 16px; font-size: 18px; line-height: 1.42; }
    #__panel li i { flex: none; width: 28px; height: 28px; border-radius: 50%; background: #0b1b33; color: #fff; font: 700 14px/28px "Segoe UI", Arial; text-align: center; font-style: normal; margin-top: 1px; }
    #__panel code { font-family: Consolas, monospace; background: #fff1e6; color: #9a3412; padding: 1px 6px; border-radius: 5px; font-size: .92em; }
    #__panel .ev { margin-top: 8px; border: 1px solid #e2e8f0; border-radius: 12px; overflow: hidden; }
    #__panel .ev .h { background: #f1f5f9; font-size: 12px; font-weight: 700; letter-spacing: .14em; color: #475569; padding: 9px 14px; }
    #__panel .ev .r { display: flex; gap: 12px; padding: 10px 14px; border-top: 1px solid #e2e8f0; font-size: 16px; line-height: 1.35; align-items: baseline; }
    #__panel .ev .r span:first-child { flex: none; width: 140px; color: #64748b; font-weight: 600; }
    #__panel .ev .r.good span:last-child::before { content: "✓ "; color: #059669; font-weight: 700; }
    #__panel .ev .r.bad span:last-child::before { content: "✗ "; color: #dc2626; font-weight: 700; }
    #__panel .item { opacity: 0; transform: translateY(10px); transition: opacity .5s ease, transform .5s ease; }
    #__panel .item.on { opacity: 1; transform: none; }`;
  document.head.appendChild(st);
  const hl = document.createElement('div');
  hl.id = '__hl';
  document.body.appendChild(hl);
}

async function highlight(r) {
  await page.evaluate((r) => {
    const hl = document.getElementById('__hl');
    if (!r) { hl.classList.remove('on'); return; }
    const first = !hl.classList.contains('on');
    if (first) hl.style.transition = 'opacity .45s ease';
    Object.assign(hl.style, { left: `${r.x - 6}px`, top: `${r.y - 6}px`, width: `${r.w + 12}px`, height: `${r.h + 12}px` });
    hl.getBoundingClientRect();
    if (first) hl.style.transition = '';
    hl.classList.add('on');
  }, r);
}

/** The newest answer's bubble, clipped to the visible part of the chat. */
async function answerRect() {
  return page.evaluate(() => {
    const b = [...document.querySelectorAll('.rcu-bubble-assistant')].at(-1).getBoundingClientRect();
    const top = Math.max(b.top, 170);
    const bottom = Math.min(b.bottom, 555);
    return { x: b.left, y: top, w: b.width, h: Math.max(40, bottom - top) };
  });
}

async function openPanel(p) {
  await page.evaluate((p) => {
    document.getElementById('__hl')?.classList.remove('on');
    const dim = document.createElement('div');
    dim.id = '__dim';
    dim.innerHTML = '<div class="chip">❚❚ PAUSED · HOW RAG GOT IT RIGHT</div>';
    const panel = document.createElement('div');
    panel.id = '__panel';
    const items = p.bullets.map((b, i) => `<li class="item"><i>${i + 1}</i><span>${b}</span></li>`).join('');
    const ev = p.evidence?.length
      ? `<div class="ev item"><div class="h">EVIDENCE FROM THE LIVE SYSTEM</div>${p.evidence.map(([a, b, c]) => `<div class="r ${c}"><span>${a}</span><span>${b}</span></div>`).join('')}</div>`
      : '';
    panel.innerHTML = `<div class="k">HOW RAG GOT IT RIGHT</div><h2>${p.title}</h2><ol>${items}</ol>${ev}`;
    document.body.append(dim, panel);
    dim.getBoundingClientRect();
    dim.classList.add('on');
    panel.classList.add('on');
  }, p);
}
const reveal = (k) => page.evaluate((k) => {
  [...document.querySelectorAll('#__panel .item')].slice(0, k).forEach((e) => e.classList.add('on'));
}, k);
async function closePanel() {
  await page.evaluate(() => {
    document.getElementById('__dim')?.classList.remove('on');
    document.getElementById('__panel')?.classList.remove('on');
  });
  await hold(650);
  await page.evaluate(() => { document.getElementById('__dim')?.remove(); document.getElementById('__panel')?.remove(); });
}

// --------------------------------------------------------------------------------------- beats
/** Run `steps` = [[atSeconds, fn]] on the beat clock, then wait until the beat's narration has finished. */
async function onClock(start, steps, total) {
  for (const [at, fn] of steps) {
    const wait = start + at - now();
    if (wait > 0) await hold(wait * 1000);
    await fn();
  }
  const left = start + total - now();
  if (left > 0) await hold(left * 1000);
}

const timeline = [];
const log = {};

async function prepare(beat) {
  if (beat.kind === 'slide') {
    await go('stage');
    await page.evaluate((k) => window.stage.slide(k), beat.slide);
  } else if (beat.kind === 'diagram') {
    await go('stage');
    await page.evaluate(({ src, size }) => window.stage.diagram(src, size[0], size[1]), { src: DIAGRAMS + beat.src, size: beat.size });
    await hold(400);
  } else {
    await go('app');
  }
}

async function run(beat, start) {
  const { starts, total } = timing(durations[beat.id]);
  const lines = beat.lines.map((l, i) => ({ ...l, at: starts[i] }));
  switch (beat.kind) {
    case 'slide':
      await page.evaluate(() => window.stage.go());
      return onClock(start, [], total);

    case 'diagram':
      return onClock(start, lines.map((l) => [l.at, () => page.evaluate((r) => window.stage.focus(r), l.region)]), total + 0.4);

    case 'focus': {
      const steps = lines.map((l) => [l.at, async () => {
        const r = l.focus === 'answer' ? await answerRect() : l.focus;
        await highlight(r);
        await glide(Math.min(r.x + r.w + 26, 1330), r.y + Math.min(r.h / 2, 60));
      }]);
      await onClock(start, steps, total);
      await highlight(null);
      return hold(450);
    }

    case 'ask': {
      if (beat.fresh) {
        await clickOn(page.getByRole('button', { name: 'New chat' }));
        await hold(700);
      }
      const box = page.locator('textarea');
      await clickOn(box);
      await hold(250);
      await page.keyboard.type(beat.q, { delay: 42 });
      await hold(350);
      const before = await answerState(page);
      await clickOn(page.getByRole('button', { name: 'Send' }));
      const asked = Date.now();
      await glide(1000, 470);
      await answerDone(page, before);
      log[beat.id] = { q: beat.q, seconds: (Date.now() - asked) / 1000, answer: await page.evaluate(() => [...document.querySelectorAll('.rcu-bubble-assistant > .rcu-md')].at(-1).innerText) };
      await hold(900);
      return onClock(start, [], total);
    }

    case 'panel': {
      await openPanel(beat.panel);
      await glide(560, 610, 700); // off the panel, into the dimmed page
      let shown = 0;
      const steps = lines.map((l) => [l.at + 0.2, async () => {
        // Several items at once are staggered so they still appear one by one.
        while (shown < l.reveal) { await reveal(++shown); if (shown < l.reveal) await hold(450); }
      }]);
      await onClock(start, steps, total);
      return closePanel();
    }
    default:
      throw new Error(`unknown beat kind ${beat.kind}`);
  }
}

let n = 0;
for (const beat of BEATS) {
  if (ONLY && !ONLY.includes(beat.id) && !ONLY.includes(beat.kind)) continue;
  await prepare(beat);
  await sync('dead');
  await hold(500);
  await sync(n++ % 2);
  const start = now();
  await run(beat, start);
  const end = now();
  await sync('dead');
  await hold(500);
  timeline.push({ id: beat.id, start, end });
  console.log(`${beat.id.padEnd(16)} ${(end - start).toFixed(1).padStart(5)} s` + (log[beat.id] ? `   answered in ${log[beat.id].seconds.toFixed(1)} s` : ''));
}

await hold(500);
const video = await page.video().path();
await ctx.close();
await browser.close();
fs.writeFileSync('videos/timeline.json', JSON.stringify({ video, beats: timeline, answers: log }, null, 1));
for (const [id, a] of Object.entries(log)) console.log(`\n--- ${id}: ${a.q}\n${a.answer}`);
