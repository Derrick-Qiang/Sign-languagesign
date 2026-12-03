import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';
import { PlaybackClock, trackedHandCamera } from '../slbridge/web/animation/player-core.mjs';

const frontend = new URL('../prototypes/learning/frontend/', import.meta.url);
const source = (await readFile(new URL('csl-player.mjs', frontend), 'utf8'))
  .replace(/^import .*;\n/gm, '').replace('export async function mountCslPlayer', 'async function mountCslPlayer') + '\nmountCslPlayer;';

class Element extends EventTarget {
  constructor(dataset = {}) { super(); this.dataset = dataset; this.attrs = {}; this.hidden = false; this.value = ''; this.textContent = ''; this.classList = { add() {}, remove() {} }; }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  getAttribute(name) { return this.attrs[name]; }
  replaceChildren(...children) { this.children = children; }
  setPointerCapture(id) { this.captured = id; }
  releasePointerCapture() { this.captured = null; }
  hasPointerCapture(id) { return this.captured === id; }
  fire(type, props = {}) { const event = new Event(type); Object.assign(event, props); this.dispatchEvent(event); }
}

async function setup({ items = [{ gloss: '你好', output_frame_range: [0, 20] }], pendingIndex } = {}) {
  const elements = Object.fromEntries(['status', 'controls', 'play', 'time', 'elapsed', 'gloss', 'speed', 'fallback', 'reset'].map(x => [x, new Element()]));
  elements.speed.value = '.5';
  const stageEl = new Element();
  const angles = ['front', 'left', 'right'].map(motionAngle => new Element({ motionAngle }));
  const focuses = ['full', 'hands', 'leftHand', 'rightHand'].map(motionFocus => new Element({ motionFocus }));
  const root = new Element();
  if (pendingIndex !== undefined) root.dataset.cslPendingSegment = String(pendingIndex);
  root.querySelector = selector => selector === '[data-stage]' ? stageEl : elements[selector.match(/\[data-motion-(.*)\]/)?.[1]];
  root.querySelectorAll = selector => selector === 'button[data-motion-angle]' ? angles : selector === 'button[data-motion-focus]' ? focuses : [];
  let instance;
  class MotionStage {
    constructor(container, onTick) {
      this.container = container; this.onTick = onTick; this.clock = new PlaybackClock(); this.now = 0; instance = this;
    }
    async loadMotion(motion) { this.clock.load(motion.clip.frames / motion.clip.fps); return true; }
    setView(view) { this.view = view; }
    setSpeed(speed) { this.clock.setSpeed(speed, 0); }
    seek(time) { this.clock.seek(time, this.now); this.tick(); }
    play() { this.clock.play(this.now); this.tick(); }
    pause() { this.clock.pause(this.now); this.tick(); }
    tick(now = this.now) {
      this.now = now;
      this.time = this.clock.time(now);
      this.onTick({ time: this.time, duration: this.clock.duration, playing: this.clock.playing });
    }
    dispose() {}
  }
  const clip = { id: 'id', fps: 30, frames: items.at(-1).output_frame_range[1], composition: { items } };
  const mount = vm.runInNewContext(source, { MotionStage, signingCamera: () => ({}), document: { createElement: () => new Element() },
    fetch: async () => ({ ok: true, json: async () => ({ clip, sha256: 'hash' }) }), Event, console });
  const controller = new AbortController();
  let ready = false;
  root.addEventListener('csl-motion-ready', () => { ready = root.dataset.state === 'ready'; });
  await mount(root, { path: '/motion', id: 'id', sha256: 'hash', glosses: items.map(item => item.gloss) },
    { play: '播放', pause: '暂停', gloss: 'Gloss', fullSentence: '整句', adjacentPair: '相邻两词' }, controller.signal);
  return { instance, stageEl, elements, angles, focuses, controller, root, ready };
}

const repeatedWords = [
  { gloss: '我', output_frame_range: [0, 9] },
  { gloss: '想', output_frame_range: [15, 24] },
  { gloss: '我', output_frame_range: [30, 42] },
];

test('repeated Gloss positions select and loop independently with a separate current marker', async () => {
  const { instance, elements } = await setup({ items: repeatedWords });
  const [options, row] = elements.gloss.children;
  const [full] = options.children;
  const [first, second, last] = row.children;
  assert.equal(full.getAttribute('aria-pressed'), 'true');
  assert.equal(first.textContent, last.textContent);
  assert.notEqual(first.getAttribute('aria-label'), last.getAttribute('aria-label'));
  first.fire('click');
  assert.equal(first.getAttribute('aria-pressed'), 'true');
  assert.equal(first.dataset.current, 'true');
  instance.tick(300);
  assert.equal(instance.time, .15);
  instance.tick(605);
  assert.equal(instance.time, 0);
  last.fire('click');
  assert.equal(first.getAttribute('aria-pressed'), 'false');
  assert.equal(last.getAttribute('aria-pressed'), 'true');
  assert.equal(last.dataset.current, 'true');
  assert.equal(instance.time, 1);
  instance.tick(1505);
  assert.equal(instance.time, 1);
  assert.equal(instance.clock.playing, true, 'the last word loops even when the stage reaches the end');
  elements.play.fire('click');
  assert.equal(instance.clock.playing, false);
  assert.equal(last.getAttribute('aria-pressed'), 'true');
  assert.equal(second.dataset.current, 'false');
});

test('pair mode plays the authentic in-between frames and full playback clears the loop', async () => {
  const { instance, elements } = await setup({ items: repeatedWords });
  const [options, row] = elements.gloss.children;
  const [full, pair] = options.children;
  const [first, second, last] = row.children;
  pair.fire('click');
  assert.equal(pair.getAttribute('aria-pressed'), 'true');
  assert.equal(first.getAttribute('aria-pressed'), 'true');
  assert.equal(second.getAttribute('aria-pressed'), 'true');
  instance.tick(800);
  assert.equal(instance.time, .4);
  assert.ok([first, second, last].every(button => button.dataset.current === 'false'));
  instance.tick(1250);
  assert.equal(second.dataset.current, 'true');
  last.fire('click');
  assert.equal(instance.time, .5);
  assert.equal(second.getAttribute('aria-pressed'), 'true');
  assert.equal(last.getAttribute('aria-pressed'), 'true');
  pair.fire('click');
  assert.equal(pair.getAttribute('aria-pressed'), 'false');
  assert.equal(last.getAttribute('aria-pressed'), 'true');
  assert.equal(instance.time, 1);
  full.fire('click');
  assert.equal(full.getAttribute('aria-pressed'), 'true');
  assert.ok(row.children.every(button => button.getAttribute('aria-pressed') === 'false'));
  instance.tick(4650);
  assert.equal(instance.clock.playing, false);
  assert.equal(instance.time, 1.4);
  assert.equal(last.dataset.current, 'true');
});

test('review opens the exact token requested during mount or through a ready player event', async () => {
  const { instance, elements, root, ready } = await setup({ items: repeatedWords, pendingIndex: 2 });
  assert.equal(ready, true);
  assert.equal(root.dataset.cslPendingSegment, undefined);
  assert.equal(instance.time, 1);
  root.fire('select-csl-segment', { detail: { index: 0 } });
  assert.equal(instance.time, 0);
  assert.equal(elements.gloss.children[1].children[0].getAttribute('aria-pressed'), 'true');
  root.fire('select-csl-segment', { detail: { index: 150 } });
  assert.equal(instance.time, 0);
});

test('a single Gloss exposes normal play without a redundant segment chooser', async () => {
  const { instance, elements } = await setup();
  assert.equal(elements.gloss.hidden, true);
  elements.play.fire('click');
  assert.equal(instance.clock.playing, true);
  instance.tick(1500);
  assert.equal(instance.clock.playing, false);
  assert.equal(instance.time, 2 / 3);
});

test('CSL starts at the selected slower rate and keeps speed changes available', async () => {
  const { instance, elements } = await setup();
  assert.equal(instance.clock.speed, .5);
  instance.clock.play(0);
  assert.equal(instance.clock.time(1000), .5);
  assert.equal(instance.clock.playing, true);
  assert.equal(instance.clock.time(1400), 2 / 3);
  assert.equal(instance.clock.playing, false);
  for (const rate of [.4, .3]) {
    elements.speed.value = String(rate); elements.speed.fire('change');
    assert.equal(instance.clock.speed, rate);
  }
});

test('drag rotates continuously without changing playback and preset/reset remain usable', async () => {
  const { instance, stageEl, angles, focuses, elements, controller } = await setup();
  stageEl.fire('pointerdown', { pointerId: 1, button: 0, clientX: 100 });
  stageEl.fire('pointermove', { pointerId: 1, clientX: 160 });
  assert.notEqual(instance.cameraAngle, 0);
  assert.equal(instance.time, 0);
  assert.ok(angles.every(button => button.getAttribute('aria-pressed') === 'false'));
  stageEl.fire('pointerup', { pointerId: 1 });
  focuses[1].fire('click');
  assert.equal(instance.view, 'hands');
  focuses[2].fire('click');
  assert.equal(instance.framing, 'leftHand');
  assert.equal(focuses[2].getAttribute('aria-pressed'), 'true');
  angles[1].fire('click');
  assert.equal(instance.framing, 'leftHand');
  focuses[3].fire('click');
  assert.equal(instance.framing, 'rightHand');
  assert.equal(angles[1].getAttribute('aria-pressed'), 'true');
  elements.reset.fire('click');
  assert.equal(instance.cameraAngle, 0);
  assert.equal(instance.view, 'front');
  controller.abort();
});

test('hand camera follows a changing target and contains the hand at steep viewing angles', () => {
  const aspect = .75;
  const hand = [[.15, 1.28, .08], [.26, 1.42, .16], [.1, 1.32, -.08]];
  const tolerance = 1e-9;
  for (const angle of [0, .71, -.71, Math.PI / 2, Math.PI]) {
    const pose = trackedHandCamera(hand, aspect, angle);
    const moved = trackedHandCamera(hand.map(([x,y,z]) => [x+.18,y-.19,z+.07]), aspect, angle);
    assert.ok(Math.abs(moved.centerX-pose.centerX-.18)<tolerance);
    assert.ok(Math.abs(moved.centerY-pose.centerY+.19)<tolerance);
    assert.ok(Math.abs(moved.centerZ-pose.centerZ-.07)<tolerance);
    const tangent = Math.tan(34 * Math.PI / 360);
    for (const [x,y,z] of hand) {
      const dx=x-pose.centerX, dz=z-pose.centerZ;
      const headOn = Math.sin(angle)*dx + Math.cos(angle)*dz;
      const sideways = Math.cos(angle)*dx - Math.sin(angle)*dz;
      assert.ok(Math.abs(sideways)<(pose.distance-headOn)*tangent*aspect);
      assert.ok(Math.abs(y-pose.centerY)<(pose.distance-headOn)*tangent);
    }
  }
});

test('both courses expose the same teaching speeds in every interface language', async () => {
  const code = await readFile(new URL('course-world.js', frontend), 'utf8');
  const context = vm.createContext({
    SIGNBRIDGE_COURSES: { csl: { example: {} } }, location: { hostname: 'localhost' },
    localStorage: { getItem: () => null }, locale: 'zh-CN',
    currentLesson: () => ({ sentence_id: 'example', gloss: '你好' }),
    esc: value => String(value), ico: () => '',
  });
  vm.runInContext(code, context);
  for (const [locale, normal, slow, slower] of [
    ['zh-CN', '正常', '慢速', '更慢'],
    ['en', 'Normal', 'Slow', 'Slower'],
    ['pt-BR', 'Normal', 'Lento', 'Mais lento'],
  ]) {
    context.locale = locale;
    for (const expression of ["learningCourse = 'csl'; courseMotionCard()", "learningCourse = 'libras'; courseMotionCard({term: {vlibrasGloss: 'OLA'}})"]) {
      const markup = vm.runInContext(expression, context);
      assert.match(markup, new RegExp(`<option value="\\.5" selected>${normal}</option>`));
      assert.match(markup, new RegExp(`<option value="\\.4">${slow}</option>`));
      assert.match(markup, new RegExp(`<option value="\\.3">${slower}</option>`));
      assert.doesNotMatch(markup, /<option value="(?:1|\.75)"/);
      for (const id of ['leftHand', 'rightHand']) {
        assert.equal(markup.includes(`data-motion-focus="${id}"`), expression.includes("'csl'"));
      }
    }
  }
});
