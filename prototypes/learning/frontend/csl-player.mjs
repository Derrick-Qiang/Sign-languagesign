import { MotionStage } from './animation/static/stage.js';
import { signingCamera, trackedHandCamera } from './animation/static/player-core.mjs';

const oblique = Math.atan2(0.65, 0.76);
const angles = { front: 0, left: -oblique, right: oblique };
const framings = ['full', 'hands', 'leftHand', 'rightHand'];

class CourseMotionStage extends MotionStage {
  cameraAngle = 0;
  framing = 'full';

  setCamera(angle, focus) {
    this.cameraAngle = typeof angle === 'number' ? angle : angles[angle];
    this.framing = focus;
    this.setView(focus === 'full' ? 'front' : 'hands');
  }

  cameraFor(aspect) {
    if (this.framing !== 'full' && this.track) {
      const rig = this.originalModel.visible ? this.originalRig : this.rig;
      const sides = this.framing === 'hands' ? ['left', 'right'] : [this.framing === 'leftHand' ? 'left' : 'right'];
      const vector = this.camera.position.clone();
      const points = [];
      for (const side of sides) {
        for (const [name, bone] of Object.entries(rig.bones)) {
          if (name.startsWith(side) && /Hand$|Thumb|Index|Middle|Ring|Little/.test(name)) {
            points.push(bone.getWorldPosition(vector).toArray());
          }
        }
        const wrist = rig.bones[`${side}Hand`].getWorldPosition(vector).clone();
        points.push(wrist.lerp(rig.bones[`${side}LowerArm`].getWorldPosition(vector), .22).toArray());
      }
      const frame = trackedHandCamera(points, aspect, this.cameraAngle, this.camera.fov);
      this.applyOrbit(frame, aspect);
      return;
    }
    if (!this.cameraAngle) return super.cameraFor(aspect);

    const bounds = this.view === 'hands' && this.handBounds ? this.handBounds : this.bounds;
    const { centerX, centerY, centerZ, distance } = bounds
      ? signingCamera(bounds, aspect)
      : { centerX: 0, centerY: 1.4, centerZ: 0, distance: 2.1 };
    const radius = distance * (1 + 0.15 * Math.min(1, Math.abs(Math.sin(this.cameraAngle)) / Math.sin(oblique)));
    this.applyOrbit({centerX, centerY, centerZ, distance: radius}, aspect);
  }

  applyOrbit({centerX, centerY, centerZ, distance}, aspect) {
    this.camera.aspect = aspect;
    this.camera.position.set(
      centerX + distance * Math.sin(this.cameraAngle),
      centerY,
      centerZ + distance * Math.cos(this.cameraAngle),
    );
    this.camera.lookAt(centerX, centerY, centerZ);
    this.camera.updateProjectionMatrix();
  }
}

function formatTime(seconds) {
  const tenths = Math.floor(seconds * 10);
  const minutes = Math.floor(tenths / 600);
  const remainder = ((tenths % 600) / 10).toFixed(1).padStart(4, '0');
  return minutes + ':' + remainder;
}

export async function mountCslPlayer(root, record, strings, signal) {
  const status = root.querySelector('[data-motion-status]');
  const controls = root.querySelector('[data-motion-controls]');
  const play = root.querySelector('[data-motion-play]');
  const seek = root.querySelector('[data-motion-time]');
  const elapsed = root.querySelector('[data-motion-elapsed]');
  const glossList = root.querySelector('[data-motion-gloss]');
  const speed = root.querySelector('[data-motion-speed]');
  const views = [...root.querySelectorAll('[data-view]')];
  const angleControls = [...root.querySelectorAll('button[data-motion-angle]')];
  const focusControls = [...root.querySelectorAll('button[data-motion-focus]')];
  const cameraReset = root.querySelector('button[data-motion-reset]');
  let stage;
  let angle = 'front';
  let focus = 'full';
  let segments = [];
  let selection = null;
  let repeating = false;
  let fullButton;
  let pairButton;
  let mounted = false;
  let pendingIndex;
  let playhead = 0;
  signal.addEventListener('abort', () => {
    stage?.dispose();
    stage?.renderer?.forceContextLoss();
  }, { once: true });

  function tick({ time, duration, playing }) {
    if (signal.aborted) return;
    if (repeating && time >= selection.end) {
      stage.seek(selection.start);
      if (!playing) stage.play();
      return;
    }
    playhead = time;
    if (seek.max !== String(duration)) seek.max = duration;
    seek.value = time;
    const timeLabel = formatTime(time) + ' / ' + formatTime(duration);
    if (elapsed.textContent !== timeLabel) elapsed.textContent = timeLabel;
    if (play.dataset.playing !== String(playing)) play.dataset.playing = String(playing);
    const label = playing ? strings.pause : strings.play;
    if (play.textContent !== label) play.textContent = label;
    for (const { button, start, end } of segments) {
      const current = time >= start && (time < end || (time === duration && end === duration));
      if (button.dataset.current !== String(current)) {
        button.dataset.current = String(current);
        button.setAttribute('aria-current', current ? 'step' : 'false');
      }
    }
  }

  function setSelection(next) {
    selection = next;
    repeating = false;
    fullButton?.setAttribute('aria-pressed', String(selection === null));
    pairButton?.setAttribute('aria-pressed', String(Boolean(selection?.paired)));
    segments.forEach(({ button }, index) => {
      button.setAttribute('aria-pressed', String(Boolean(selection && index >= selection.first && index <= selection.last)));
    });
  }

  function playFromStart() {
    stage.seek(selection?.start ?? 0);
    repeating = selection !== null;
    if (play.dataset.playing !== 'true') stage.play();
  }

  function selectGloss(index, paired = false) {
    if (segments.length > 1) {
      const first = paired ? Math.min(index, segments.length - 2) : index;
      const last = paired ? first + 1 : first;
      setSelection({ index, first, last, paired, start: segments[first].start, end: segments[last].end });
    }
    playFromStart();
  }

  function validIndex(index) {
    return Number.isInteger(index) && index >= 0 && index < record.glosses.length;
  }
  root.addEventListener('select-csl-segment', event => {
    const index = event.detail?.index;
    if (!validIndex(index)) return;
    if (mounted) selectGloss(index);
    else pendingIndex = index;
  }, { signal });

  try {
    const response = await fetch(record.path, { signal });
    if (!response.ok) throw new Error('Motion unavailable');
    const motion = await response.json();
    if (signal.aborted) return;
    const { clip, sha256 } = motion;
    const items = clip.composition.items;
    if (clip.id !== record.id || sha256 !== record.sha256
        || motion.display_repair?.sha256 !== record.displayRepairSha256
        || items.length !== record.glosses.length
        || items.some((item, index) => item.gloss !== record.glosses[index])) {
      throw new Error('Unexpected chapter motion identity');
    }

    stage = new CourseMotionStage(root.querySelector('[data-stage]'), tick);
    const loaded = await stage.loadMotion(motion, clip.id, () => !signal.aborted, sha256);
    if (!loaded || signal.aborted) return;
    stage.setSpeed(Number(speed.value));

    glossList.hidden = items.length <= 1;
    if (!glossList.hidden) {
      function createButton(text) {
        const button = document.createElement('button');
        button.className = 'gloss';
        button.type = 'button';
        button.textContent = text;
        return button;
      }

      segments = items.map((item, index) => {
        const [start, end] = item.output_frame_range.map(frame => frame / clip.fps);
        const button = createButton(item.gloss);
        button.lang = 'zh-Hans';
        button.title = start.toFixed(2) + '–' + end.toFixed(2) + ' s';
        button.dataset.cslGlossIndex = String(index);
        button.setAttribute('aria-label', strings.glossSegment?.(item.gloss, index + 1) ?? `${index + 1}. ${item.gloss}`);
        button.addEventListener('click', () => selectGloss(index, selection?.paired), { signal });
        return { button, start, end };
      });
      fullButton = createButton(strings.fullSentence ?? 'Full sentence');
      fullButton.dataset.cslSegmentFull = '';
      fullButton.addEventListener('click', () => {
        setSelection(null);
        playFromStart();
      }, { signal });
      pairButton = createButton(strings.adjacentPair ?? 'Adjacent pair');
      pairButton.dataset.cslSegmentPair = '';
      pairButton.addEventListener('click', () => {
        const next = segments.findIndex(({ end }) => playhead < end);
        const index = selection?.index ?? (next < 0 ? segments.length - 1 : next);
        selectGloss(index, !selection?.paired);
      }, { signal });

      const options = document.createElement('div');
      options.className = 'csl-segment-options';
      options.replaceChildren(fullButton, pairButton);
      const tokens = document.createElement('div');
      tokens.className = 'csl-segment-tokens';
      tokens.setAttribute('role', 'group');
      tokens.setAttribute('aria-label', strings.gloss);
      tokens.replaceChildren(...segments.map(({ button }) => button));
      glossList.replaceChildren(options, tokens);
      setSelection(null);
    }
    play.addEventListener('click', () => {
      if (play.dataset.playing === 'true') {
        repeating = false;
        stage.pause();
      } else {
        repeating = selection !== null;
        if (selection && (playhead < selection.start || playhead >= selection.end)) {
          stage.seek(selection.start);
        }
        stage.play();
      }
    }, { signal });
    seek.addEventListener('input', () => {
      const time = Number(seek.value);
      if (selection && (time < selection.start || time >= selection.end)) setSelection(null);
      stage.seek(time);
    }, { signal });
    speed.addEventListener('change', () => stage.setSpeed(Number(speed.value)), { signal });
    function updateCamera(nextAngle, nextFocus) {
      angle = nextAngle;
      focus = nextFocus;
      stage.setCamera(angle, focus);
      for (const button of angleControls) button.setAttribute('aria-pressed', String(button.dataset.motionAngle === angle));
      for (const button of focusControls) button.setAttribute('aria-pressed', String(button.dataset.motionFocus === focus));
    }
    for (const button of angleControls) {
      if (!Object.hasOwn(angles, button.dataset.motionAngle)) continue;
      button.addEventListener('click', () => updateCamera(button.dataset.motionAngle, focus), { signal });
    }
    for (const button of focusControls) {
      if (!framings.includes(button.dataset.motionFocus)) continue;
      button.addEventListener('click', () => updateCamera(angle, button.dataset.motionFocus), { signal });
    }
    cameraReset?.addEventListener('click', () => updateCamera('front', 'full'), { signal });
    const stageElement = root.querySelector('[data-stage]');
    let drag = null;
    stageElement.addEventListener('pointerdown', event => {
      if (event.button !== 0 || drag) return;
      drag = { id: event.pointerId, x: event.clientX, angle: stage.cameraAngle };
      stageElement.setPointerCapture(event.pointerId);
      stageElement.classList.add('is-dragging');
    }, { signal });
    stageElement.addEventListener('pointermove', event => {
      if (!drag || event.pointerId !== drag.id) return;
      updateCamera(drag.angle - (event.clientX - drag.x) * 0.01, focus);
    }, { signal });
    const endDrag = event => {
      if (!drag || event.pointerId !== drag.id) return;
      if (stageElement.hasPointerCapture(event.pointerId)) stageElement.releasePointerCapture(event.pointerId);
      drag = null;
      stageElement.classList.remove('is-dragging');
    };
    stageElement.addEventListener('pointerup', endDrag, { signal });
    stageElement.addEventListener('pointercancel', endDrag, { signal });
    stageElement.addEventListener('lostpointercapture', () => { drag = null; stageElement.classList.remove('is-dragging'); }, { signal });
    for (const view of views) {
      view.addEventListener('click', () => {
        const preset = view.dataset.view;
        updateCamera(preset === 'side' ? 'right' : 'front', preset === 'hands' ? 'hands' : 'full');
        for (const button of views) button.setAttribute('aria-pressed', String(button === view));
      });
    }
    stage.seek(0);
    status.hidden = true;
    root.querySelector('[data-motion-fallback]').hidden = true;
    controls.hidden = false;
    root.dataset.state = 'ready';
    mounted = true;
    const queued = root.dataset.cslPendingSegment;
    delete root.dataset.cslPendingSegment;
    const index = pendingIndex ?? (queued?.trim() ? Number(queued) : NaN);
    if (validIndex(index)) selectGloss(index);
    root.dispatchEvent(new Event('csl-motion-ready'));
  } catch (error) {
    if (signal.aborted) return;
    stage?.dispose();
    root.dataset.state = 'error';
    status.textContent = strings.motionError;
    console.warn('Unable to load the course motion.', error);
  }
}
