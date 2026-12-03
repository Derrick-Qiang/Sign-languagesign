import assert from 'node:assert/strict';
import test from 'node:test';
import { startPracticeRecognition } from '../prototypes/learning/frontend/followalong-live.mjs';

function deferred() {
  let resolve;
  const promise = new Promise(complete => { resolve = complete; });
  return { promise, resolve };
}

function jsonResponse(body) {
  return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
}

function browserGlobal(t, name, value) {
  const previous = Object.getOwnPropertyDescriptor(globalThis, name);
  Object.defineProperty(globalThis, name, { configurable: true, value });
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, name, previous);
    else delete globalThis[name];
  });
}

function librasCamera(t) {
  const video = { videoWidth: 640, videoHeight: 480, readyState: 4, currentTime: 0 };
  browserGlobal(t, 'document', {
    createElement: () => ({ getContext: () => ({ drawImage() {} }), toDataURL: () => 'data:image/jpeg;base64,AQ==' }),
  });
  const intervals = new Set();
  browserGlobal(t, 'setInterval', callback => {
    intervals.add(callback);
    return callback;
  });
  browserGlobal(t, 'clearInterval', callback => intervals.delete(callback));
  return {
    video,
    feedWindow() {
      for (let frame = 0; frame < 36; frame++) {
        video.currentTime += 1 / 15;
        for (const callback of intervals) callback();
      }
    },
  };
}

test('aborting CSL during the capability body read drops the old busy update', async t => {
  browserGlobal(t, 'location', new URL('http://127.0.0.1:8878/'));
  const capabilityRead = deferred();
  const capabilityBody = deferred();
  browserGlobal(t, 'fetch', async () => ({
    ok: true,
    json: () => {
      capabilityRead.resolve();
      return capabilityBody.promise;
    },
  }));
  const controller = new AbortController();
  const updates = [];
  const starting = startPracticeRecognition({ course: 'csl', signal: controller.signal, update: status => updates.push(status) });
  await capabilityRead.promise;
  controller.abort();
  capabilityBody.resolve({ enabled: true, ready: true, busy: true, protocol: 'csl-realtime-v1' });
  await starting;
  assert.deepEqual(updates, []);
});

for (const [scenario, replyToOldWindow] of [
  ['candidate', () => jsonResponse({ status: 'recognized', model_id: 'libras-rf-pilot-20261009', text: 'Mais' })],
  ['HTTP 429', () => new Response(null, { status: 429 })],
]) {
  test(`a delayed Libras ${scenario} cannot update a new practice attempt`, async t => {
    const camera = librasCamera(t);
    const firstWindow = deferred();
    let windowRequests = 0;
    browserGlobal(t, 'fetch', async path => {
      if (path === '/local/libras-live') {
        return jsonResponse({ status: 'ready', available: true, label_count: 2, model_id: 'libras-rf-pilot-20261009',
          labels: [{ id: 'libras:111', referenceId: 111, text: 'Mais' }, { id: 'libras:110', referenceId: 110, text: 'Menos' }] });
      }
      assert.equal(path, '/local/libras-live/windows');
      if (++windowRequests === 1) return firstWindow.promise;
      return jsonResponse({ status: 'recognized', model_id: 'libras-rf-pilot-20261009', text: 'Menos' });
    });

    const updates = [];
    const oldAttempt = new AbortController();
    const newAttempt = new AbortController();
    t.after(() => newAttempt.abort());
    const start = (controller, referenceId) => startPracticeRecognition({ video: camera.video, course: 'libras',
      referenceId, signal: controller.signal, update: (status, words) => updates.push([status, words]) });
    await start(oldAttempt, 111);
    camera.feedWindow();
    assert.equal(windowRequests, 1);
    oldAttempt.abort();

    await start(newAttempt, 110);
    camera.feedWindow();
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(updates, [['connected', []], ['connected', []], ['connected', ['Menos']]]);

    firstWindow.resolve(replyToOldWindow());
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(updates, [['connected', []], ['connected', []], ['connected', ['Menos']]]);
  });
}
