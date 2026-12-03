import { LiveFrameCapture } from './assets/practice/realtime-capture.mjs';
import { LIVE_PROTOCOL, RealtimeClient } from './assets/practice/realtime-client.mjs';
import { fullRegion, squareCropRect } from './assets/practice/selection.mjs';

const PRACTICE_FPS = 16;
const PRACTICE_REGION = fullRegion();
const MAX_TAKE_SECONDS = 15;
const HEALTH_TIMEOUT_MS = 6000;
const FINISH_TIMEOUT_MS = 10_000;
const MAX_WORDS = 128;
const POSE_LOSS_NOTICE_SECONDS = .35;
const TIME_EPSILON = 1e-6;

function practiceSocketUrl() {
  const endpoint = new URL('/local/practice/csl/live', location.origin);
  endpoint.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  return endpoint.href;
}

class PracticeRealtimeClient extends RealtimeClient {
  constructor(options, onEvent) {
    super(options);
    this.onEvent = onEvent;
  }

  receive(message) {
    const previous = this.lastSequence;
    const previousSegment = this.wordSegments.at(-1);
    super.receive(message);
    // Reuse the protocol, session, epoch and sequence validation in the
    // realtime client before consuming course-specific evidence.
    if (message.type === 'error' || (previous !== this.lastSequence && message.sequence === this.lastSequence
      && message.session_id === this.sessionId)) {
      this.onEvent(message, message.type === 'word_segment' && this.wordSegments.at(-1) !== previousSegment);
    }
  }
}

export function practiceCameraCrop(width, height) {
  return squareCropRect(PRACTICE_REGION, width, height);
}

function practicePose(points, frame) {
  if (!Array.isArray(points) || points.length !== 63) return null;
  const { crop, width, height } = frame;
  return points.map(point => {
    if (!Array.isArray(point) || point.length < 3 || !point.slice(0, 3).every(Number.isFinite)) return null;
    const [x, y, score] = point;
    return [(crop.x + x * crop.side) / width, (crop.y + y * crop.side) / height, score];
  });
}

function textValue(value) {
  return typeof value === 'string' && value.trim() && value.length <= 128;
}

function timeInTake(time, take) {
  return Number.isFinite(time) && time >= take.start - TIME_EPSILON && time <= take.end + TIME_EPSILON;
}

export class CslPracticeLive {
  constructor({ video, url = practiceSocketUrl(), fps = PRACTICE_FPS, onUpdate = () => {},
    fetcher = (...args) => fetch(...args), makeSocket, captureOptions,
    setTimer = (callback, ms) => setTimeout(callback, ms), clearTimer = timer => clearTimeout(timer) }) {
    Object.assign(this, { video, fps, onUpdate, fetcher, setTimer, clearTimer });
    this.status = 'idle';
    this.health = new AbortController();
    this.frameTimes = new Map();
    this.origin = null;
    this.lastMediaTime = null;
    this.take = null;
    this.closed = false;

    this.client = new PracticeRealtimeClient({ url, makeSocket, onUpdate: reading => {
      if (reading.status === 'error') queueMicrotask(() => {
        if (this.client.status === 'error') this.fail();
      });
    } }, (message, acceptedSegment) => this.receive(message, acceptedSegment));
    this.capture = new LiveFrameCapture({ ...captureOptions, video,
      onFrame: frame => this.sendFrame(frame), onError: () => this.fail() });
  }

  start() {
    return this.opening ??= this.open();
  }

  async open() {
    if (this.closed) return false;
    this.setStatus('connecting');
    try {
      const health = await this.checkHealth();
      if (this.closed) return false;
      if (!health.ready || health.enabled === false) throw new Error('CSL recognition unavailable');
      if (health.busy) {
        this.fail('busy');
        return false;
      }
      const ready = await this.client.start({ fps: this.fps, source: { kind: 'camera', label: 'CSL lesson practice' } });
      if (this.closed || this.client.status !== 'running') return false;
      this.modelId = ready.capabilities?.slrt_model_id ?? null;
      const { videoWidth: width, videoHeight: height } = this.video;
      this.imageFrame = { crop: practiceCameraCrop(width, height), width, height };
      this.client.noteCaptureStart();
      this.capture.start({ fps: this.fps, region: PRACTICE_REGION, mediaClock: true });
      if (!this.capture.active) return false;
      this.setStatus(this.finishing ? 'finishing' : this.take ? 'recording' : 'ready');
      return true;
    } catch {
      this.fail();
      return false;
    }
  }

  async checkHealth() {
    const timer = this.setTimer(() => this.health.abort(), HEALTH_TIMEOUT_MS);
    try {
      const response = await this.fetcher('/v3/realtime', { cache: 'no-store', signal: this.health.signal });
      if (!response.ok) throw new Error('CSL recognition health check failed');
      return await response.json();
    } finally {
      this.clearTimer(timer);
    }
  }

  begin(mediaTime) {
    if (this.closed || !['connecting', 'ready'].includes(this.status) || !Number.isFinite(mediaTime) || mediaTime < 0) return false;
    this.take = { start: mediaTime, end: mediaTime + MAX_TAKE_SECONDS, interrupted: false,
      sentTimes: [], poses: new Map(), preview: new Map(), segments: new Map(), resetTimes: [] };
    this.setStatus('recording');
    return true;
  }

  discard() {
    if (this.closed || this.finishing || !this.take) return;
    this.take = null;
    if (this.status === 'recording') this.setStatus(this.capture.active ? 'ready' : 'connecting');
  }

  finish(mediaTime, { interrupted = false } = {}) {
    if (this.finishing) return this.finishing;
    if (this.closed || !this.take) return Promise.resolve({ status: this.status === 'busy' ? 'busy' : 'unavailable' });
    const end = Number.isFinite(mediaTime) ? mediaTime : this.lastMediaTime ?? this.take.start;
    this.take.interrupted ||= interrupted || end > this.take.end + TIME_EPSILON;
    this.take.end = Math.max(this.take.start, Math.min(end, this.take.end));
    if (['unavailable', 'busy'].includes(this.status)) return Promise.resolve(this.result(this.status));
    this.finishing = new Promise(resolve => { this.resolveFinish = resolve; });
    this.setStatus('finishing');
    this.finishTimer = this.setTimer(() => this.fail(), FINISH_TIMEOUT_MS);
    this.drain();
    return this.finishing;
  }

  async drain() {
    const opened = await this.opening;
    if (!this.resolveFinish || this.closed) return;
    if (!opened || !await this.capture.finish() || this.client.status !== 'running') return this.fail();
    if (this.resolveFinish && !this.closed) this.client.finish();
  }

  close() {
    if (this.closed) return;
    this.closed = true;
    this.health.abort();
    this.capture.stop();
    this.client.stop();
    this.settle({ status: 'unavailable' });
  }

  sendFrame({ mediaTime, ...wire }) {
    if (this.closed) return false;
    if (this.take && mediaTime > this.take.end + TIME_EPSILON) return true;
    if (!this.client.sendFrame(wire)) return false;
    this.origin ??= mediaTime - wire.timestamp;
    this.lastMediaTime = mediaTime;
    this.frameTimes.set(wire.index, mediaTime);
    if (this.frameTimes.size > Math.ceil(this.fps * (MAX_TAKE_SECONDS + 2))) {
      this.frameTimes.delete(this.frameTimes.keys().next().value);
    }
    if (this.take && timeInTake(mediaTime, this.take)) {
      this.take.sentTimes.push(mediaTime);
      this.notify();
    }
    return true;
  }

  clipWord(entry, take = this.take) {
    if (!take || this.origin === null || !textValue(entry?.gloss)) return null;
    const [start, end] = Array.isArray(entry.time_range) ? entry.time_range : [];
    if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) return null;
    const startTime = start + this.origin;
    const endTime = end + this.origin;
    if (endTime < take.start - TIME_EPSILON || startTime > take.end + TIME_EPSILON
      || (endTime <= take.start && startTime < take.start)) return null;
    const length = take.end - take.start;
    const candidates = Array.isArray(entry.candidates) ? entry.candidates.slice(0, 10)
      .filter(candidate => textValue(candidate?.gloss) && Number.isFinite(candidate.probability))
      .map(candidate => ({ text: candidate.gloss, score: candidate.probability })) : [];
    return { text: entry.gloss, start: Math.min(length, Math.max(0, startTime - take.start)),
      end: Math.min(length, Math.max(0, endTime - take.start)),
      score: Number.isFinite(entry.score) ? entry.score : null, candidates };
  }

  automaticSegmentEnd(message, words, take) {
    if (this.status !== 'recording' || message.interrupted !== false
        || !['pause', 'word_pause'].includes(message.reason)) return;
    const time = this.frameTimes.get(message.frame_end);
    if (!timeInTake(time, take) || this.origin === null || !words.length || words.length !== message.glosses.length) return;
    const start = take.start - this.origin;
    const end = time - this.origin;
    const inRecordedSegment = words.every((word, index) => {
      const [first, last] = Array.isArray(word?.time_range) ? word.time_range : [];
      return word?.gloss === message.glosses[index] && Number.isFinite(first) && Number.isFinite(last)
        && first >= start - TIME_EPSILON && last >= first && last <= end + TIME_EPSILON;
    });
    if (inRecordedSegment) return { time, glosses: [...message.glosses] };
  }

  receive(message, acceptedSegment) {
    if (this.closed) return;
    if (message.type === 'error') {
      this.fail(message.code === 'runtime_busy' ? 'busy' : 'unavailable');
      return;
    }
    if (message.type === 'summary') { this.summary = message; return; }
    if (message.type === 'finished') {
      this.capture.stop();
      if (this.resolveFinish) {
        const result = this.result('no_candidate');
        this.settle(result);
        this.setStatus(result.status === 'unavailable' ? 'unavailable' : 'complete');
      } else this.fail();
      return;
    }
    if (message.type === 'stopped') { this.fail(); return; }

    const take = this.take;
    if (message.type === 'pose') {
      const stamp = this.frameTimes.get(message.frame_index);
      if (!take || !timeInTake(stamp, take)) return;
      const points = practicePose(message.points, this.imageFrame);
      if (message.points !== null && points === null) return;
      take.poses.set(message.frame_index, { time: Math.max(0, stamp - take.start), points });
      if (points === null) {
        const previous = take.poseRejection;
        const since = previous && stamp - previous.last < POSE_LOSS_NOTICE_SECONDS ? previous.since : stamp;
        take.poseRejection = { since, last: stamp };
      } else take.poseRejection = null;
      this.notify();
      return;
    }
    if (!take) {
      if (message.type === 'ack' && this.status === 'ready') this.notify();
      return;
    }
    if (message.type === 'utterance_reset') {
      const stamp = this.frameTimes.get(message.frame_index);
      if (timeInTake(stamp, take)) take.resetTimes.push(stamp);
      take.preview.clear();
      take.segmentEnd = undefined;
    } else if (message.type === 'input_recovered' || (message.type === 'activity' && message.state === 'active')) {
      take.segmentEnd = undefined;
    } else if (message.type === 'word') {
      const id = `${message.utterance_id}:${message.event_id}`;
      if (message.status === 'retracted') take.preview.delete(id);
      else if (this.clipWord(message)) {
        take.preview.set(id, message);
        take.segmentEnd = undefined;
      }
    } else if (message.type === 'word_segment') {
      const words = Array.isArray(message.word_evidence) ? message.word_evidence.slice(0, MAX_WORDS) : [];
      if (acceptedSegment) take.segmentEnd = this.automaticSegmentEnd(message, words, take);
      if (words.some(word => this.clipWord(word))) {
        take.segments.set(message.utterance_id, { words, interrupted: message.interrupted === true });
      }
      for (const [id, word] of take.preview) if (word.utterance_id === message.utterance_id) take.preview.delete(id);
    } else return;
    this.notify();
  }

  result(status) {
    const take = this.take;
    const words = this.finalWords();
    const duration = take.end - take.start;
    const frames = [...take.poses.values()].filter(frame => frame.time <= duration + TIME_EPSILON)
      .sort((a, b) => a.time - b.time);
    const sent = take.sentTimes.filter(time => timeInTake(time, take)).length;
    const accepted = frames.filter(frame => frame.points !== null).length;
    // Only a zero window count proves that SLRT never ran, including during preroll.
    const sessionWindows = this.summary?.windows_processed ?? null;
    const interrupted = take.resetTimes.some(time => timeInTake(time, take)) || [...take.segments.values()]
      .some(segment => segment.interrupted && segment.words.some(word => this.clipWord(word)));
    let outcome = status;
    if (words.length) outcome = 'recognized';
    else if (status === 'no_candidate') {
      if (!sent) outcome = 'no_frames_sent';
      else if (!frames.length) outcome = 'no_frames_processed';
      else if (!accepted) outcome = 'pose_unavailable';
      else if (sessionWindows === 0) outcome = 'no_window';
    }
    return { status: outcome, model_id: this.modelId ?? null, words,
      interrupted: take.interrupted || interrupted || outcome === 'unavailable'
        || (sent > 0 && take.sentTimes[0] - take.start > .35),
      score_type: 'uncalibrated_mean_ensemble_probability', frames_sent: sent, frames_analyzed: frames.length,
      frames_with_pose: accepted, windows_analyzed: sessionWindows, pose: { layout: 'coco-wholebody-slrt-63', frames } };
  }

  finalWords() {
    if (!this.take) return [];
    return [...this.take.segments.values()].flatMap(segment => segment.words.map(word => this.clipWord(word)).filter(Boolean))
      .slice(0, MAX_WORDS);
  }

  fail(status = 'unavailable') {
    if (this.closed || ['unavailable', 'complete', 'busy'].includes(this.status)) return;
    const finishing = Boolean(this.resolveFinish);
    if (this.take) this.take.interrupted = true;
    this.capture.stop();
    this.client.stop();
    this.setStatus(status);
    if (finishing) this.settle(this.result(status));
  }

  settle(result) {
    this.clearTimer(this.finishTimer);
    const resolve = this.resolveFinish;
    this.resolveFinish = null;
    resolve?.(result);
  }

  setStatus(status) {
    this.status = status;
    this.notify();
  }

  notify() {
    if (this.closed) return;
    const take = this.take;
    const rejection = take?.poseRejection;
    const poseRejected = this.status === 'recording' && Boolean(rejection &&
      rejection.last - rejection.since + TIME_EPSILON >= POSE_LOSS_NOTICE_SECONDS);
    const words = this.finalWords().map(word => ({ ...word, status: 'final' }));
    if (take && ['recording', 'finishing'].includes(this.status)) {
      for (const entry of take.preview.values()) {
        const word = this.clipWord(entry);
        if (word) words.push({ ...word, status: entry.status === 'final' ? 'final' : 'partial' });
      }
    }
    this.onUpdate({ status: this.status, words, segmentEnd: this.status === 'recording' ? take?.segmentEnd : undefined,
      poseRejected, framesSent: take?.sentTimes.length ?? this.client.framesSent,
      framesProcessed: take?.poses.size ?? this.client.framesProcessed });
  }
}
