import assert from 'node:assert/strict';
import test from 'node:test';

const transport = import('../prototypes/learning/frontend/csl-practice-live.mjs');
const tick = () => new Promise(resolve => setImmediate(resolve));
const near = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-6, `${actual} ≠ ${expected}`);

async function harness(t, { health = { ready: true }, nativeFrames = false, dimensions = [640, 360] } = {}) {
  const { CslPracticeLive } = await transport;
  const [videoWidth, videoHeight] = dimensions;
  const video = { videoWidth, videoHeight, currentTime: 0, readyState: 4 };
  const requests = [], sent = [], updates = [], draws = [], timers = new Map();
  let clock = 0, raf, pending, socket, nextTimer = 0, sequence = 0, nativeCallback;
  if (nativeFrames) {
    video.requestVideoFrameCallback = callback => { nativeCallback = callback; return 1; };
    video.cancelVideoFrameCallback = () => { nativeCallback = null; };
  }
  const session = 'practice-session';
  const canvas = { width: 0, height: 0, getContext: () => ({ fillRect() {}, drawImage: (...args) => draws.push(args) }),
    toBlob: callback => { pending = callback; } };
  const live = new CslPracticeLive({ video, url: 'ws://test/local/practice/csl/live', onUpdate: update => updates.push(update),
    fetcher: async (path, options) => { requests.push([path, options]); return { ok: true, json: async () => health }; },
    makeSocket: () => {
      socket = { readyState: 1, bufferedAmount: 0, send: data => sent.push(JSON.parse(data)), close() { this.readyState = 3; } };
      return socket;
    },
    setTimer: callback => { timers.set(++nextTimer, callback); return nextTimer; }, clearTimer: id => timers.delete(id),
    captureOptions: { now: () => clock, makeCanvas: () => canvas, requestFrame: callback => { raf = callback; return 1; },
      cancelFrame: () => { raf = null; }, setTimer: () => 1, clearTimer() {}, encodeBlob: async () => 'image' } });
  t.after(() => live.close());
  function emit(type, details = {}, overrides = {}) {
    const start = sent.find(event => event.type === 'start');
    socket.onmessage({ data: JSON.stringify({ protocol: 'csl-realtime-v1', type, sequence: sequence++,
      source_epoch: start.source_epoch, session_id: session, ...details, ...overrides }) });
  }
  async function connect() {
    const opening = live.start();
    await tick();
    socket.onopen();
    emit('ready', { capabilities: { sentence_translation: false, idle_gating: true, slrt_model_id: 'lesson-model' } });
    assert.equal(await opening, true);
  }
  async function capture(mediaTime, wall, deliver = true) {
    video.currentTime = mediaTime; clock = wall; raf?.();
    if (deliver) { const callback = pending; pending = null; callback?.(new Blob(['frame'])); await tick(); }
  }
  function deliver() { const callback = pending; pending = null; callback?.(new Blob(['frame'])); }
  const pose = (frame, points = Array.from({ length: 63 }, () => [.25, .5, .9])) =>
    emit('pose', { frame_index: frame.index, time: frame.timestamp, points });
  const frame = () => sent.filter(event => event.type === 'frame').at(-1);
  function present(mediaTime, count, now) { nativeCallback(now, { mediaTime, presentedFrames: count }); }
  return { live, video, requests, sent, updates, draws, timers, connect, capture, deliver, emit, pose, frame, present };
}

test('availability preserves a busy model without starting a websocket or POSTing a clip', async t => {
  const h = await harness(t, { health: { ready: true, busy: true } });
  assert.equal(await h.live.start(), false);
  assert.equal(h.updates.at(-1).status, 'busy');
  assert.deepEqual(h.requests.map(([path, config]) => [path, config.method ?? 'GET']), [['/v3/realtime', 'GET']]);
  assert.deepEqual(h.sent, []);
});

test('one session sends real preroll and records only fresh media frames', async t => {
  const h = await harness(t);
  await h.connect();
  assert.equal(h.updates.at(-1).status, 'ready');
  assert.equal(h.sent.find(event => event.type === 'start').fps, 16);
  assert.equal(h.live.capture.fps, 16);
  await h.capture(0, 0);
  const initial = h.frame();
  assert.equal(initial.index, 0);
  assert.deepEqual(h.draws[0].slice(1), [140, 0, 360, 360, 0, 0, 512, 512]);
  await h.capture(0, 500);
  assert.equal(h.sent.filter(event => event.type === 'frame').length, 1);
  assert.equal(h.live.begin(.08), true);
  await h.capture(.1, 535);
  const recorded = h.frame();
  assert.equal(recorded.index, 1);
  near(recorded.timestamp, .1);
  assert.equal(Object.hasOwn(recorded, 'mediaTime'), false);
  assert.equal(h.updates.at(-1).framesSent, 1);
});

test('publishes accepted automatic word endings on the original camera clock', async t => {
  const h = await harness(t);
  h.video.currentTime = 10;
  await h.connect();
  await h.capture(10, 0);
  h.live.begin(10.1);
  await h.capture(10.2, 200);
  const first = h.frame();
  await h.capture(10.5, 500);
  const last = h.frame();
  const segment = { reason: 'pause', frame_start: first.index, frame_end: last.index, utterance_id: 0,
    interrupted: false, glosses: ['名字'], word_evidence: [{ gloss: '名字', time_range: [.2, .4] }] };
  h.emit('word', { utterance_id: 0, event_id: 1, status: 'final', gloss: '名字', time_range: [.2, .4] });
  assert.equal(h.updates.at(-1).segmentEnd, undefined);
  h.emit('word_segment', segment);
  assert.deepEqual(h.updates.at(-1).segmentEnd, { time: 10.5, glosses: ['名字'] });

  h.emit('word', { utterance_id: 1, event_id: 2, status: 'partial', gloss: '什么', time_range: [.45, .5] });
  assert.equal(h.updates.at(-1).segmentEnd, undefined);
  h.emit('word_segment', segment);
  assert.equal(h.updates.at(-1).segmentEnd, undefined);

  h.emit('word_segment', { ...segment, utterance_id: 1, reason: 'word_pause' });
  assert.deepEqual(h.updates.at(-1).segmentEnd, { time: 10.5, glosses: ['名字'] });
  h.emit('input_recovered', { reason: 'input_discontinuity' });
  assert.equal(h.updates.at(-1).segmentEnd, undefined);
});

test('EOF, interrupted, stale, and inconsistent word segments cannot shorten rest', async t => {
  const h = await harness(t);
  await h.connect();
  await h.capture(0, 0);
  const preroll = h.frame();
  h.live.begin(.08);
  await h.capture(.2, 200);
  const last = h.frame();
  const base = { reason: 'pause', frame_start: preroll.index, frame_end: last.index, interrupted: false,
    glosses: ['名字'], word_evidence: [{ gloss: '名字', time_range: [.1, .15] }] };
  for (const [utterance_id, change] of [
    { reason: 'natural_eof' }, { interrupted: true }, { frame_end: preroll.index },
    { frame_end: 20 }, { word_evidence: [{ gloss: '你', time_range: [.1, .15] }] },
    { word_evidence: [{ gloss: '名字', time_range: [0, .14] }] },
  ].entries()) {
    h.emit('word_segment', { ...base, utterance_id, ...change });
    assert.equal(h.updates.at(-1).segmentEnd, undefined, JSON.stringify(change));
  }
});

test('presented native media time wins over an advancing element time when no new picture arrived', async t => {
  const h = await harness(t, { nativeFrames: true });
  await h.connect();
  await h.capture(.08, 80);
  assert.equal(h.frame(), undefined);
  h.present(.06, 1, 95);
  await h.capture(.1, 100);
  assert.equal(h.frame().timestamp, 0);
  await h.capture(.3, 300);
  assert.equal(h.sent.filter(event => event.type === 'frame').length, 1);
  h.present(.16, 2, 310);
  await h.capture(.32, 320);
  near(h.frame().timestamp, .1);
});

test('finish drains the last JPEG and keeps model evidence aligned to the recording', async t => {
  const h = await harness(t);
  h.video.currentTime = 10;
  await h.connect();
  await h.capture(10, 0);
  const preroll = h.frame();
  h.pose(preroll);
  h.emit('utterance_reset', { frame_index: preroll.index, reason: 'pose_quality' });
  h.emit('word_segment', { utterance_id: 0, frame_start: 0, frame_end: 0, glosses: ['录前'], interrupted: true,
    word_evidence: [{ gloss: '录前', time_range: [0, .02], score: .8, candidates: [] }] });
  assert.equal(h.live.begin(10.1), true);
  await h.capture(10.15, 160);
  const recorded = h.frame();
  h.pose(recorded);
  h.emit('word', { utterance_id: 1, event_id: 'a', status: 'partial', gloss: '你好', time_range: [.13, .15] });
  assert.deepEqual(h.updates.at(-1).words.map(word => word.text), ['你好']);
  await h.capture(10.25, 250, false);
  const finishing = h.live.finish(10.3);
  assert.equal(h.sent.at(-1).type, 'frame');
  h.deliver(); await tick();
  const final = h.frame();
  assert.equal(h.sent.at(-1).type, 'finish');
  near(final.timestamp, .25);
  h.pose(final, null);
  h.emit('word_segment', { utterance_id: 1, frame_start: recorded.index, frame_end: final.index,
    glosses: ['你好'], interrupted: false, word_evidence: [{ gloss: '你好', time_range: [.13, .29],
      score: .81, candidates: [{ gloss: '你好', probability: .81 }, { gloss: '好', probability: .09 }] }] });
  h.emit('summary', { frames_processed: 3, windows_processed: 5 });
  h.emit('finished');
  const result = await finishing;
  assert.equal(result.status, 'recognized');
  assert.equal(result.model_id, 'lesson-model');
  assert.equal(result.interrupted, false);
  assert.equal(result.frames_analyzed, 2);
  assert.deepEqual(result.words.map(word => ({ text: word.text, score: word.score, candidates: word.candidates })),
    [{ text: '你好', score: .81, candidates: [{ text: '你好', score: .81 }, { text: '好', score: .09 }] }]);
  near(result.words[0].start, .03);
  near(result.words[0].end, .19);
  assert.equal(result.pose.frames.length, 2);
  near(result.pose.frames[0].time, .05);
  assert.deepEqual(result.pose.frames[0].points[0], [.359375, .5, .9]);
  assert.equal(result.pose.frames[1].points, null);
});

test('portrait camera frames use a centered source square and pose stays aligned to the original portrait recording', async t => {
  const h = await harness(t, { dimensions: [360, 640] });
  await h.connect();
  h.live.begin(0);
  await h.capture(0, 0);
  assert.deepEqual(h.draws[0].slice(1), [0, 140, 360, 360, 0, 0, 512, 512]);
  h.pose(h.frame(), Array.from({ length: 63 }, () => [.5, .25, .9]));
  const finishing = h.live.finish(.1);
  await tick();
  h.emit('summary', { frames_processed: 1, windows_processed: 0 });
  h.emit('finished');
  const result = await finishing;
  assert.deepEqual(result.pose.frames[0].points[0], [.5, .359375, .9]);
});

test('a real utterance reset in a second take is recorded after discarding its provisional predecessor', async t => {
  const h = await harness(t);
  await h.connect();
  await h.capture(0, 0);
  h.live.begin(.05);
  await h.capture(.1, 100);
  h.emit('utterance_reset', { frame_index: h.frame().index, reason: 'pose_quality' });
  h.live.discard();
  assert.equal(h.updates.at(-1).status, 'ready');
  h.live.begin(.15);
  await h.capture(.2, 200);
  const included = h.frame();
  h.pose(included);
  h.emit('utterance_reset', { frame_index: included.index, reason: 'input_discontinuity' });
  const finishing = h.live.finish(.25);
  await tick();
  h.emit('summary', { frames_processed: 3 });
  h.emit('finished');
  const result = await finishing;
  assert.equal(result.status, 'no_candidate');
  assert.equal(result.interrupted, true);
});

test('recording cutoff drops later pose, words, and interruption evidence from the same socket', async t => {
  const h = await harness(t);
  await h.connect();
  await h.capture(0, 0);
  h.live.begin(0);
  await h.capture(.1, 100);
  const included = h.frame();
  h.pose(included);
  await h.capture(.2, 200);
  const after = h.frame();
  h.pose(after);
  h.emit('utterance_reset', { frame_index: after.index, reason: 'pose_quality' });
  h.emit('word_segment', { utterance_id: 1, frame_start: after.index, frame_end: after.index,
    glosses: ['录后'], interrupted: true, word_evidence: [{ gloss: '录后', time_range: [.18, .21] }] });
  const finished = h.live.finish(.15);
  await tick();
  h.emit('summary', { frames_processed: 3 });
  h.emit('finished');
  const result = await finished;
  assert.deepEqual(result.words, []);
  assert.equal(result.frames_sent, 1);
  assert.equal(result.frames_analyzed, 1);
  assert.equal(result.frames_with_pose, 1);
  assert.equal(result.interrupted, false);
});

test('the live recording evidence does not grow beyond 15 source seconds', async t => {
  const h = await harness(t);
  await h.connect();
  await h.capture(0, 0);
  h.live.begin(.1);
  await h.capture(.1, 100);
  h.pose(h.frame());
  await h.capture(15, 15_000);
  const last = h.frame();
  h.pose(last);
  await h.capture(15.2, 15_200);
  assert.equal(h.frame(), last);
  const finished = h.live.finish(15.3);
  await tick();
  h.emit('summary', { frames_processed: 3 });
  h.emit('finished');
  const result = await finished;
  assert.equal(result.frames_analyzed, 2);
  assert.equal(result.interrupted, true);
  assert.ok(result.pose.frames.every(frame => frame.time <= 15));
});

for (const { name, send, points, windows, status } of [
  { name: 'no recorded frames were sent', send: false, windows: 0, status: 'no_frames_sent' },
  { name: 'no recorded frames reached pose processing', send: true, windows: 0, status: 'no_frames_processed' },
  { name: 'all recorded poses were rejected', send: true, points: null, windows: 0, status: 'pose_unavailable' },
  { name: 'a pose passed but no SLRT window was processed', send: true, points: 'accepted', windows: 0, status: 'no_window' },
  { name: 'SLRT processed a window without a word', send: true, points: 'accepted', windows: 1, status: 'no_candidate' },
]) {
  test(`a completed take explains when ${name}`, async t => {
    const h = await harness(t);
    await h.connect();
    await h.capture(0, 0);
    h.pose(h.frame()); // A processed preroll frame must not hide a missing take.
    h.live.begin(.05);
    if (send) await h.capture(.1, 100);
    if (points === null) h.pose(h.frame(), null);
    if (points === 'accepted') h.pose(h.frame());
    const finished = h.live.finish(.15);
    await tick();
    h.emit('summary', { frames_processed: points === undefined ? 1 : 2, windows_processed: windows });
    h.emit('finished');
    const result = await finished;
    assert.equal(result.status, status);
    assert.equal(result.frames_sent, send ? 1 : 0);
    assert.equal(result.frames_analyzed, points === undefined ? 0 : 1);
    assert.equal(result.frames_with_pose, points === 'accepted' ? 1 : 0);
    assert.equal(result.windows_analyzed, windows);
    assert.equal(h.updates.at(-1).status, 'complete');
  });
}

test('the framing advisory needs sustained rejections within a take and clears on a valid pose', async t => {
  const h = await harness(t);
  await h.connect();
  for (const time of [0, .1, .2, .3, .4, .5]) {
    await h.capture(time, time * 1000);
    h.pose(h.frame(), null);
  }
  assert.equal(h.updates.at(-1).poseRejected, false);
  h.live.begin(.55);
  for (const time of [.6, .7, .8, .9]) {
    await h.capture(time, time * 1000);
    h.pose(h.frame(), null);
    assert.equal(h.updates.at(-1).poseRejected, false);
  }
  await h.capture(1, 1000);
  h.pose(h.frame(), null);
  assert.equal(h.updates.at(-1).poseRejected, true);
  await h.capture(1.1, 1100);
  h.pose(h.frame());
  assert.equal(h.updates.at(-1).poseRejected, false);
  await h.capture(1.2, 1200);
  h.pose(h.frame(), null);
  await h.capture(1.65, 1650);
  h.pose(h.frame(), null);
  assert.equal(h.updates.at(-1).poseRejected, false);
});

test('a malformed pose payload supplies no evidence of a model pose rejection', async t => {
  const h = await harness(t);
  await h.connect();
  h.live.begin(0);
  await h.capture(0, 0);
  h.pose(h.frame(), []);
  assert.equal(h.updates.at(-1).poseRejected, false);
  const finished = h.live.finish(.1);
  await tick();
  h.emit('summary', { frames_processed: 1, windows_processed: 0 });
  h.emit('finished');
  assert.equal((await finished).status, 'no_frames_processed');
});

test('a lost finish response resolves with the actual partial evidence and sends stop once', async t => {
  const h = await harness(t);
  await h.connect();
  await h.capture(0, 0);
  h.live.begin(.05);
  await h.capture(.1, 100);
  h.pose(h.frame());
  const finished = h.live.finish(.15);
  await tick();
  assert.equal(h.sent.at(-1).type, 'finish');
  assert.equal(h.timers.size, 1);
  [...h.timers.values()][0]();
  const result = await finished;
  assert.equal(result.status, 'unavailable');
  assert.equal(result.interrupted, true);
  assert.equal(result.frames_analyzed, 1);
  assert.equal(h.sent.filter(event => event.type === 'stop').length, 1);
});
