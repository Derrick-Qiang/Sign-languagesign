import assert from 'node:assert/strict';
import test from 'node:test';

const gateModule = import('../prototypes/learning/frontend/followalong-capture.mjs');

function pose({ center = .5, width = .30, nose = .28, wrist = .80 } = {}) {
  const points = Array(33).fill(null);
  const point = (x, y) => ({ x, y, visibility: .95 });
  points[0] = point(center, nose);
  points[11] = point(center - width / 2, .40);
  points[12] = point(center + width / 2, .40);
  points[15] = point(center - width / 2, wrist);
  points[16] = point(center + width / 2, wrist);
  return points;
}

function hand(x, y, fingerCurl = 0) {
  return Array.from({ length: 21 }, (_, i) => ({
    x: x + (i % 4) * .006,
    y: y - Math.floor(i / 4) * .007 + (i >= 5 ? fingerCurl : 0),
    visibility: 0,
  }));
}

function sample(gate, timestamp, hands = [], points = pose()) {
  return gate.observe({ timestamp, pose: points, hands, aspectRatio: 1 });
}

function settled(gate, hands = [], points = pose()) {
  return [0, .1, .2, .3].map(time => sample(gate, time, hands, points)).at(-1);
}

function oneWristPose(y, x = .37, width = .30) {
  const points = pose({ width });
  points[15] = y === null ? null : { x, y, visibility: .95 };
  points[16] = null;
  return points;
}

test('needs an in-frame upper body and stable distance before arming', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate();
  assert.equal(sample(gate, 0, [], null).status, 'find-body');
  assert.equal(sample(gate, .1, [], pose({ width: .12 })).status, 'closer');
  assert.equal(sample(gate, .2, [], pose({ nose: .10 })).status, 'farther');
  assert.equal(sample(gate, .3, [], pose({ center: .72 })).status, 'center');
  for (const time of [.4, .5, .6]) assert.equal(sample(gate, time).status, 'hold');
  assert.deepEqual(sample(gate, .8), { status: 'ready', event: 'armed' });
  for (const time of [.9, 1, 1.1, 1.2, 1.3]) {
    assert.deepEqual(sample(gate, time), { status: 'ready', event: null });
  }
});

test('captures a moved hand and completes only after sustained visible rest', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate();
  assert.equal(settled(gate).event, 'armed');
  assert.equal(sample(gate, .5, [hand(.37, .48)]).event, 'start');
  sample(gate, .6, [hand(.39, .48)]);
  sample(gate, .7, [hand(.42, .48)]);
  assert.equal(sample(gate, .8, [hand(.38, .82)]).status, 'recording');
  assert.equal(sample(gate, .9, [hand(.38, .82)]).status, 'finishing');
  for (const time of [1.0, 1.15, 1.3, 1.45, 1.65, 1.75]) {
    assert.equal(sample(gate, time, [hand(.38, .82)]).event, null);
  }
  assert.deepEqual(sample(gate, 1.8, [hand(.38, .82)]), {
    status: 'complete', event: 'finish', reason: 'rest',
  });
  assert.deepEqual(sample(gate, 1.9, [hand(.36, .47)]), { status: 'complete', event: null });
});

test('long CSL sentences keep recording across a pause that would end a shorter take', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate({ longSentence: true });
  settled(gate);
  assert.equal(sample(gate, .5, [hand(.37, .48)]).event, 'start');
  sample(gate, .6, [hand(.39, .48)]);
  sample(gate, .7, [hand(.42, .48)]);
  for (const time of [.8, .9, 1.1, 1.3, 1.5, 1.7]) {
    assert.equal(sample(gate, time, [hand(.38, .82)]).event, null);
  }
  assert.equal(sample(gate, 1.8, [hand(.37, .48)]).status, 'recording');
  for (const time of [1.9, 2.0, 2.25, 2.5, 2.75, 3.0]) {
    assert.equal(sample(gate, time, [hand(.38, .82)]).event, null);
  }
  assert.equal(sample(gate, 3.2, [hand(.38, .82)]).event, 'finish');
});

test('captures finger-only motion and keeps a long raised-hand pause in the same CSL take', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate();
  const held = [hand(.37, .51)];
  const points = pose({ wrist: .51 });
  assert.equal(settled(gate, held, points).event, 'armed');
  assert.equal(sample(gate, .5, held, points).event, null);
  assert.equal(sample(gate, .6, [hand(.37, .51, .035)], points).event, null);
  assert.equal(sample(gate, .7, [hand(.37, .51, .035)], points).event, 'start');
  for (const time of [.8, .9, 1, 1.15, 1.3, 1.45, 1.6, 1.8, 2.0, 2.15, 2.3]) {
    assert.equal(sample(gate, time, [hand(.37, .51, .035)], points).event, null);
  }
  assert.deepEqual(sample(gate, 2.4, [hand(.37, .51, .035)], points), { status: 'recording', event: null });
  assert.equal(sample(gate, 2.5, [hand(.43, .50)], points).event, null);
  sample(gate, 2.6, [hand(.38, .84)], pose({ wrist: .84 }));
  for (const time of [2.7, 2.9, 3.1, 3.3, 3.5]) {
    assert.equal(sample(gate, time, [hand(.38, .84)], pose({ wrist: .84 })).event, null);
  }
  assert.deepEqual(sample(gate, 3.6, [hand(.38, .84)], pose({ wrist: .84 })), {
    status: 'complete', event: 'finish', reason: 'rest',
  });
});

test('a stationary raised CSL hand detected after arming does not become a confirmed take', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate();
  const points = pose({ wrist: .52 });
  const held = [hand(.37, .52)];
  settled(gate, [], oneWristPose(null));
  assert.equal(sample(gate, .5, held, points).event, 'start');
  for (const time of [.6, .7, .8]) assert.equal(sample(gate, time, held, points).event, null);
  assert.deepEqual(sample(gate, .85, held, points), { status: 'ready', event: 'reset', reason: 'false-start' });
  assert.deepEqual(sample(gate, .95, held, points), { status: 'ready', event: null });
});

test('pairs reordered hands relative to the shoulders and detects motion in just one hand', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate();
  const held = [hand(.35, .51), hand(.65, .51)];
  assert.equal(settled(gate, held, pose({ wrist: .51 })).event, 'armed');
  const shifted = pose({ center: .53, wrist: .51 });
  assert.equal(sample(gate, .5, [hand(.68, .51), hand(.38, .51)], shifted).event, null);
  assert.equal(sample(gate, .6, [hand(.38, .51), hand(.68, .51, .035)], shifted).event, null);
  assert.equal(sample(gate, .7, [hand(.38, .51), hand(.68, .51, .035)], shifted).event, 'start');
});

test('a one-frame hand detection does not produce a clip', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate();
  settled(gate);
  assert.equal(sample(gate, .5, [hand(.37, .51)]).event, 'start');
  assert.deepEqual(sample(gate, .6), { status: 'ready', event: 'reset', reason: 'false-start' });
});

test('detector flicker in a stationary raised or lowered hand does not start a take', async () => {
  const { PracticeCaptureGate } = await gateModule;
  for (const y of [.52, .82]) {
    const gate = new PracticeCaptureGate({ course: 'libras' });
    const points = oneWristPose(y);
    const stable = [hand(.37, y)];
    settled(gate, stable, points);
    for (const [time, hands] of [[.4, stable], [.46, [hand(.39, y)]], [.52, stable], [.58, stable]]) {
      assert.deepEqual(sample(gate, time, hands, points), { status: 'ready', event: null });
    }
  }
});

test('a visibly lowering Libras hand may finish just below the frame with one wrist unavailable', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate({ course: 'libras' });
  settled(gate, [], oneWristPose(null));
  assert.equal(sample(gate, .5, [hand(.37, .48)], oneWristPose(.48)).event, 'start');
  sample(gate, .6, [hand(.40, .52)], oneWristPose(.52));
  sample(gate, .7, [hand(.40, .63)], oneWristPose(.63));
  sample(gate, .8, [hand(.38, .77)], oneWristPose(.77));
  // A partially cropped hand can still provide a visible wrist on this frame.
  const cropped = hand(.37, .81);
  cropped[20].y = 1.01;
  sample(gate, .9, [cropped], oneWristPose(.81));
  for (const time of [1, 1.15, 1.30, 1.40]) {
    assert.deepEqual(sample(gate, time, [], oneWristPose(null, .37, .185)), { status: 'finishing', event: null });
  }
  assert.deepEqual(sample(gate, 1.45, [], oneWristPose(null, .37, .185)), {
    status: 'complete', event: 'finish', reason: 'rest',
  });
});

test('a CSL signer can continue after a hand returns from the bottom of the frame', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate({ course: 'csl', longSentence: true });
  settled(gate, [], oneWristPose(null));
  for (const [time, y] of [[.5, .49], [.6, .59], [.7, .73], [.8, .90]]) {
    sample(gate, time, [hand(.37, y)], oneWristPose(y));
  }
  for (const time of [.9, 1.1, 1.3, 1.5]) {
    assert.equal(sample(gate, time, [], oneWristPose(null)).event, null);
  }
  assert.deepEqual(sample(gate, 1.6, [hand(.41, .59)], oneWristPose(.59, .41)), { status: 'recording', event: null });
  for (const [time, y] of [[1.7, .51], [1.8, .60], [1.9, .72], [2.0, .92]]) {
    assert.equal(sample(gate, time, [hand(.37, y)], oneWristPose(y)).event, null);
  }
  for (const time of [2.1, 2.3, 2.5, 2.7, 2.9, 3.1]) {
    assert.equal(sample(gate, time, [], oneWristPose(null)).event, null);
  }
  assert.equal(sample(gate, 3.25, [], oneWristPose(null)).event, 'finish');
});

test('a measured descent survives the oldest path sample expiring and low-wrist pose jitter', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate({ course: 'libras' });
  const sampleWide = (timestamp, y, hands = []) => {
    const points = oneWristPose(y, .41, .20);
    points[11].y = points[12].y = .51;
    points[16] = { x: .58, y: .84, visibility: .88 };
    return gate.observe({ timestamp, hands, pose: points, aspectRatio: 16 / 9 });
  };
  for (const time of [0, .1, .2, .3, .4]) sampleWide(time, .83);
  assert.equal(sampleWide(.5, .61, [hand(.41, .61)]).event, 'start');
  sampleWide(.6, .65, [hand(.41, .65)]);
  sampleWide(.7, .69, [hand(.41, .69)]);
  sampleWide(.8, .73, [hand(.41, .73)]);
  for (const [time, y] of [[.9, .76], [1, .77], [1.1, .78], [1.2, .79], [1.28, .807]]) {
    assert.equal(sampleWide(time, y).event, null);
  }
  assert.equal(sampleWide(1.35, .79).status, 'finishing');
  assert.equal(sampleWide(1.42, .805, [hand(.37, .70)]).event, null);
  for (const [time, y] of [[1.49, .79], [1.55, .81], [1.67, .793], [1.8, .808]]) {
    assert.equal(sampleWide(time, y).status, 'finishing');
  }
  assert.deepEqual(sampleWide(1.94, .792), { status: 'complete', event: 'finish', reason: 'rest' });
});

test('a raised hand may disappear briefly without ending or resetting the take', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate({ course: 'libras' });
  settled(gate);
  for (const [time, x] of [[.5, .37], [.6, .40], [.7, .44]]) sample(gate, time, [hand(x, .54)], oneWristPose(.54, x));
  for (const time of [.8, 1, 1.2, 1.4]) {
    assert.deepEqual(sample(gate, time, [], oneWristPose(.54, .44)), { status: 'recording', event: null });
  }
  assert.deepEqual(sample(gate, 1.41, [hand(.45, .51)], oneWristPose(.51, .45)), { status: 'recording', event: null });
  for (const time of [1.5, 1.7, 1.9, 2.1]) {
    assert.equal(sample(gate, time, [], oneWristPose(.54, .44)).event, null);
  }
  assert.deepEqual(sample(gate, 2.4, [], oneWristPose(.54, .44)), {
    status: 'interrupted', event: 'reset', reason: 'tracking',
  });
});

test('tiny detector jitter does not keep a visibly resting hand recording', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate({ course: 'libras' });
  settled(gate);
  for (const [time, y] of [[.5, .48], [.6, .50], [.7, .60], [.8, .84]]) sample(gate, time, [hand(.37, y)], oneWristPose(y));
  for (let frame = 0; frame < 9; frame++) {
    const time = .86 + frame * .06;
    const y = frame % 2 ? .844 : .836;
    const result = sample(gate, time, [hand(.37, y)], oneWristPose(y));
    assert.deepEqual(result, frame === 8 ? { status: 'complete', event: 'finish', reason: 'rest' }
      : { status: 'finishing', event: null });
  }
});

test('a single framing dropout while armed does not show a fresh settle prompt', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate();
  assert.equal(settled(gate).event, 'armed');
  assert.deepEqual(sample(gate, .4, [], null), { status: 'ready', event: null });
  assert.deepEqual(sample(gate, .5), { status: 'ready', event: null });
  assert.deepEqual(sample(gate, .6, [hand(.37, .48)]), { status: 'recording', event: 'start' });
});

test('an occluded raised hand clears the pause evidence and prolonged framing loss resets', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate({ course: 'libras' });
  settled(gate);
  const points = pose({ wrist: .54 });
  const moving = [hand(.36, .54)];
  sample(gate, .5, moving, points);
  sample(gate, .6, moving, points);
  sample(gate, .7, moving, points);
  assert.equal(sample(gate, .8, moving, points).status, 'finishing');
  assert.equal(sample(gate, .9, [], points).status, 'recording');
  assert.equal(sample(gate, 1.0, moving, points).event, null);
  assert.equal(sample(gate, 1.1, [], null).event, null);
  assert.equal(sample(gate, 1.3, [], null).event, null);
  assert.deepEqual(sample(gate, 1.5, [], null), {
    status: 'interrupted', event: 'reset', reason: 'framing',
  });
});

test('camera timestamp gaps cannot complete a capture based on stale landmarks', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate({ course: 'libras' });
  settled(gate);
  const active = [hand(.36, .54)];
  sample(gate, .5, active);
  sample(gate, .6, active);
  sample(gate, .7, active);
  assert.equal(sample(gate, .71, active).event, null);
  assert.equal(sample(gate, .71, active).event, null);
  assert.deepEqual(sample(gate, 1.3, active), {
    status: 'interrupted', event: 'reset', reason: 'gap',
  });
});

function cslPhraseOnset(gate) {
  settled(gate);
  for (const [time, x] of [[.5, .34], [.6, .39], [.7, .44], [.8, .39], [.9, .34], [1.0, .39]]) {
    sample(gate, time, [hand(x, .54)], oneWristPose(.54, x));
  }
}

test('a short CSL sentence can resume after a .75-second low-hand pause', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate({ course: 'csl' });
  cslPhraseOnset(gate);
  const atRest = time => sample(gate, time, [hand(.38, .83)], pose({ wrist: .83 }));
  atRest(1.1);
  assert.equal(atRest(1.2).status, 'finishing');
  for (const time of [1.35, 1.5, 1.65, 1.8, 1.949]) assert.equal(atRest(time).event, null);

  assert.deepEqual(sample(gate, 1.95, [hand(.38, .51)], oneWristPose(.51, .38)), { status: 'recording', event: null });
  sample(gate, 2.05, [hand(.46, .51)], oneWristPose(.51, .46));
  atRest(2.15);
  assert.equal(atRest(2.25).status, 'finishing');
  for (const time of [2.45, 2.65, 2.85, 3.05]) assert.equal(atRest(time).event, null);
  assert.deepEqual(atRest(3.15), { status: 'complete', event: 'finish', reason: 'rest' });
});

test('SLRT shortens only a continuous visible rest after a complete CSL phrase', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const reference = ['你', '名字', '什么'];
  for (const testCase of [
    { label: 'complete sequence', end: { time: 1.90, glosses: reference }, reason: 'slrt-rest', seconds: .80 },
    { label: 'no candidate', reason: 'rest', seconds: .90 },
    { label: 'first two glosses only', end: { time: 1.90, glosses: reference.slice(0, 2) }, reason: 'rest', seconds: .90 },
    { label: 'stale segment', end: { time: 1.10, glosses: reference }, reason: 'rest', seconds: .90 },
    { label: 'out-of-frame wrist', end: { time: 1.90, glosses: reference }, reason: 'rest', seconds: .90, wristHidden: true },
    { label: 'one tracked hand with two estimated wrists', end: { time: 1.90, glosses: reference }, reason: 'rest', seconds: .90, oneHand: true },
    { label: 'one hand briefly occluded', end: { time: 1.90, glosses: reference }, reason: 'rest', seconds: .90, occludedAt: 1.6 },
    { label: 'long phrase', end: { time: 1.90, glosses: reference }, reason: 'slrt-rest', seconds: 1, longSentence: true },
  ]) {
    const gate = new PracticeCaptureGate({ reference, longSentence: testCase.longSentence });
    cslPhraseOnset(gate);
    const atRest = timestamp => {
      const points = pose({ wrist: .83 });
      if (testCase.wristHidden) points[16].y = 1.02;
      const hands = [hand(.38, .83)];
      if (!testCase.oneHand && Math.abs(timestamp - (testCase.occludedAt ?? 0)) > 1e-9) hands.push(hand(.62, .83));
      return gate.observe({ timestamp, pose: points, hands, segmentEnd: testCase.end });
    };
    atRest(1.1);
    assert.equal(atRest(1.2).status, 'finishing', testCase.label);
    for (let frame = 1; frame / 10 < testCase.seconds; frame++) {
      assert.equal(atRest(1.2 + frame / 10).event, null, testCase.label);
    }
    assert.deepEqual(atRest(1.2 + testCase.seconds), { status: 'complete', event: 'finish', reason: testCase.reason }, testCase.label);
  }
});

test('a confirmed segment cannot stop a mid-phrase pause or carry over into the next rest', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const reference = ['你', '名字', '什么'];
  const gate = new PracticeCaptureGate({ reference });
  cslPhraseOnset(gate);
  const segmentEnd = { time: 1.85, glosses: reference };
  const atRest = timestamp => gate.observe({ timestamp, pose: pose({ wrist: .83 }),
    hands: [hand(.38, .83), hand(.62, .83)], segmentEnd });
  atRest(1.1);
  for (const time of [1.2, 1.35, 1.5, 1.65, 1.8, 1.95]) assert.equal(atRest(time).event, null);
  assert.equal(sample(gate, 1.98, [hand(.38, .51)], oneWristPose(.51)).event, null);
  sample(gate, 2.08, [hand(.46, .51)], oneWristPose(.51, .46));
  atRest(2.18);
  for (const time of [2.28, 2.43, 2.58, 2.73, 2.88, 3.03, 3.08]) assert.equal(atRest(time).event, null);
  assert.deepEqual(atRest(3.18), { status: 'complete', event: 'finish', reason: 'rest' });
});

test('CSL keeps the same take through missing shoulders and small framing shifts', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate({ course: 'csl' });
  cslPhraseOnset(gate);
  for (const time of [1.1, 1.3, 1.5, 1.7, 1.9]) {
    assert.deepEqual(sample(gate, time, [], null), { status: 'recovering', event: null, reason: 'framing' });
  }
  const shifted = pose({ center: .69, width: .166, wrist: .60 });
  assert.deepEqual(sample(gate, 1.95, [hand(.60, .60)], shifted), { status: 'recording', event: null });
  assert.deepEqual(sample(gate, 2.05, [hand(.65, .55)], shifted), { status: 'recording', event: null });
  for (const time of [2.15, 2.25, 2.45, 2.65, 2.85, 3.05]) assert.equal(sample(gate, time, [hand(.4, .83)]).event, null);
  assert.equal(sample(gate, 3.15, [hand(.4, .83)]).event, 'finish');
});

test('CSL rest starts again on a genuine observation after a short media timestamp gap', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate({ course: 'csl' });
  cslPhraseOnset(gate);
  sample(gate, 1.1, [hand(.38, .83)]);
  assert.equal(sample(gate, 1.2, [hand(.38, .83)]).status, 'finishing');
  assert.deepEqual(sample(gate, 2.132, [hand(.38, .83)]), { status: 'recovering', event: null, reason: 'gap' });
  for (const time of [2.2, 2.4, 2.6, 2.8, 3.0]) assert.equal(sample(gate, time, [hand(.38, .83)]).event, null);
  assert.deepEqual(sample(gate, 3.10, [hand(.38, .83)]), { status: 'complete', event: 'finish', reason: 'rest' });
});

test('a long CSL media gap retains observed action as an interrupted preview', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate({ course: 'csl' });
  cslPhraseOnset(gate);
  assert.deepEqual(sample(gate, 2.3, [], null), { status: 'complete', event: 'finish', reason: 'gap-limit' });
  assert.deepEqual(sample(gate, 2.4, [hand(.4, .54)]), { status: 'complete', event: null });
});

test('an extended CSL hand or shoulder loss retains the prior motion with the distinct limit reason', async () => {
  const { PracticeCaptureGate } = await gateModule;
  for (const [reason, points] of [['tracking', oneWristPose(.54)], ['framing', null]]) {
    const gate = new PracticeCaptureGate({ course: 'csl' });
    cslPhraseOnset(gate);
    for (const time of [1.1, 1.4, 1.7, 2.0]) {
      assert.deepEqual(sample(gate, time, [], points), { status: 'recovering', event: null, reason });
    }
    assert.deepEqual(sample(gate, 2.35, [], points), { status: 'complete', event: 'finish', reason: `${reason}-limit` });
  }
});

test('an unconfirmed CSL onset is discarded when a media gap prevents seeing any action', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate({ course: 'csl' });
  settled(gate);
  assert.equal(sample(gate, .45, [hand(.38, .54)]).event, 'start');
  assert.deepEqual(sample(gate, 1.0, [], null), { status: 'recovering', event: null, reason: 'framing' });
  assert.deepEqual(sample(gate, 1.7, [], null), { status: 'interrupted', event: 'reset', reason: 'gap' });
});

test('a wall-clock interruption retains only an observed viable CSL take', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate({ course: 'csl' });
  cslPhraseOnset(gate);
  assert.deepEqual(gate.interrupt('gap'), { status: 'complete', event: 'finish', reason: 'gap-limit' });
  assert.deepEqual(gate.interrupt('gap'), { status: 'complete', event: null });
  gate.reset();
  settled(gate);
  sample(gate, .45, [hand(.38, .54)]);
  assert.deepEqual(gate.interrupt('gap'), { status: 'interrupted', event: 'reset', reason: 'gap' });
});

test('continuous motion reaches a bounded stop even without a resting pose', async () => {
  const { PracticeCaptureGate } = await gateModule;
  const gate = new PracticeCaptureGate();
  settled(gate);
  let result;
  for (let frame = 5; frame <= 85; frame++) {
    result = sample(gate, frame / 10, [hand(frame % 2 ? .33 : .4, .52)]);
    if (frame < 85) assert.notEqual(result.event, 'finish');
  }
  assert.deepEqual(result, { status: 'complete', event: 'finish', reason: 'limit' });
});
