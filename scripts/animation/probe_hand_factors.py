"""What in the hands breaks the pose-only sentence model: shape, orientation or size?

Starts from the human window (read correctly) and changes only its hands:

* hands scaled toward / away from the wrist: the avatar's hand is about 1.47 times the
  human hand in shoulder widths, a property of the character model;
* hands mirrored about their pointing axis: the palm-facing flip seen in about a third
  of the avatar's frames;
* hands replaced by that signer's own open hand, turned to the current pointing
  direction: a consistent shape with the right pointing direction but no curl.

The same transformations on the avatar window show whether any of them repairs it.
"""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
from pathlib import Path
import statistics
import sys

import numpy as np

ROOT = REPO_ROOT
from scripts.diagnostics.validate_realtime_pipeline import read, save, sha
from scripts.animation.compare_avatar_human_motion import _human_series, _best_shift, WRISTS
from scripts.animation.decompose_avatar_recognition import A, H, GROUPS, _part, _freeze, _window, BUNDLE
from slbridge.uni_sign import TorchUniSignRuntime, UniSignConfig
from slbridge.uni_sign_preprocess import prepare_pose_window

TIPS = [4, 8, 12, 16, 20]; MCPS = [2, 5, 9, 13, 17]


def _scaled(window, factor):
    parts = {group: _part(window, group) for group in ('body', 'face')}
    for group in ('left', 'right'):
        part = np.array(_part(window, group), dtype=np.float32, copy=True)
        part[:, 1:, :2] = np.clip(part[:, 1:, :2] * factor, -1, 1)
        parts[group] = _freeze(part)
    return _window(parts, window)


def _mirror(window):
    """Reflect every hand about the line wrist -> middle-finger base (palm facing flips)."""
    parts = {group: _part(window, group) for group in ('body', 'face')}
    for group in ('left', 'right'):
        part = np.array(_part(window, group), dtype=np.float32, copy=True)
        axis = part[:, 9, :2]; axis = axis / np.maximum(np.linalg.norm(axis, axis=1), 1e-6)[:, None]
        xy = part[:, 1:, :2]
        xy = 2 * (xy * axis[:, None, :]).sum(axis=2, keepdims=True) * axis[:, None, :] - xy
        part[:, 1:, :2] = np.clip(xy, -1, 1)
        parts[group] = _freeze(part)
    return _window(parts, window)


def _open_hand(window):
    """Each hand replaced by its own most open frame, turned to the current pointing direction."""
    parts = {group: _part(window, group) for group in ('body', 'face')}
    for group in ('left', 'right'):
        part = np.array(_part(window, group), dtype=np.float32, copy=True)
        xy = part[:, 1:, :2]
        palm = np.linalg.norm(xy[:, [c - 1 for c in MCPS]], axis=2).mean(axis=1)
        tip = np.linalg.norm(xy[:, [t - 1 for t in TIPS]], axis=2).mean(axis=1)
        template = xy[int(np.argmax(tip / np.maximum(palm, 1e-6)))]
        pointing = part[:, 9, :2]
        for frame in range(len(xy)):
            source = template[8] / max(np.linalg.norm(template[8]), 1e-6)
            target = pointing[frame] / max(np.linalg.norm(pointing[frame]), 1e-6)
            cosine = float(source @ target); sine = float(source[0] * target[1] - source[1] * target[0])
            xy[frame] = template @ np.array([[cosine, sine], [-sine, cosine]], np.float32)
        part[:, 1:, :2] = np.clip(xy, -1, 1)
        parts[group] = _freeze(part)
    return _window(parts, window)


TRANSFORMS = {
    'none': lambda w: w,
    'hands_x0.68': lambda w: _scaled(w, 0.68),
    'hands_x1.47': lambda w: _scaled(w, 1.47),
    'hands_mirrored': _mirror,
    'hands_open_hand': _open_hand,
}


def run(output, device):
    from experiments.p1.eval import metrics
    manifest = read(output / 'manifest.json')
    refs = {r['sample_id']: r for r in read(output / 'eval/references.json')}
    config = UniSignConfig.from_bundle(BUNDLE)
    runtime = TorchUniSignRuntime(config, device=device, dtype='bfloat16' if device == 'cuda' else 'float32')
    runtime.load()
    rows = []
    for sample in manifest['samples']:
        index = sample['index']
        human = dict(np.load(output / 'human' / f'{index:03d}.npz', allow_pickle=False))
        avatar = dict(np.load(output / 'avatar-estimated' / f'{index:03d}.npz', allow_pickle=False))
        shift = int(np.median([_best_shift(_human_series(avatar)[name], _human_series(human)[name])[1]
                               for name in WRISTS]))
        n, m = len(avatar['xy']), len(human['xy']); low, high = max(0, -shift), min(n, m - shift)
        windows = {
            A: prepare_pose_window(avatar['xy'][low:high] / 512.0, avatar['score'][low:high], max_frames=256),
            H: prepare_pose_window(human['xy'][low + shift:high + shift] / 512.0,
                                   human['score'][low + shift:high + shift], max_frames=256)}
        target = metrics.normalize_text(refs[sample['sample_id']]['ref_sentence_upstream'])
        row = dict(index=index, sample_id=sample['sample_id'], outputs={})
        for source in (H, A):
            for name, transform in TRANSFORMS.items():
                text, _ = runtime.infer(transform(windows[source]), num_beams=4, max_new_tokens=100)
                text = text.strip()
                row['outputs'][f'{source}_{name}'] = dict(
                    text=text, exact=metrics.normalize_text(text) == target,
                    edit=round(metrics.edit_similarity(metrics.normalize_text(text), target), 4))
        rows.append(row)
        print(sample['sample_id'], {k: int(v['exact']) for k, v in row['outputs'].items()}, flush=True)
    names = list(rows[0]['outputs'])
    summary = dict(
        protocol='hand_factor_probe_v1', n=len(rows), device=device, script_sha256=sha(__file__),
        caveat='changes applied to the model input window only; they show what the pose-only model is '
               'sensitive to, not what the corrected avatar motion should be',
        variants={name: dict(sentence_exact=sum(int(r['outputs'][name]['exact']) for r in rows),
                             mean_char_edit_similarity=round(statistics.fmean(r['outputs'][name]['edit'] for r in rows), 4))
                  for name in names})
    save(output / 'eval/hand-factor-probe.json', summary, evaluation=True)
    save(output / 'eval/hand-factor-probe-records.json', rows, evaluation=True)
    print({name: value['sentence_exact'] for name, value in summary['variants'].items()}, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/avatar-human-compare-20261124')
    parser.add_argument('--device', default='cuda')
    args = parser.parse_args(); output = args.output.resolve()
    if not output.is_relative_to(ROOT / 'artifacts'):
        parser.error('Use an artifact directory')
    run(output, args.device)
