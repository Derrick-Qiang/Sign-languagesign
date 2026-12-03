"""Bounded live-session worker; the worker alone owns native engine lifetime."""
from __future__ import annotations

import json
import queue
import threading
import time
from collections import deque
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from slbridge.realtime.protocol import MAX_SESSION_SECONDS, PROTOCOL, DecodedFrame
from slbridge.realtime.trace import SamplingTrace
from slbridge.recognition.runtime_contracts import CancellationToken

_FINISH = object()
_MAX_PENDING_BOUNDARIES = 8
_BOUNDARY_HISTORY = 64


@dataclass(frozen=True)
class _Boundary:
    request_id: int | None
    after_frame_index: int | None


class LiveSession:
    def __init__(self, *, source_epoch, engine_factory, queue_size=16, event_limit=256, on_done=None,
                 event_log_dir=None, sampling_trace=False):
        if type(queue_size) is not int or not 1 <= queue_size <= 128:
            raise ValueError('Live queue_size must be in [1,128]')
        if type(event_limit) is not int or not 16 <= event_limit <= 1024:
            raise ValueError('Invalid live event limit')
        self.session_id = uuid4().hex
        self.source_epoch = source_epoch
        self._factory, self._on_done = engine_factory, on_done
        self._event_log_path = (Path(event_log_dir) / f'live-{self.session_id}.jsonl'
                                if event_log_dir else None)
        self._event_file = None
        self.sampling_trace = (
            SamplingTrace(event_log_dir, session_id=self.session_id, source_epoch=source_epoch)
            if sampling_trace and event_log_dir else None
        )
        self._events = queue.Queue(maxsize=event_limit)
        self._lock = threading.RLock()
        self._input_ready = threading.Condition(self._lock)
        self._input = deque()
        self._frame_limit = queue_size
        self._queued_frames = self._queued_boundaries = 0
        self._last_received_frame = self._last_processed_frame = None
        self._boundary_requests = {}
        self._last_boundary_id = 0
        self._cancelled = threading.Event()
        self.cancellation = CancellationToken()
        self._done = threading.Event()
        self._finishing = False
        self._thread = None
        self.reason = None
        self._started = time.perf_counter()
        self._sequence = 0
        self._queue_ms = deque(maxlen=512)
        self._processing_ms = deque(maxlen=512)
        self._frames_completed = 0
        self.input_dropped = 0
        self._prepare_ms = None
        self._native_report = None
        self._report_at = 0.

    def performance(self):
        def summary(values):
            rows = sorted(values)
            def percentile(fraction):
                if not rows: return None
                position = (len(rows)-1)*fraction
                left = int(position); right = min(left+1,len(rows)-1)
                return rows[left]+(rows[right]-rows[left])*(position-left)
            return dict(count=len(rows), p50=percentile(.5), p95=percentile(.95),
                        max=max(rows) if rows else None)
        with self._lock:
            return dict(session_id=self.session_id, source_epoch=self.source_epoch,
                        reason=self.reason, running=self.is_running, prepare_ms=self._prepare_ms,
                        frames_completed=self._frames_completed, pending_frames=self.pending_frames,
                        input_dropped=self.input_dropped,
                        sample_limit=512, percentile_scope='last_512_completed_frames',
                        queue_ms=summary(self._queue_ms), processing_ms=summary(self._processing_ms),
                        native=deepcopy(self._native_report))

    def _snapshot_native(self, engine):
        # Metrics must never invalidate a good inference or conceal its failure.
        try:
            report = engine.performance() if callable(getattr(engine,'performance',None)) else None
            with self._lock: self._native_report = report
        except Exception:
            pass
        self._report_at = time.perf_counter()

    @property
    def is_running(self):
        return self._thread is not None and not self._done.is_set()

    @property
    def cancelled(self):
        return self._cancelled.is_set()

    @property
    def pending_frames(self):
        with self._lock:
            return self._queued_frames

    def start(self):
        if self._thread is not None:
            raise RuntimeError('Live session cannot be restarted')
        self._thread = threading.Thread(target=self._run, name='csl-live-session', daemon=True)
        self._thread.start()

    def emit(self, kind, /, **data):
        with self._lock:
            if self._cancelled.is_set() and kind not in {'error', 'stopped'}:
                return
            event = dict(data, type=kind, protocol=PROTOCOL, session_id=self.session_id,
                         source_epoch=self.source_epoch, sequence=self._sequence,
                         server_elapsed_ms=(time.perf_counter()-self._started)*1000)
            self._sequence += 1
            try:
                self._events.put_nowait(event)
            except queue.Full:
                self._cancelled.set()
                self.cancellation.cancel()
                self.reason = 'event_backpressure'
                self._discard_input()
                self._input_ready.notify_all()
                self._clear(self._events)
                error_event = dict(event, type='error', code=self.reason)
                self._events.put_nowait(error_event)
                if self.sampling_trace is not None:
                    self.sampling_trace.event(error_event)
                self._write_event(error_event)
            else:
                if self.sampling_trace is not None:
                    self.sampling_trace.event(event)
                self._write_event(event)

    def _write_event(self, event):
        if self._event_log_path is None or event['type'] == 'ack':
            return
        try:
            if self._event_file is None:
                self._event_log_path.parent.mkdir(parents=True, exist_ok=True)
                self._event_file = self._event_log_path.open('a', encoding='utf-8')
            self._event_file.write(json.dumps(event, ensure_ascii=False, default=str) + '\n')
            self._event_file.flush()
        except (OSError, TypeError, ValueError):
            self._event_file = None
            self._event_log_path = None

    def _close_event_log(self):
        with self._lock:
            file, self._event_file = self._event_file, None
        if file is not None:
            try:
                file.close()
            except OSError:
                pass

    @staticmethod
    def _clear(q):
        while True:
            try:q.get_nowait()
            except queue.Empty:return

    def submit(self, frame, *, decode_ms=None):
        if not isinstance(frame, DecodedFrame):
            raise ValueError('Live input requires a validated frame')
        with self._input_ready:
            trace = self.sampling_trace
            if trace is not None:
                trace.record('frame_ingress', frame_index=frame.packet.frame_index,
                             source_timestamp=frame.packet.timestamp, capture_ms=frame.capture_ms,
                             jpeg_decode_ms=decode_ms, queue_frames=self._queued_frames)
            if self._finishing or self._cancelled.is_set() or self._done.is_set():
                if trace is not None:
                    trace.record('frame_drop', frame_index=frame.packet.frame_index, reason='closed_input')
                return False
            self._last_received_frame = frame.packet.frame_index
            if self._queued_frames == self._frame_limit:
                self.input_dropped += 1
                # Only evict a frame from the open side of the newest boundary.
                # A later frame cannot take an accepted boundary or its prefix.
                oldest = len(self._input)
                for item, _ in reversed(self._input):
                    if isinstance(item, _Boundary):
                        break
                    oldest -= 1
                if oldest == len(self._input):
                    if trace is not None:
                        trace.record('frame_drop', frame_index=frame.packet.frame_index,
                                     reason='protect_pending_boundary')
                    return True  # Consumed at ingress, dropped behind the boundary.
                if trace is not None:
                    dropped, _ = self._input[oldest]
                    trace.record('frame_drop', frame_index=dropped.packet.frame_index,
                                 replaced_by=frame.packet.frame_index, reason='queue_evicted')
                del self._input[oldest]
                self._queued_frames -= 1
            self._input.append((frame, time.perf_counter()))
            self._queued_frames += 1
            self._input_ready.notify()
            return True

    def finish(self):
        with self._input_ready:
            self._finishing = True
            self._input_ready.notify()

    def boundary(self, request_id=None):
        with self._input_ready:
            if self._finishing or self._cancelled.is_set() or self._done.is_set():
                return False
            if request_id is not None:
                if request_id in self._boundary_requests:
                    receipt = self._boundary_requests[request_id]
                    if receipt is not None:
                        self.emit('boundary_ack', **receipt)
                    return True
                if request_id <= self._last_boundary_id:
                    self.emit('boundary_ack', request_id=request_id, status='rejected',
                              outcome='stale_request')
                    return False
            if self._queued_boundaries == _MAX_PENDING_BOUNDARIES:
                self.emit('boundary_ack', request_id=request_id, status='rejected',
                          outcome='queue_limit')
                return False
            if request_id is not None:
                if len(self._boundary_requests) == _BOUNDARY_HISTORY:
                    del self._boundary_requests[next(iter(self._boundary_requests))]
                self._boundary_requests[request_id] = None
                self._last_boundary_id = request_id
            self._input.append((_Boundary(request_id, self._last_received_frame), time.perf_counter()))
            self._queued_boundaries += 1
            self._input_ready.notify()
            return True

    def _next_input(self):
        with self._input_ready:
            self._input_ready.wait_for(
                lambda: self._input or self._finishing or self.cancelled, timeout=.05)
            if self.cancelled:
                return None, None
            if not self._input:
                return (_FINISH if self._finishing else None), None
            item, received = self._input.popleft()
            if isinstance(item, _Boundary):
                self._queued_boundaries -= 1
            else:
                self._queued_frames -= 1
            return item, received

    def _discard_input(self):
        if self.sampling_trace is not None:
            for item, _ in self._input:
                if isinstance(item, DecodedFrame):
                    self.sampling_trace.record('frame_drop', frame_index=item.packet.frame_index,
                                               reason=self.reason)
        self._input.clear()
        self._queued_frames = self._queued_boundaries = 0

    def cancel(self, reason='cancelled'):
        with self._input_ready:
            if self._cancelled.is_set():
                return
            self.reason = reason
            self._cancelled.set()
            self.cancellation.cancel()
            self._discard_input()
            self._clear(self._events)
            self._input_ready.notify_all()

    def poll(self):
        events = []
        with self._lock:
            while len(events) < 128:
                try:events.append(self._events.get_nowait())
                except queue.Empty:break
        return events

    def join(self, timeout=5):
        if self._thread is not None:
            self._thread.join(timeout)
        return not self.is_running

    def _run(self):
        natural = False
        try:
            with self._factory(self) as engine:
                try:
                    with self._lock: self._prepare_ms = (time.perf_counter()-self._started)*1000
                    capabilities = dict(engine.info, boundary_ack=True)
                    if self.sampling_trace is not None:
                        capabilities['sampling_trace_file'] = self.sampling_trace.path.name
                    self.emit('ready', capabilities=capabilities)
                    while not self._cancelled.is_set():
                        if time.perf_counter()-self._started > MAX_SESSION_SECONDS:
                            self.cancel('session_limit')
                            break
                        frame, received = self._next_input()
                        if self._cancelled.is_set(): break
                        if frame is _FINISH:
                            engine.finish()
                            natural = not self._cancelled.is_set()
                            break
                        if frame is None:
                            if hasattr(engine,'idle'): engine.idle()
                            continue
                        if isinstance(frame, _Boundary):
                            outcome = engine.boundary()
                            receipt = dict(request_id=frame.request_id, status='processed',
                                           outcome=outcome, after_frame_index=frame.after_frame_index,
                                           last_processed_frame=self._last_processed_frame)
                            with self._lock:
                                if frame.request_id is not None:
                                    self._boundary_requests[frame.request_id] = receipt
                                self.emit('boundary_ack', **receipt)
                            continue
                        started = time.perf_counter()
                        delay = (started-received)*1000
                        frame_index = frame.packet.frame_index
                        trace = self.sampling_trace
                        if trace is not None:
                            trace.record('frame_started', frame_index=frame_index, queue_ms=delay)
                        if hasattr(engine,'adapt_stride'): engine.adapt_stride(self.pending_frames)
                        engine.feed(frame)
                        elapsed = (time.perf_counter()-started)*1000
                        with self._lock:
                            self._queue_ms.append(delay); self._processing_ms.append(elapsed)
                            self._frames_completed += 1
                            self._last_processed_frame = frame_index
                        fields = dict(frame_index=frame_index, capture_ms=frame.capture_ms,
                                      source_timestamp=frame.packet.timestamp, queue_ms=delay,
                                      processing_ms=elapsed, pending_frames=self.pending_frames)
                        if trace is not None:
                            trace.record('frame_processed', **fields)
                        self.emit('ack', **fields)
                        if time.perf_counter()-self._report_at >= 1: self._snapshot_native(engine)
                    if not natural: engine.cancel()
                finally:
                    # Still inside the native lease, before the factory closes it.
                    self._snapshot_native(engine)
        except Exception as error:
            self.cancel('engine_error')
            self.emit('error', code='engine_error', error_type=type(error).__name__,
                      message='实时识别未能完成，请检查服务后重试。')
        finally:
            terminal = 'finished' if natural else 'stopped'
            fields = {'reason': self.reason}
            if self.sampling_trace is not None:
                self.sampling_trace.record('session_end', status=terminal, reason=self.reason,
                                           frames_completed=self._frames_completed, input_dropped=self.input_dropped)
                fields['sampling_trace'] = self.sampling_trace.write()
            self.emit(terminal, **fields)
            self._close_event_log()
            self._done.set()
            if self._on_done:
                self._on_done(self)
