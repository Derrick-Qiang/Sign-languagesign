/** Observe native frame metadata. Return an idempotent stop function or null when unavailable. */
export function observeVideoFrames(video, listener) {
  if (typeof video?.requestVideoFrameCallback !== 'function' || typeof video.cancelVideoFrameCallback !== 'function') return null;

  let active = true;
  let handle = null;

  function schedule() {
    try {
      handle = video.requestVideoFrameCallback(observe);
      return true;
    } catch {
      active = false;
      return false;
    }
  }

  function observe(observedAt, { mediaTime, presentedFrames }) {
    if (!active) return;
    handle = null;
    try {
      listener({ time: mediaTime, count: presentedFrames, observedAt });
    } finally {
      if (active) schedule();
    }
  }

  if (!schedule()) return null;
  return () => {
    if (!active) return;
    active = false;
    if (handle !== null) {
      try { video.cancelVideoFrameCallback(handle); } catch { /* A detached video can reject cancellation. */ }
      handle = null;
    }
  };
}
