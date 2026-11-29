"""Reproducible run manifest for live realtime deployments.

Records the source commit / working-tree state, config and checkpoint
fingerprints, and interpreter / runtime versions, so a field incident can be
matched to exact source instead of being guessed from dates or line numbers.
Collecting this data never mutates model state and is safe on a CPU-only host.
"""
from __future__ import annotations

import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

MANIFEST_SCHEMA_VERSION = 1
PROTOCOL_VERSION = 'csl-realtime-v1'


def _git(args, cwd):
    try:
        done = subprocess.run(['git', *args], cwd=str(cwd), capture_output=True,
                              text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.strip()


def _repo_root(start=None):
    here = Path(start).resolve() if start else Path(__file__).resolve().parent
    for candidate in [here, *here.parents]:
        if (candidate / '.git').exists():
            return candidate
    return None


def _module_version(name):
    try:
        module = __import__(name)
    except Exception:
        return None
    return getattr(module, '__version__', None)


def _checkpoint_sha(path):
    if not path:
        return None
    target = Path(path)
    if not target.is_file():
        return None
    try:
        from ._io import sha256_file
        return sha256_file(target)
    except Exception:
        return None


def collect_run_manifest(*, realtime_config=None, device=None, preprocessing=None,
                         unisign_checkpoint=None, extra=None, repo_root=None, now=None):
    """Collect a JSON-serialisable manifest. Missing facts are recorded as None."""
    root = Path(repo_root) if repo_root else _repo_root()
    commit = _git(['rev-parse', 'HEAD'], root) if root else None
    short = _git(['rev-parse', '--short', 'HEAD'], root) if root else None
    branch = _git(['rev-parse', '--abbrev-ref', 'HEAD'], root) if root else None
    status = _git(['status', '--porcelain'], root) if root else None
    dirty = None if status is None else bool(status)
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
    build_id = f"{short or 'nogit'}-{stamp}"
    slrt = getattr(realtime_config, 'slrt', None)
    manifest = dict(
        schema_version=MANIFEST_SCHEMA_VERSION,
        generated_at=stamp,
        build_id=build_id,
        protocol_version=PROTOCOL_VERSION,
        git_commit=commit,
        git_short=short,
        git_branch=branch,
        git_dirty=dirty,
        realtime_config_sha256=getattr(realtime_config, 'source_sha256', None),
        slrt_config_sha256=getattr(realtime_config, 'slrt_source_sha256', None),
        slrt_checkpoint_sha256=getattr(slrt, 'checkpoint_sha256', None),
        unisign_checkpoint_sha256=_checkpoint_sha(unisign_checkpoint),
        preprocessing_version=preprocessing,
        python_version=platform.python_version(),
        platform=platform.platform(),
        torch_version=_module_version('torch'),
        device=device,
    )
    if extra:
        manifest['extra'] = dict(extra)
    return manifest


def write_run_manifest(path, manifest):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True),
                   encoding='utf-8')
    tmp.replace(path)
    return path


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(
        description='Write a run manifest for a live realtime deployment.')
    parser.add_argument('--out', default='run_manifest.json')
    parser.add_argument('--realtime-config', default=None)
    parser.add_argument('--device', default=None)
    parser.add_argument('--preprocessing', default=None)
    parser.add_argument('--repo-root', default=None)
    args = parser.parse_args(argv)
    config = None
    if args.realtime_config:
        from .realtime_service import RealtimeConfig
        config = RealtimeConfig.from_file(args.realtime_config)
    manifest = collect_run_manifest(realtime_config=config, device=args.device,
                                    preprocessing=args.preprocessing, repo_root=args.repo_root)
    path = write_run_manifest(args.out, manifest)
    print(json.dumps(dict(written=str(path), git_commit=manifest['git_commit'],
                          git_dirty=manifest['git_dirty'], build_id=manifest['build_id']),
                     ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())