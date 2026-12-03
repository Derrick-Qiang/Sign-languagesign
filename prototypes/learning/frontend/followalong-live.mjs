import { LiveFrameCapture } from './assets/practice/realtime-capture.mjs';
import { RealtimeClient } from './assets/practice/realtime-client.mjs';

export async function startPracticeRecognition({ video, course, referenceId, signal, update }) {
  if (signal.aborted) return;
  try {
    if (course === 'csl') await startCsl(video, signal, update);
    else await startLibras(video, referenceId, signal, update);
  } catch {
    if (!signal.aborted) update('unavailable');
  }
}

async function startCsl(video, signal, update) {
  const endpoint = new URL('/v3/realtime', location.origin);
  const response = await fetch(endpoint, { signal, cache: 'no-store' });
  if (!response.ok) throw new Error('CSL recognition is unavailable');
  const capability = await response.json();
  if (signal.aborted) return;
  if (!capability.enabled || !capability.ready) throw new Error('CSL recognition is unavailable');
  if (capability.busy) {
    update('busy');
    return;
  }
  endpoint.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';

  const client = new RealtimeClient({ url: endpoint.href, onUpdate: reading => {
    if (signal.aborted) return;
    if (reading.status === 'error') {
      capture.stop();
      update('unavailable');
    } else if (reading.status === 'stopped' && capture.active) {
      capture.stop();
      update('ended');
    } else if (reading.status === 'running') {
      const words = reading.words.map(word => word.text);
      const segment = reading.wordSegments.at(-1)?.glosses;
      update('connected', words.length ? words : segment ?? [], reading.words.some(word => word.status === 'partial'));
    }
  } });
  const capture = new LiveFrameCapture({ video, onFrame: frame => client.sendFrame(frame), onPreview: canvas => {
    // Keep both hands in wide camera frames. The transport uses a square JPEG.
    const { width, height } = canvas;
    const scale = Math.min(width / video.videoWidth, height / video.videoHeight);
    const w = video.videoWidth * scale, h = video.videoHeight * scale;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#000';
    ctx.fillRect(0, 0, width, height);
    ctx.drawImage(video, (width - w) / 2, (height - h) / 2, w, h);
  }, onError: () => {
    client.stop();
    if (!signal.aborted) update('unavailable');
  } });
  signal.addEventListener('abort', () => {
    capture.stop();
    client.stop();
  }, { once: true });
  const fps = 10;
  try {
    await client.start({ fps, source: { kind: 'camera', label: 'Lesson practice' } });
    if (signal.aborted) return;
    client.noteCaptureStart();
    capture.start({ fps, region: { x: 0, y: 0, width: 1, height: 1 } });
  } catch (error) {
    capture.stop();
    if (!signal.aborted) client.stop();
    throw error;
  }
}

const LIBRAS_FPS = 15;
const LIBRAS_WINDOW_FRAMES = 36;
const LIBRAS_INTERVAL_MS = 900;

async function startLibras(video, referenceId, signal, update) {
  if (referenceId == null) {
    update('unsupported');
    return;
  }
  const response = await fetch('/local/libras-live', { signal, cache: 'no-store' });
  if (!response.ok) throw new Error('Libras recognition is unavailable');
  const capability = await response.json();
  if (signal.aborted) return;
  if (capability.status === 'busy' && !capability.available) {
    update('busy');
    return;
  }
  if (!capability.available) throw new Error('Libras recognition is unavailable');
  if (!capability.labels.some(label => label.referenceId === referenceId)) {
    update('unsupported');
    return;
  }

  const frame = document.createElement('canvas');
  const scale = Math.min(1, 512 / Math.max(video.videoWidth, video.videoHeight));
  frame.width = Math.round(video.videoWidth * scale);
  frame.height = Math.round(video.videoHeight * scale);
  const context = frame.getContext('2d');
  const frames = [];
  let lastFrameTime = -1;
  let nextWindow = 0;
  let pending = false;
  update('connected', []);
  const timer = setInterval(() => {
    if (signal.aborted || video.readyState < 2 || video.currentTime === lastFrameTime) return;
    lastFrameTime = video.currentTime;
    context.drawImage(video, 0, 0, frame.width, frame.height);
    frames.push(frame.toDataURL('image/jpeg', .72).split(',')[1]);
    if (frames.length > LIBRAS_WINDOW_FRAMES) frames.shift();
    if (pending || frames.length < LIBRAS_WINDOW_FRAMES || performance.now() < nextWindow) return;
    pending = true;
    nextWindow = performance.now() + LIBRAS_INTERVAL_MS;
    submitLibrasWindow(frames, signal, update).catch(() => {
      if (signal.aborted) return;
      clearInterval(timer);
      update('unavailable');
    }).finally(() => { pending = false; });
  }, 1000 / LIBRAS_FPS);
  signal.addEventListener('abort', () => {
    clearInterval(timer);
    frames.length = 0;
  }, { once: true });
}

async function submitLibrasWindow(frames, signal, update) {
  const response = await fetch('/local/libras-live/windows', {
    signal, method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ frames, fps: LIBRAS_FPS }),
  });
  if (signal.aborted) return;
  if (!response.ok && response.status !== 429) throw new Error('Libras window could not be processed');
  if (response.status === 429) {
    update('busy');
    return;
  }
  const result = await response.json();
  if (signal.aborted) return;
  if (result.status === 'recognized' && typeof result.text === 'string' && result.text.trim()) {
    update('connected', [result.text]);
  } else if (result.status === 'unavailable') {
    throw new Error('Libras recognition is unavailable');
  } else {
    update(result.status === 'busy' ? 'busy' : 'uncertain', []);
  }
}
