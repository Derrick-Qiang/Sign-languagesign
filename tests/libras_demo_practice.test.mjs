import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';
import { startPracticeRecognition } from '../prototypes/learning/frontend/followalong-live.mjs';
import * as cslLive from '../prototypes/learning/frontend/csl-practice-live.mjs';
import { PracticeCaptureGate } from '../prototypes/learning/frontend/followalong-capture.mjs';

const frontend = new URL('../prototypes/learning/frontend/', import.meta.url);
const [courseSource, practiceSource] = await Promise.all(
  ['course-world.js', 'followalong.js'].map(file => readFile(new URL(file, frontend), 'utf8')),
);

function practicePage(locale, termIndex = 1, fetchResponse) {
  const terms = [
    { id: 92, referenceId: 92, text: 'Energia', zh: '电力', en: 'Energy', vlibrasGloss: 'ENERGIA' },
    { id: 'luz', referenceId: null, text: 'Luz', zh: '电灯', en: 'Light', vlibrasGloss: 'LUZ' },
  ];
  const lesson = { title: 'Sinais de energia', object: 'Lâmpada', terms };
  const practiceClip = { url: null, file: null, finalizing: false, capture: {} };
  const state = { page: 'record', recording: false, recorded: false, filter: 'all', query: '', lib: 'demo' };
  let elements = new Map();
  const libraryResults = { innerHTML: '' };
  const validPoint = { x: 0.5, y: 0.5 };
  const panel = { dataset: {}, querySelector: selector => elements.get(selector) ?? null };
  const frame = { dataset: {} };
  const track = { readyState: 'live' };
  const stream = { getVideoTracks: () => [track] };
  const video = { readyState: 4, srcObject: stream, videoWidth: 640, videoHeight: 480, currentTime: .5 };
  const draws = [];
  const recognitionFrames = [];
  const guides = [];
  const recordingResults = [];
  const canvas = { width: 720, height: 520, getContext: () => ({
    save() {}, restore() {}, clearRect() {}, translate() {}, scale() {},
    drawImage: (...args) => draws.push(args),
    strokeRect: (...bounds) => recognitionFrames.push(bounds),
    setLineDash() {},
  }) };
  const timers = [];
  const requests = [];
  let stopped = 0;
  const context = vm.createContext({
    AbortController, locale, state, practiceClip, cameraCrop: cslLive.practiceCameraCrop, PracticeCaptureGate,
    SIGNBRIDGE_COURSES: { csl: {}, world: [] },
    SCENES: [{ id: 'scene', title: 'Rua', category: 'Bairro', art: '', lessons: [lesson] }],
    location: { hostname: '127.0.0.1' },
    localStorage: { getItem: () => '"libras"' },
    document: { getElementById: id => ({ libresults: libraryResults, liveCamVideo: video, camCanvas: canvas })[id] ?? null },
    app: { querySelector: selector => ({ '[data-practice-camera]': panel, '[data-practice-framing]': frame })[selector] ?? null },
    liveCam: { stream, poseReady: true, gestureReady: true, status: 'ready', lastVideoTime: -1, lastInferTs: 0,
      poseLandmarker: { detectForVideo: () => ({ landmarks: [Array(33).fill(validPoint)] }) },
      gestureRecognizer: { recognizeForVideo: () => ({ landmarks: [Array(21).fill(validPoint)] }) } },
    MP_INFER_INTERVAL_MS: 55,
    console: { info() {} },
    drawSilhouetteMask: (...args) => guides.push(args),
    completeLiveRecording: result => recordingResults.push(result),
    requestAnimationFrame: () => 1,
    setTimeout: callback => { timers.push(callback); return callback; },
    clearTimeout: callback => { const index = timers.indexOf(callback); if (index >= 0) timers.splice(index, 1); },
    fetch: async (route, options) => {
      requests.push([route, options]);
      if (fetchResponse) return fetchResponse(options);
      return { ok: true, json: async () => ({ status: 'unsupported', words: [],
        pose: { layout: 'mediapipe-holistic', frames: [{ t: 0, points: [[.5, .5]] }] } }) };
    },
    currentLesson: () => lesson, currentScene: () => ({ title: 'Rua' }),
    esc: value => String(value ?? ''), ico: () => '', lessonHeader: () => '',
    fmtTime: seconds => `0:${String(Math.floor(seconds)).padStart(2, '0')}`,
    pt: () => ({ unavailableClip: 'Can’t read clip' }),
    render: () => {}, stopLiveCamera: () => { stopped++; },
  });
  const execute = source => vm.runInContext(source, context);
  execute(courseSource);
  execute(practiceSource);
  execute(`librasTermIndex = ${termIndex}`);
  return {
    execute, practiceClip, state, panel, frame, libraryResults, video, stream, track, timers, draws,
    recognitionFrames, guides, recordingResults, requests,
    get elements() { return elements; },
    get stopped() { return stopped; },
    renderTrackingNodes(markup) {
      panel.dataset.librasPracticeMode = markup.match(/data-libras-practice-mode="([^"]+)"/)?.[1];
      const previous = elements.get('[data-demo-recognition]');
      if (previous) previous.isConnected = false;
      elements = new Map();
      for (const name of ['data-practice-camera-status', 'data-practice-record', 'data-practice-file', 'data-practice-resume', 'data-csl-framing-hint']) {
        if (markup.includes(name)) elements.set(`[${name}]`, { hidden: true, textContent: '' });
      }
      if (markup.includes('data-csl-live')) {
        for (const name of ['message', 'words', 'reconnect']) {
          elements.set(`[data-csl-live-${name}]`, { hidden: true, textContent: '' });
        }
        elements.set('[data-csl-live]', { hidden: true, querySelector: selector => elements.get(selector) ?? null });
      }
      if (!markup.includes('data-demo-recognition')) return;
      const demoElements = elements;
      const find = selector => demoElements.get(selector) ?? null;
      const demo = { dataset: { state: 'idle' }, isConnected: true, querySelector: find };
      demoElements.set('[data-demo-recognition]', demo);
      demoElements.set('[data-demo-recognition-action]', { disabled: true, closest: () => demo });
      demoElements.set('[data-demo-recognition-status]', { textContent: '' });
      demoElements.set('[data-demo-recognition-result]', { hidden: true, querySelector: find });
      demoElements.set('[data-demo-recognition-word]', { textContent: '' });
    },
  };
}

test('the Libras demonstration-only index routes to the selected word and keeps normal search', () => {
  const page = practicePage('en');
  assert.match(page.execute('librasLibraryDemoTab()'), /aria-pressed="true"/);
  page.execute('updateLibrasLibrary()');
  assert.match(page.libraryResults.innerHTML, /openLesson\(0,0,'library',1\)/);
  assert.match(page.libraryResults.innerHTML, /<b>Luz<\/b>/);
  assert.doesNotMatch(page.libraryResults.innerHTML, /<b>Energia<\/b>/);

  page.state.query = 'Energy';
  page.execute('updateLibrasLibrary()');
  assert.doesNotMatch(page.libraryResults.innerHTML, /class="library-row"/);
  page.state.lib = 'words';
  page.execute('updateLibrasLibrary()');
  assert.match(page.libraryResults.innerHTML, /<b>Energia<\/b>/);
});

test('the selected Libras lesson word retains its avatar and identifies its practice mode in every language', () => {
  for (const locale of ['zh-CN', 'en', 'pt-BR']) {
    const demo = practicePage(locale);
    const watch = demo.execute('followAlongLesson()');
    assert.match(watch, /data-libras-practice-mode="demo"/);
    assert.match(watch, /data-vlibras-player="LUZ"/);
    const practice = demo.execute('followAlongRecord()');
    assert.match(practice, /data-libras-practice-mode="demo"/);
    assert.match(practice, /<details class="followalong-demo-details"><summary>/);
    assert.match(practice, /data-demo-recognition-action[^>]+disabled/);
    assert.doesNotMatch(practice, /data-live-(candidates|retry|tracking)\b|data-practice-pose\b/);

    const recognized = practicePage(locale, 0);
    assert.match(recognized.execute('followAlongLesson()'), /data-libras-practice-mode="recognition"/);
    const livePractice = recognized.execute('followAlongRecord()');
    assert.match(livePractice, /data-practice-camera-status\b/);
    assert.doesNotMatch(livePractice, /data-demo-recognition\b|data-live-(candidates|retry|tracking)\b|data-practice-pose\b/);
  }
});

test('the scripted result requires live camera frames and discards stale runs', () => {
  const page = practicePage('en');
  const card = page.execute('practiceCameraCard()');
  const mount = () => page.renderTrackingNodes(card);
  const paint = () => page.execute('paintPracticeLive()');
  const run = () => page.execute("runPracticeRecognitionDemo(app.querySelector('[data-practice-camera]').querySelector('[data-demo-recognition-action]'))");
  mount();
  const demo = page.elements.get('[data-demo-recognition]');
  const button = page.elements.get('[data-demo-recognition-action]');
  const result = page.elements.get('[data-demo-recognition-result]');
  const word = page.elements.get('[data-demo-recognition-word]');

  page.video.srcObject = null;
  paint();
  assert.equal(button.disabled, true);
  run();
  assert.equal(page.timers.length, 0);

  page.video.srcObject = page.stream;
  page.video.readyState = 1;
  paint();
  assert.equal(button.disabled, true);
  page.video.readyState = 2;
  paint();
  assert.equal(button.disabled, false);
  run();
  run();
  assert.equal(demo.dataset.state, 'running');
  assert.equal(button.disabled, true);
  assert.equal(result.hidden, true);
  assert.equal(page.timers.length, 1);
  page.timers.shift()();
  assert.equal(demo.dataset.state, 'complete');
  assert.equal(result.hidden, false);
  assert.equal(word.textContent, 'Luz');

  run();
  mount();
  page.timers.shift()();
  assert.equal(result.hidden, true);
  const remountedDemo = page.elements.get('[data-demo-recognition]');
  const remountedWord = page.elements.get('[data-demo-recognition-word]');
  assert.equal(remountedDemo.dataset.state, 'idle');
  assert.equal(remountedWord.textContent, '');

  run();
  page.track.readyState = 'ended';
  page.timers.shift()();
  assert.equal(remountedDemo.dataset.state, 'idle');
  assert.equal(remountedWord.textContent, '');
  assert.equal(page.elements.get('[data-demo-recognition-result]').hidden, true);
  assert.equal(page.elements.get('[data-demo-recognition-action]').disabled, true);
});

test('demo camera shows the framing prompt, with analysis deferred until review', () => {
  const page = practicePage('en');
  page.renderTrackingNodes(page.execute('practiceCameraCard()'));
  page.execute(`practiceCamera.gate = { observe: ({ pose, hands }) => {
    if (pose.length !== 33 || hands[0].length !== 21) throw new Error('Framing needs the detector data');
    return { status: 'ready', event: 'armed' };
  } }; practiceCameraTick(100);`);
  assert.equal(page.frame.dataset.state, 'ready');
  assert.match(page.elements.get('[data-practice-camera-status]').textContent, /Start signing/);
  assert.equal(page.draws.length, 1);
  assert.equal(page.draws[0][0], page.video);
  assert.equal(page.guides.length, 1);
  assert.equal(page.frame.dataset.guide, 'on');
  page.execute('state.recording = true; practiceCameraTick(110);');
  assert.equal(page.guides.length, 1);
  assert.equal(page.frame.dataset.guide, 'off');
  assert.equal(page.requests.length, 0);
});

test('a lost take pauses automatic restart until the learner resumes', () => {
  const page = practicePage('en', 0);
  page.renderTrackingNodes(page.execute('practiceCameraCard()'));
  let closed = 0;
  page.practiceClip.capture.close = () => { closed++; };
  page.execute(`state.recording = true;
    practiceCamera.gate = { reset() {}, observe: () => ({ status: 'interrupted', event: 'reset', reason: 'tracking' }) };
    practiceCameraTick(100);`);
  assert.equal(closed, 1);
  assert.equal(page.state.recording, false);
  assert.equal(page.elements.get('[data-practice-resume]').hidden, false);
  page.video.currentTime = .8;
  page.execute(`practiceCamera.gate.observe = () => { throw new Error('Automatic capture restarted'); };
    practiceCameraTick(200); resumePracticeAutoCapture();`);
  assert.equal(page.elements.get('[data-practice-resume]').hidden, true);
  assert.equal(page.requests.length, 0);
});

test('a recorder that never finishes saving has a deadline and does not submit a clip', () => {
  const page = practicePage('en', 0);
  page.renderTrackingNodes(page.execute('practiceCameraCard()'));
  page.practiceClip.capture.recorder = {};
  page.practiceClip.capture.finish = () => {};
  page.state.recording = true;
  page.execute('finishPracticeCapture();');
  assert.equal(page.practiceClip.finalizing, true);
  assert.equal(page.timers.length, 1);
  page.timers.shift()();
  assert.deepEqual(page.recordingResults, [null]);
  assert.equal(page.requests.length, 0);
});

test('a recoverable CSL tracking gap keeps the same recorder open and shows a recovery cue', () => {
  const page = practicePage('en', 0);
  page.execute("learningCourse = 'csl'");
  page.renderTrackingNodes(page.execute('practiceCameraCard()'));
  let stopped = 0;
  const recorder = {};
  page.practiceClip.capture = { recorder, close: () => { stopped++; }, finish: () => { stopped++; } };
  page.execute(`state.recording = true; practiceCamera.gate = { observe: () => ({ status: 'recovering', reason: 'framing' }) };
    practiceCameraTick(100);`);
  assert.equal(stopped, 0);
  assert.equal(page.practiceClip.capture.recorder, recorder);
  assert.equal(page.frame.dataset.state, 'recording');
  page.video.currentTime += .2;
  page.execute('practiceCameraTick(300);');
  assert.equal(page.frame.dataset.state, 'recovering');
  assert.match(page.elements.get('[data-practice-camera-status]').textContent, /recording continues/);
  assert.equal(page.requests.length, 0);
});

test('a CSL take preserved after a sustained loss is labelled in analysis', () => {
  const page = practicePage('en', 0);
  page.execute("learningCourse = 'csl'");
  page.renderTrackingNodes(page.execute('practiceCameraCard()'));
  page.practiceClip.capture = { recorder: {}, finish() {} };
  page.execute(`state.recording = true; practiceCamera.gate = { observe: () => ({ status: 'complete', event: 'finish', reason: 'tracking-limit' }) };
    practiceCameraTick(100);`);
  assert.equal(page.practiceClip.finalizing, true);
  assert.match(page.execute('practiceAnalysisBody()'), /available portion of the recording/);
  assert.equal(page.requests.length, 0);
});

test('CSL preserves a confirmed take when live media time stops moving', () => {
  const page = practicePage('en', 0);
  page.execute("learningCourse = 'csl'");
  page.renderTrackingNodes(page.execute('practiceCameraCard()'));
  let stopped = 0;
  page.practiceClip.capture = { recorder: {}, finish: () => { stopped++; } };
  page.execute(`state.recording = true; practiceCamera.gate = {
      observe: () => ({ status: 'recording' }),
      interrupt: () => ({ status: 'complete', event: 'finish', reason: 'gap-limit' })
    }; practiceCameraTick(100); practiceCameraTick(1590);`);
  assert.equal(stopped, 0);
  page.execute('practiceCameraTick(1610); practiceCameraTick(1650);');
  assert.equal(stopped, 1);
  assert.equal(page.practiceClip.finalizing, true);
  assert.match(page.execute('practiceAnalysisBody()'), /available portion of the recording/);
});

test('CSL waits for a presented video frame even while the playback clock advances', () => {
  const page = practicePage('en', 0);
  page.execute("learningCourse = 'csl'");
  page.renderTrackingNodes(page.execute('practiceCameraCard()'));
  let stopped = 0;
  page.practiceClip.capture = { recorder: {}, finish: () => { stopped++; } };
  page.execute(`let presentFrame, observedTimes = [], observerStops = 0;
    practiceCamera.observeVideoFrames = (_video, listener) => {
      presentFrame = listener;
      return () => { observerStops++; };
    };
    state.recording = true;
    practiceCamera.gate = {
      reset() {},
      observe: frame => { observedTimes.push(frame.timestamp); return { status: 'recording' }; },
      interrupt: () => ({ status: 'complete', event: 'finish', reason: 'gap-limit' })
    };
    practiceCameraTick(100);
    presentFrame({ time: .2, count: 1, observedAt: 110 });
    practiceCameraTick(140);`);
  page.video.currentTime += .5;
  page.execute('practiceCameraTick(700); practiceCameraTick(1600);');
  assert.equal(page.execute('String(observedTimes)'), '0.2');
  assert.equal(stopped, 0);
  page.execute('practiceCameraTick(1620); resetPracticeCamera();');
  assert.equal(stopped, 1);
  assert.equal(page.execute('observerStops'), 1);
});

test('the CSL camera sends live candidates to the recording page and waits for the same result in review', async () => {
  const page = practicePage('en', 0);
  page.execute(`learningCourse = 'csl'; let publish, complete, steps = [];
    practiceCslLive.Session = class {
      constructor({ onUpdate }) { publish = onUpdate; }
      start() { steps.push('open'); publish({ status: 'ready', words: [] }); }
      begin(time) { steps.push('begin:' + time); }
      finish(time) { steps.push('finish:' + time); return new Promise(resolve => { complete = resolve; }); }
      close() { steps.push('close'); }
    };
    stopLiveCamera = () => resetPracticeCamera();`);
  page.renderTrackingNodes(page.execute('practiceCameraCard()'));
  page.practiceClip.capture = { recorder: {}, start: () => true, finish() {} };
  page.execute(`practiceCameraTick(100); startPracticeCapture(false);
    publish({ status: 'recording', words: [{ text: '名字' }] });`);
  assert.equal(page.elements.get('[data-csl-live-words]').textContent, '名字');
  assert.equal(page.state.page, 'record');
  assert.equal(page.requests.length, 0);

  page.video.currentTime = 3;
  page.execute(`watchPracticeMediaClock(document.getElementById('liveCamVideo'), 500);
    finishPracticeCapture('rest'); reportPracticeCaptureFile({});
    practiceClip.finalizing = false; practiceClip.url = 'blob:lesson'; practiceClip.file = {}; reviewFollowAlong();`);
  assert.equal(page.state.page, 'feedback');
  assert.equal(page.execute('String(steps)'), 'open,begin:0.5,finish:3');
  assert.match(page.execute('practiceAnalysisBody()'), /Receiving the final results/);
  page.execute(`complete({ status: 'recognized', words: [{ text: '名字', start: .2 }],
    pose: { layout: 'coco-wholebody-slrt-63', frames: [] } });`);
  await new Promise(resolve => setImmediate(resolve));
  assert.match(page.execute('practiceAnalysisBody()'), /名字/);
  assert.equal(page.requests.length, 0);
});

test('the CSL crop is a setup and recovery guide while recording still uses the full stream', () => {
  const page = practicePage('en', 0);
  page.execute("learningCourse = 'csl'; practiceCslLive.cameraCrop = cameraCrop;");
  const card = page.execute('practiceCameraCard()');
  page.renderTrackingNodes(card);
  let recordedStream;
  page.practiceClip.capture = { recorder: {}, start: options => { recordedStream = options.stream; return true; } };
  page.execute('practiceCameraTick(100);');
  assert.deepEqual(page.recognitionFrames.at(-1), [100, 0, 520, 520]);
  assert.match(card, /square.*sent.*recognition/i);
  page.video.videoWidth = 480;
  page.video.videoHeight = 640;
  page.execute('practiceCameraTick(200);');
  assert.deepEqual(page.recognitionFrames.at(-1), [165, 65, 390, 390]);
  const setupStrokes = page.recognitionFrames.length;
  const hintShownWhileFraming = page.elements.get('[data-csl-framing-hint]')?.hidden === false;
  page.video.currentTime += .1;
  page.execute(`practiceCamera.gate = { observe: () => ({ status: 'ready' }) };
    practiceCameraTick(300);`);
  assert.equal(page.recognitionFrames.length, setupStrokes);
  assert.ok(hintShownWhileFraming);
  assert.equal(page.elements.get('[data-csl-framing-hint]').hidden, true);
  page.execute('startPracticeCapture(true); practiceCameraTick(310);');
  assert.equal(recordedStream, page.stream);
  assert.equal(page.recognitionFrames.length, setupStrokes);
  page.execute("practiceCamera.status = 'recovering'; practiceCamera.showRecovery = true; practiceCameraTick(320);");
  assert.ok(page.recognitionFrames.length > setupStrokes);
  assert.equal(page.elements.get('[data-csl-framing-hint]').hidden, false);
});

test('CSL arms from shoulder width in the square and ignores a hand that crosses its side', () => {
  const page = practicePage('en', 0);
  page.video.videoHeight = 360;
  page.execute(`learningCourse = 'csl'; practiceCslLive.cameraCrop = cameraCrop;
    practiceCamera.gate = new PracticeCaptureGate();
    let hands = [];
    const pose = Array(33).fill(null);
    pose[0] = { x: .5, y: .25, visibility: .9 };
    pose[11] = { x: .415, y: .45, visibility: .9 };
    pose[12] = { x: .585, y: .45, visibility: .9 };
    liveCam.poseLandmarker.detectForVideo = () => ({ landmarks: [pose] });
    liveCam.gestureRecognizer.recognizeForVideo = () => ({ landmarks: hands });`);
  page.renderTrackingNodes(page.execute('practiceCameraCard()'));
  page.practiceClip.capture = { recorder: {}, start: () => true };
  const tick = time => { page.video.currentTime = time; page.execute(`practiceCameraTick(${time * 1000});`); };
  for (const time of [.5, .6, .7, .8]) tick(time);
  assert.equal(page.frame.dataset.state, 'ready');
  page.execute('hands = [Array(21).fill({ x: .43, y: .44 })]; hands[0][10] = { x: .20, y: .44 };');
  tick(.9);
  assert.equal(page.state.recording, false);
  assert.equal(page.frame.dataset.state, 'ready');
  page.execute('hands[0][10] = { x: .44, y: .44 };');
  tick(1);
  page.execute('hands = [Array(21).fill({ x: .47, y: .42 })];');
  tick(1.1);
  page.execute('hands = [Array(21).fill({ x: .51, y: .40 })];');
  tick(1.2);
  assert.equal(page.state.recording, true);
});

test('a visible head above the portrait square cannot arm CSL until it moves inside', () => {
  const page = practicePage('en', 0);
  page.video.videoWidth = 360;
  page.video.videoHeight = 640;
  page.execute(`learningCourse = 'csl'; practiceCslLive.cameraCrop = cameraCrop;
    practiceCamera.gate = new PracticeCaptureGate();
    const pose = Array(33).fill(null);
    pose[0] = { x: .5, y: .20, visibility: .9 };
    pose[11] = { x: .38, y: .45, visibility: .9 };
    pose[12] = { x: .62, y: .45, visibility: .9 };
    liveCam.poseLandmarker.detectForVideo = () => ({ landmarks: [pose] });
    liveCam.gestureRecognizer.recognizeForVideo = () => ({ landmarks: [] });`);
  page.renderTrackingNodes(page.execute('practiceCameraCard()'));
  const tick = time => { page.video.currentTime = time; page.execute(`practiceCameraTick(${time * 1000});`); };
  for (const time of [.5, .6, .7, .8]) tick(time);
  assert.equal(page.frame.dataset.state, 'farther');
  page.execute('pose[0].y = .32;');
  for (const time of [.9, 1, 1.1, 1.2]) tick(time);
  assert.equal(page.frame.dataset.state, 'ready');
});

test('an interruption reported by SLRT does not imply a complete sentence even if the words match', () => {
  const page = practicePage('en', 0);
  const markup = page.execute(`learningCourse = 'csl'; currentLesson().gloss = '你';
    practiceAnalysis.result = { words: [{ text: '你' }], interrupted: true };
    practiceAnalysis.status = 'recognized';
    alignCslReview = () => ({ complete: true, reference: [{ status: 'matched' }], words: [{ status: 'matched' }] });
    practiceAnalysisBody();`);
  assert.match(markup, /data-practice-interrupted/);
  assert.match(markup, /data-match-status="matched"/);
  assert.doesNotMatch(markup, /The recognized sequence matches the lesson/);
});

test('CSL reports backend pose loss while recording and distinct reasons when reviewing an empty take', async () => {
  const page = practicePage('en', 0);
  page.execute("learningCourse = 'csl'");
  page.renderTrackingNodes(page.execute('practiceCameraCard()'));
  page.execute(`practiceCslLive.reading = { status: 'ready', words: [], poseRejected: true };
    paintPracticeLive();`);
  assert.match(page.elements.get('[data-csl-live-message]').textContent, /Ready/);
  page.execute(`practiceCslLive.reading.status = 'recording';
    paintPracticeLive();`);
  assert.match(page.elements.get('[data-csl-live-message]').textContent, /head.*hands/i);
  page.execute('practiceCslLive.reading.poseRejected = false; paintPracticeLive();');
  assert.match(page.elements.get('[data-csl-live-message]').textContent, /Recognizing/);

  page.state.page = 'feedback';
  for (const [status, notice] of [
    ['no_frames_sent', /no camera frames were sent/i],
    ['no_frames_processed', /no processed frames were returned/i],
    ['pose_unavailable', /did not get any usable pose landmarks/i],
    ['no_window', /no recognition window/i],
    ['no_candidate', /returned no word candidates/i],
    ['unavailable', /recognition did not finish/i],
  ]) {
    await page.execute(`practiceAnalysis.liveTake = { promise: Promise.resolve({ status: '${status}',
      pose: { frames: [] } }) }; showCslPracticeLiveResult(practiceAnalysis.liveTake);`);
    assert.match(page.execute('practiceAnalysisBody()'), notice);
  }
});

test('the pause before stopping still shows that the camera is recording', () => {
  const page = practicePage('en', 0);
  page.renderTrackingNodes(page.execute('practiceCameraCard()'));
  page.execute(`state.recording = true;
    practiceCamera.gate = { observe: () => ({ status: 'finishing' }) };
    practiceCameraTick(100);`);
  assert.equal(page.frame.dataset.state, 'recording');
  page.video.currentTime += .18;
  page.execute('practiceCameraTick(280);');
  assert.equal(page.frame.dataset.state, 'settling');
  assert.match(page.elements.get('[data-practice-camera-status]').textContent, /If you’ve finished signing/);
  assert.equal(page.elements.get('[data-practice-record]').textContent, 'Stop and analyze');
});

test('an analysis deadline keeps the take available for one explicit retry', async () => {
  const page = practicePage('en', 0, ({ signal }) => new Promise((_, reject) => {
    signal.addEventListener('abort', () => reject(new Error('Cancelled')), { once: true });
  }));
  const clip = { name: 'practice.webm', type: 'video/webm' };
  page.practiceClip.file = clip;
  page.practiceClip.url = 'blob:my-practice';
  page.execute('reviewFollowAlong()');
  assert.equal(page.requests.length, 1);
  page.timers.shift()();
  await new Promise(resolve => setImmediate(resolve));
  const review = page.execute('followAlongReview()');
  assert.match(review, /Analysis took too long/);
  assert.match(review, /Retry analysis/);
  assert.match(review, /blob:my-practice/);
  assert.equal(page.requests.length, 1);
});

test('a demo take requests only model landmarks and keeps the video and avatar in analysis', async () => {
  const page = practicePage('en');
  const clip = { name: 'practice.mp4', type: 'video/mp4' };
  page.practiceClip.file = clip;
  page.practiceClip.url = 'blob:my-practice';
  page.execute('reviewFollowAlong()');
  assert.equal(page.state.page, 'feedback');
  assert.equal(page.stopped, 1);
  assert.equal(page.requests.length, 1);
  assert.equal(page.requests[0][0], '/local/practice/libras?landmarks_only=1');
  assert.equal(page.requests[0][1].method, 'POST');
  assert.equal(page.requests[0][1].body, clip);
  await new Promise(resolve => setImmediate(resolve));
  const review = page.execute('followAlongReview()');
  assert.match(review, /data-vlibras-player="LUZ"/);
  assert.match(review, /class="followalong-video" src="blob:my-practice"/);
  assert.match(review, /data-practice-pose\b/);
  assert.match(review, /not supported for automatic recognition/);
  assert.doesNotMatch(review, /data-demo-recognition\b|Model candidates/);
});

test('Libras review keeps conflicting model predictions separate in every locale', async () => {
  for (const [locale, forestLabel] of [
    ['zh-CN', '随机森林'],
    ['en', 'Random Forest'],
    ['pt-BR', 'Floresta aleatória'],
  ]) {
    const slrt = { status: 'recognized', model_id: 'eqt44-libras-test',
      words: [{ text: 'Água', start: .38, score: .93 }] };
    const random_forest = { status: 'recognized', model_id: 'libras-rf-test',
      words: [{ text: 'Comida', score: .78 }] };
    const page = practicePage(locale, 0, () => ({ ok: true, json: async () => ({
      ...slrt, model_comparison: { slrt, random_forest },
      pose: { layout: 'coco-wholebody-slrt-63', frames: [{ time: 0, points: [[.5, .5, .9]] }] },
    }) }));
    page.practiceClip.file = { name: 'practice.webm', type: 'video/webm' };
    page.practiceClip.url = 'blob:dual-review';
    page.execute('reviewFollowAlong()');
    await new Promise(resolve => setImmediate(resolve));

    assert.deepEqual(page.requests.map(([route]) => route), ['/local/practice/libras']);
    const review = page.execute('followAlongReview()');
    const slrtCard = review.match(/data-libras-model="slrt"[\s\S]*?<\/section>/)?.[0] ?? '';
    const forestCard = review.match(/data-libras-model="random_forest"[\s\S]*?<\/section>/)?.[0] ?? '';
    assert.match(slrtCard, /EQT44 SLRT[\s\S]*eqt44-libras-test[\s\S]*data-practice-seek="0\.38"[\s\S]*Água/);
    assert.doesNotMatch(slrtCard, /Comida|Energia|\.93|93%/);
    assert.ok(forestCard.includes(forestLabel));
    assert.match(forestCard, /libras-rf-test[\s\S]*Comida/);
    assert.doesNotMatch(forestCard, /Água|Energia|\.78|78%|data-practice-seek/);
    assert.match(review, /data-practice-pose-label>[^<]*RTMPose/);
  }
});

test('Libras fallback review still shows the outcome of each model and labels its own landmarks', async () => {
  for (const [status, text, recognized] of [
    ['unavailable', /Model unavailable/, true],
    ['no_candidate', /No clear sign recognized/, false],
    ['unsupported', /Outside this model’s vocabulary/, false],
  ]) {
    const random_forest = { status: recognized ? 'recognized' : 'no_candidate', model_id: 'libras-rf-test',
      words: recognized ? [{ text: 'Água' }] : [] };
    const slrt = { status, model_id: 'eqt44-libras-test', words: [] };
    const page = practicePage('en', 0, () => ({ ok: true, json: async () => ({
      ...random_forest, model_comparison: { slrt, random_forest },
      pose: { layout: 'mediapipe-holistic-75', frames: [{ time: 0, points: [[.5, .5, .9]] }] },
    }) }));
    page.practiceClip.file = { name: 'practice.webm', type: 'video/webm' };
    page.practiceClip.url = 'blob:dual-review';
    page.execute('reviewFollowAlong()');
    await new Promise(resolve => setImmediate(resolve));

    const review = page.execute('followAlongReview()');
    const slrtCard = review.match(/data-libras-model="slrt"[\s\S]*?<\/section>/)?.[0] ?? '';
    const forestCard = review.match(/data-libras-model="random_forest"[\s\S]*?<\/section>/)?.[0] ?? '';
    assert.match(slrtCard, text);
    assert.doesNotMatch(slrtCard, /Água|Energia/);
    assert.match(forestCard, recognized ? /Água/ : /No clear sign recognized/);
    assert.match(review, /data-practice-pose-label>[^<]*MediaPipe Holistic/);
  }
});

test('failed dual-model analysis shows the separate model states and preserves retry', async () => {
  const page = practicePage('en', 0, () => ({ ok: false, status: 503, json: async () => ({
    status: 'unavailable', model_comparison: {
      slrt: { status: 'busy', model_id: 'eqt44-libras-test', words: [] },
      random_forest: { status: 'unavailable', model_id: 'libras-rf-test', words: [] },
    },
  }) }));
  page.practiceClip.file = { name: 'practice.webm', type: 'video/webm' };
  page.practiceClip.url = 'blob:dual-review';
  page.execute('reviewFollowAlong()');
  await new Promise(resolve => setImmediate(resolve));

  const review = page.execute('followAlongReview()');
  assert.match(review, /data-libras-model="slrt"[^]*?Model busy[^]*?<\/section>/);
  assert.match(review, /data-libras-model="random_forest"[^]*?Model unavailable[^]*?<\/section>/);
  assert.match(review, /Retry analysis/);
  assert.match(review, /blob:dual-review/);
  assert.doesNotMatch(review, /Tracked frames 0/);
});

test('Libras launch with no recognition reference never makes a capability or window request', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response(null, { status: 503 }));
  await startPracticeRecognition({ course: 'libras', referenceId: null, signal: new AbortController().signal,
    update: () => {}, video: {} });
  assert.equal(fetch.mock.callCount(), 0);
});

test('review exposes mobile split/single-pane switcher and prioritizes playback controls before view drawer', () => {
  const page = practicePage('zh-CN', 0);
  page.practiceClip.url = 'blob:mobile-review';
  const review = page.execute("learningCourse = 'csl'; currentLesson().gloss = '你 房子 人 多少'; followAlongReview();");
  assert.match(review, /data-review-view-switch/);
  assert.match(review, /data-review-view="split"/);
  assert.match(review, /并排对照/);
  assert.match(review, /我的录像/);
  assert.match(review, /数字人示范/);
  assert.ok(review.indexOf('data-motion-play') < review.indexOf('motion-view-drawer'),
    'primary playback controls should appear before the collapsible angle/framing drawer');
  page.execute("setFollowAlongReviewView('demo');");
  assert.match(page.execute('followAlongReview()'), /data-review-view="demo"/);
});
