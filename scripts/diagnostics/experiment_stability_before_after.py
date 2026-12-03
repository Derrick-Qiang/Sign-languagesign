"""Stability Phase 1 before/after comparison on identical synthetic input.

Loads the HEAD (pre-change) utterance buffer from git and feeds it, and the
current working-tree buffer, the exact same synthetic frame/pose sequence. The
goal is to prove the RESYNC refactor is behaviour-preserving (same overflow and
same segment decisions) while the new buffer additionally exposes an explicit
recoverable state. No model, weights or GPU are involved.

Usage: python scripts/experiment_stability_before_after.py
"""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

REPO = REPO_ROOT

from slbridge import realtime_segment as new_seg  # noqa: E402
from slbridge.sources import FramePacket  # noqa: E402


def load_head_module(rel_path, *fallback_paths):
    for candidate in (rel_path, *fallback_paths):
        result = subprocess.run(['git', 'show', f'HEAD:{candidate}'], cwd=REPO,
                                capture_output=True, text=True)
        if result.returncode == 0:
            break
    result.check_returncode()
    tmp = Path(tempfile.mkdtemp()) / 'old_segment.py'
    tmp.write_text(result.stdout, encoding='utf-8')
    spec = importlib.util.spec_from_file_location('head_realtime_segment', tmp)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def pose(shift, high=True):
    kp = np.zeros((133, 3), np.float32)
    kp[:, 2] = 1
    kp[5, :2] = [200, 100]
    kp[6, :2] = [300, 100]
    kp[91:, :2] = [200 + shift, 80 if high else 350]
    return kp


def run_sequence(buffer_cls):
    buffer = buffer_cls(fps=10, pause_seconds=.8, max_frames=16, max_seconds=20)
    states = []
    overflow_frame = None
    overflow_reason = None
    for index in range(40):
        packet = FramePacket(np.zeros((32, 32, 3), np.uint8), index / 10, index, 'test')
        buffer.observe(packet, pose(index * 10, high=True), has_words=True,
                       word_changed=index == 4, blank=False)
        state = getattr(buffer, 'state', None)
        if state is None:
            state = 'resyncing' if getattr(buffer, '_blocked', False) else (
                'active' if getattr(buffer, '_samples', None) is not None else 'idle')
        states.append(state)
        if overflow_frame is None and getattr(buffer, 'overflowed', False):
            overflow_frame = index
            overflow_reason = getattr(buffer, 'resync_reason', None)
    # Manual boundary during any resync must not emit the truncated prefix.
    manual_segment = buffer.take('manual')
    return dict(
        overflow_frame=overflow_frame,
        state_after_overflow=states[overflow_frame] if overflow_frame is not None else None,
        distinct_states=sorted(set(states)),
        manual_segment_is_none=manual_segment is None,
        resync_reason=overflow_reason,
    )


def main():
    old = load_head_module('slbridge/realtime/segment.py', 'slbridge/realtime_segment.py')
    before = run_sequence(old.UtteranceBuffer)
    after = run_sequence(new_seg.UtteranceBuffer)
    report = dict(
        input='continuous high-motion frames, fps=10, max_frames=16, max_seconds=20',
        before=before,
        after=after,
        behaviour_preserved=(before['overflow_frame'] == after['overflow_frame']
                             and before['manual_segment_is_none'] == after['manual_segment_is_none']),
        observability_added=(before['resync_reason'] is None and after['resync_reason'] == 'utterance_limit'),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    ok = report['behaviour_preserved'] and report['observability_added']
    print('\nRESULT:', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
