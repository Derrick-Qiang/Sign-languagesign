import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import { practiceFrameAt, practicePointGroups } from '../prototypes/learning/frontend/followalong-analysis.mjs';
import { alignCslPractice } from '../prototypes/learning/frontend/csl-practice-alignment.mjs';

test('review shows the sampled frame on seek and clears tracking across gaps', () => {
  const first = { time: 0.2, points: [[0.25, 0.4, 0.8]] };
  const missing = { time: 0.3, points: null };
  const last = { time: 0.8, points: [[0.5, 0.6, 0.9]] };
  const frames = [first, missing, last];
  assert.equal(practiceFrameAt(frames, 0), null);
  assert.equal(practiceFrameAt(frames, 0.22), first);
  assert.equal(practiceFrameAt(frames, 0.31), null);
  assert.equal(practiceFrameAt(frames, 0.65), null);
  assert.equal(practiceFrameAt(frames, 0.96), null);
  assert.equal(practiceFrameAt(frames, 0.81), last);
  assert.equal(practiceFrameAt(frames, 1.15, 0.45), last);
  assert.equal(practiceFrameAt(frames, 0.65, 0.45), null);
});

test('the two skeletons connect the actual model layouts and skip unknown layouts', () => {
  const slrt = practicePointGroups('coco-wholebody-slrt-63');
  assert.deepEqual(slrt.map(group => group.color), ['#ffdf70', '#74f5df', '#a7c3ff']);
  assert.ok(slrt[0].edges.some(([a, b]) => a === 57 && b === 59));
  assert.ok(slrt[1].edges.some(([a, b]) => a === 0 && b === 1));
  const holistic = practicePointGroups('mediapipe-holistic-75');
  assert.ok(holistic[0].edges.some(([a, b]) => a === 11 && b === 12));
  assert.ok(holistic[1].edges.some(([a, b]) => a === 33 && b === 34));
  assert.deepEqual(practicePointGroups('unknown'), []);
});

test('CSL review displays distinct reference slots and leaves raw observations in model order', async () => {
  const source = await readFile(new URL('../prototypes/learning/frontend/followalong.js', import.meta.url), 'utf8');
  const target = ['早', '吃', '吃', '好了'];
  const output = [{ text: '早', start: 0 }, { text: '吃', start: 0.8 }, { text: '好了', start: 1.4 }, { text: '我', start: 1.9 }];
  const markup = runInNewContext(`${source}\nrenderCslPracticeComparison(target, output, alignment);`, {
    locale: 'zh-CN', esc: String, fmtTime: () => '0:00', target, output, alignment: alignCslPractice(target, output),
  });
  assert.match(markup, /data-csl-reference-index="1"[^>]*data-match-status="ambiguous"/);
  assert.match(markup, /data-csl-reference-index="2"[^>]*data-match-status="ambiguous"/);
  assert.match(markup, /识别到 1 次「吃」/);
  assert.match(markup, /data-practice-seek="0.8"/);
  assert.match(markup, /data-match-status="extra"[^>]*data-practice-seek="1.9"|data-practice-seek="1.9"[^>]*data-match-status="extra"/);
  assert.equal((markup.match(/data-practice-seek=/g) || []).length, output.length);
});
