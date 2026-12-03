"""Bounded, metadata-only sampling diagnostics for a live session."""
from __future__ import annotations

import json
import tempfile
import threading
import time
from collections import deque
from contextlib import suppress
from pathlib import Path


TRACE_SCHEMA = 'csl-sampling-trace-v1'
TRACE_LIMIT = 12_000
_EVENT_FIELDS = {
    'input_recovered': ('utterance_id', 'reason', 'missing_frame_index', 'resumed_frame_index'),
    'utterance_reset': ('utterance_id', 'reason', 'frame_index'),
    'boundary_ack': ('request_id', 'status', 'outcome', 'after_frame_index', 'last_processed_frame'),
    'word': ('utterance_id', 'event_id', 'status', 'input_frame_index', 'reason'),
    'word_segment': ('utterance_id', 'reason', 'frame_start', 'frame_end', 'interrupted'),
    'assistance': ('utterance_id', 'revision', 'job_id', 'kind', 'status', 'reason'),
    'sentence': ('utterance_id', 'status', 'reason', 'frame_start', 'frame_end',
                 'translation_wait_ms', 'translation_ms'),
    'error': ('code', 'error_type'),
}
_READY_FIELDS = (
    'slrt_model_id', 'translation_model_id', 'model_generation', 'realtime_config_sha256',
    'slrt_config_sha256', 'slrt_checkpoint_sha256', 'precision', 'input_protocol',
    'pose_detect_stride', 'window_size', 'stride', 'vote_size', 'adaptive_stride',
    'soft_blank_threshold', 'assistance_wait', 'gloss_drafts',
)


class SamplingTrace:
    def __init__(self, directory, *, session_id, source_epoch, limit=TRACE_LIMIT):
        self.path = Path(directory) / f'sampling-{session_id}.jsonl'
        self.session_id, self.source_epoch = session_id, source_epoch
        self._clock = time.perf_counter()
        self._rows = deque(maxlen=limit)
        self._lock = threading.Lock()
        self._next = 0
        self._closed = False

    def record(self, stage, **fields):
        with self._lock:
            if self._closed:
                return
            self._rows.append(dict(fields, stage=stage, trace_sequence=self._next,
                                   server_ms=round((time.perf_counter()-self._clock)*1000, 3)))
            self._next += 1

    def event(self, event):
        kind = event['type']
        if kind == 'ready':
            fields = {k: event['capabilities'][k] for k in _READY_FIELDS if k in event['capabilities']}
        elif kind in _EVENT_FIELDS:
            fields = {k: event[k] for k in _EVENT_FIELDS[kind] if k in event}
            if kind == 'word_segment':
                fields['word_count'] = len(event.get('glosses', ()))
            if kind == 'sentence':
                details = event.get('details')
                quality = details.get('pose_quality') if isinstance(details, dict) else None
                if isinstance(quality, dict) and 'sampled_indices' in quality:
                    fields['sampled_pose_offsets'] = quality['sampled_indices']
        else:
            return
        self.record(kind, event_sequence=event['sequence'], **fields)

    def write(self):
        """Publish a single complete trace after the native worker has released inference."""
        with self._lock:
            self._closed = True
            rows = list(self._rows)
            header = dict(stage='trace_header', schema=TRACE_SCHEMA, session_id=self.session_id,
                          source_epoch=self.source_epoch, records=len(rows),
                          omitted_records=self._next-len(rows), capacity=self._rows.maxlen)
        temporary = None
        status = 'saved'
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.path.parent,
                                             suffix='.tmp', delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(json.dumps(header, ensure_ascii=False)+'\n')
                for row in rows:
                    handle.write(json.dumps(row, ensure_ascii=False, allow_nan=False)+'\n')
            temporary.replace(self.path)
        except (OSError, TypeError, ValueError):
            status = 'write_failed'
        finally:
            if temporary is not None:
                with suppress(OSError):
                    temporary.unlink(missing_ok=True)
        return dict(status=status, file=self.path.name if status == 'saved' else None,
                    records=header['records'], omitted_records=header['omitted_records'])
