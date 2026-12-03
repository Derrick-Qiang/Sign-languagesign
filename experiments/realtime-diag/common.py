"""Shared manifest helpers for the realtime recognition diagnostics package."""
from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_VERSION = 1
PROTOCOL = 'slrt-realtime-diag-v1'
CODE_FILES = (
    'slbridge/slrt/runtime.py',
    'slbridge/slrt/network.py',
    'slbridge/slrt/stream.py',
    'slbridge/slrt/decoder.py',
    'slbridge/slrt/preprocess.py',
    'slbridge/slrt/pose.py',
    'slbridge/slrt/diagnostics.py',
    'slbridge/realtime/segment.py',
    'slbridge/realtime/engine.py',
)


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def sha256_file(path, chunk_size=1024 * 1024):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b''):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_array(array):
    import numpy as np
    value = np.ascontiguousarray(array)
    digest = hashlib.sha256()
    digest.update(str((value.dtype.str, value.shape)).encode())
    digest.update(value.tobytes())
    return digest.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + '\n',
                   encoding='utf-8')
    tmp.replace(path)
    return path


def write_jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    count = 0
    with tmp.open('w', encoding='utf-8', newline='\n') as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n')
            count += 1
    tmp.replace(path)
    return count


def read_jsonl(path):
    with Path(path).open(encoding='utf-8') as handle:
        return [json.loads(line) for line in handle if line.strip()]


def git_state():
    try:
        sha = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True,
                             text=True, timeout=10)
        dirty = subprocess.run(['git', 'status', '--porcelain'], cwd=ROOT, capture_output=True,
                               text=True, timeout=10)
        if sha.returncode != 0:
            return dict(git_sha=None, git_dirty=None)
        return dict(git_sha=sha.stdout.strip() or None,
                    git_dirty=(dirty.stdout.strip() or None) if dirty.returncode == 0 else None)
    except (OSError, subprocess.SubprocessError):
        return dict(git_sha=None, git_dirty=None)


def code_identity():
    return {name: sha256_file(ROOT / name) if (ROOT / name).is_file() else None for name in CODE_FILES}


def effective_region():
    from slbridge.slrt.preprocess import (HEATMAP_EFFECTIVE_MARGIN_512, REFERENCE_SIZE,
                                          RGB_EFFECTIVE_MARGIN_512)
    return dict(reference_size=REFERENCE_SIZE,
                rgb_margin_512=float(RGB_EFFECTIVE_MARGIN_512),
                heatmap_margin_512=float(HEATMAP_EFFECTIVE_MARGIN_512),
                rgb_region_512=[float(RGB_EFFECTIVE_MARGIN_512),
                                float(REFERENCE_SIZE - RGB_EFFECTIVE_MARGIN_512)],
                side_512=float(REFERENCE_SIZE - 2 * RGB_EFFECTIVE_MARGIN_512))


def _plain(value):
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def config_payload(config):
    if hasattr(config, 'to_dict'):
        return config.to_dict()
    if is_dataclass(config):
        return _plain(asdict(config))
    return _plain(dict(config))


def build_manifest(*, experiment_id, input_protocol, config, runtime_info=None, frontend_info=None,
                   extra=None):
    manifest = dict(schema_version=SCHEMA_VERSION, protocol=PROTOCOL, experiment_id=experiment_id,
                    created_at_utc=utc_now(), **git_state(), input_protocol=input_protocol,
                    config=config_payload(config),
                    runtime=runtime_info, frontend=frontend_info,
                    code_sha256=code_identity(), effective_region=effective_region())
    if extra:
        manifest.update(extra)
    return manifest