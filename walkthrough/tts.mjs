// Narration: one OpenAI TTS clip per sentence, cached by the text it speaks. Writes audio/<hash>.wav and
// audio/durations.json ({ beatId: [seconds per sentence] }). Key: OPENAI_API_KEY in .env (gitignored).
//
// Run: node tts.mjs

import fs from 'node:fs';
import { execFileSync } from 'node:child_process';
import ffprobe from 'ffprobe-static';
import ffmpeg from 'ffmpeg-static';
import { BEATS, spoken, clipName, TTS } from './script.mjs';

const key = process.env.OPENAI_API_KEY
  ?? fs.readFileSync('.env', 'utf8').match(/^OPENAI_API_KEY=(.+)$/m)?.[1]?.trim();
if (!key) throw new Error('OPENAI_API_KEY missing: put it in walkthrough/.env');

fs.mkdirSync('audio', { recursive: true });
const durations = {};
let made = 0;
for (const beat of BEATS) {
  durations[beat.id] = [];
  for (const line of beat.lines) {
    const raw = `audio/${clipName(line)}.raw.wav`;
    const file = `audio/${clipName(line)}.wav`;
    if (!fs.existsSync(raw)) {
      const res = await fetch('https://api.openai.com/v1/audio/speech', {
        method: 'POST',
        headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ model: TTS.model, voice: TTS.voice, input: spoken(line), instructions: TTS.style, response_format: 'wav' }),
      });
      if (!res.ok) throw new Error(`TTS failed (${res.status}): ${await res.text()}`);
      fs.writeFileSync(raw, Buffer.from(await res.arrayBuffer()));
      made++;
    }
    // A touch faster than the model's natural pace (pitch kept), resampled to 48 kHz for the video.
    execFileSync(ffmpeg, ['-y', '-v', 'error', '-i', raw, '-af', `atempo=${TTS.tempo},aresample=48000`, '-ac', '1', file]);
    const out = execFileSync(ffprobe.path, ['-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', file]).toString();
    durations[beat.id].push(+(+out).toFixed(3));
  }
  console.log(beat.id.padEnd(16), durations[beat.id].map((d) => d.toFixed(1)).join(' + '));
}
fs.writeFileSync('audio/durations.json', JSON.stringify(durations, null, 1));
const total = Object.values(durations).flat().reduce((a, b) => a + b, 0);
console.log(`${made} new clip(s); ${total.toFixed(0)} s of speech`);
