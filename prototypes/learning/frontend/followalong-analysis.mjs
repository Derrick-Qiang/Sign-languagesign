const HAND_EDGES = [
  [0, 1], [1, 2], [2, 3], [3, 4], [0, 5], [5, 6], [6, 7], [7, 8],
  [5, 9], [9, 10], [10, 11], [11, 12], [9, 13], [13, 14], [14, 15], [15, 16],
  [13, 17], [0, 17], [17, 18], [18, 19], [19, 20],
];
const SLRT_BODY_EDGES = [[0, 1], [0, 2], [1, 3], [2, 4], [5, 6], [5, 7], [7, 9], [6, 8], [8, 10]];
const HOLISTIC_BODY_EDGES = [
  [0, 2], [0, 5], [2, 7], [5, 8], [11, 12], [11, 13], [13, 15], [12, 14], [14, 16],
  [11, 23], [12, 24], [23, 24], [23, 25], [25, 27], [27, 29], [27, 31],
  [24, 26], [26, 28], [28, 30], [28, 32],
];

function pointGroup(color, start, count, edges) {
  return {
    color,
    points: Array.from({ length: count }, (_, index) => start + index),
    edges: edges.map(([from, to]) => [start + from, start + to]),
  };
}

const POSE_GROUPS = {
  'coco-wholebody-slrt-63': [
    { ...pointGroup('#ffdf70', 52, 11, SLRT_BODY_EDGES),
      points: Array.from({ length: 21 }, (_, index) => 42 + index) },
    pointGroup('#74f5df', 0, 21, HAND_EDGES),
    pointGroup('#a7c3ff', 21, 21, HAND_EDGES),
  ],
  'mediapipe-holistic-75': [
    pointGroup('#ffdf70', 0, 33, HOLISTIC_BODY_EDGES),
    pointGroup('#74f5df', 33, 21, HAND_EDGES),
    pointGroup('#a7c3ff', 54, 21, HAND_EDGES),
  ],
};

export function practicePointGroups(layout) {
  return POSE_GROUPS[layout] ?? [];
}

export function practiceFrameAt(frames, time, maxAge = 0.15) {
  // Draw the most recent sample, including missing samples, and never freeze landmarks across a gap.
  let low = 0;
  let high = frames.length;
  while (low < high) {
    const middle = Math.floor((low + high) / 2);
    if (frames[middle].time <= time + 0.001) low = middle + 1;
    else high = middle;
  }
  const frame = frames[low - 1];
  return frame?.points && time - frame.time <= maxAge ? frame : null;
}

export function mountPracticePose(video, canvas, toggle, pose) {
  const groups = practicePointGroups(pose?.layout);
  if (!groups.length || !pose.frames.some(frame => frame.points?.some(Boolean))) return () => {};
  const ctx = canvas.getContext('2d');
  // Whole-clip sampling produces wider intervals in longer recordings.
  const span = pose.frames.at(-1).time - pose.frames[0].time;
  const sampledClip = pose.sampling === 'uniform-clip' || pose.layout === 'mediapipe-holistic-75';
  const maxAge = sampledClip
    ? Math.min(0.55, Math.max(0.15, 1.2 * span / Math.max(1, pose.frames.length - 1))) : 0.15;
  let cleanupFrame;
  const listeners = new AbortController();
  const signal = listeners.signal;

  function draw(time = video.currentTime) {
    canvas.hidden = !toggle.checked;
    if (!toggle.checked) return;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    const pixelRatio = window.devicePixelRatio || 1;
    const pixelWidth = Math.round(width * pixelRatio);
    const pixelHeight = Math.round(height * pixelRatio);
    if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
      canvas.width = pixelWidth;
      canvas.height = pixelHeight;
    }
    ctx.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const frame = practiceFrameAt(pose.frames, time, maxAge);
    if (!frame || !video.videoWidth || !video.videoHeight) return;
    const scale = Math.min(width / video.videoWidth, height / video.videoHeight);
    const videoWidth = video.videoWidth * scale;
    const videoHeight = video.videoHeight * scale;
    const dx = (width - videoWidth) / 2;
    const dy = (height - videoHeight) / 2;
    const points = frame.points.map(point => {
      if (!point) return null;
      const [x, y, confidence] = point;
      if (!Number.isFinite(x) || !Number.isFinite(y) || x < 0 || x > 1 || y < 0 || y > 1 ||
          (Number.isFinite(confidence) && confidence < 0.30)) return null;
      return [dx + x * videoWidth, dy + y * videoHeight];
    });
    ctx.lineWidth = 2;
    ctx.lineCap = 'round';
    ctx.shadowColor = '#142c23';
    ctx.shadowBlur = 3;
    for (const group of groups) {
      ctx.strokeStyle = ctx.fillStyle = group.color;
      ctx.beginPath();
      for (const [from, to] of group.edges) {
        if (!points[from] || !points[to]) continue;
        ctx.moveTo(...points[from]);
        ctx.lineTo(...points[to]);
      }
      ctx.stroke();
      for (const index of group.points) {
        const point = points[index];
        if (!point) continue;
        ctx.beginPath();
        ctx.arc(point[0], point[1], 2, 0, 2 * Math.PI);
        ctx.fill();
      }
    }
  }

  function tick() {
    cleanupFrame?.();
    cleanupFrame = undefined;
    if (video.paused || video.ended || !toggle.checked) return;
    if (video.requestVideoFrameCallback) {
      const id = video.requestVideoFrameCallback((_, frame) => { draw(frame.mediaTime); tick(); });
      cleanupFrame = () => video.cancelVideoFrameCallback(id);
    } else {
      const id = requestAnimationFrame(() => { draw(); tick(); });
      cleanupFrame = () => cancelAnimationFrame(id);
    }
  }

  function refresh() { draw(); tick(); }
  for (const event of ['loadedmetadata', 'loadeddata', 'playing', 'seeking', 'seeked', 'pause', 'ended']) {
    video.addEventListener(event, refresh, { signal });
  }
  toggle.addEventListener('change', refresh, { signal });
  const resize = new ResizeObserver(() => draw());
  resize.observe(video);
  refresh();
  return () => { listeners.abort(); resize.disconnect(); cleanupFrame?.(); };
}
