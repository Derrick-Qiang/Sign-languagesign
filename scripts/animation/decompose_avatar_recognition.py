"""Which keypoint group makes the pose-only sentence model fail on the avatar.

Uni-Sign reads four normalised keypoint groups: body (9 points), left hand (21), right
hand (21) and face (18).  For every same-content sentence a human window and an avatar
window are prepared with the production preprocessing over the same frame span, the groups
are then exchanged in all eight combinations and each combination is translated by the
pinned model.  Two targeted controls are added: avatar hands shrunk to the human
hand-to-shoulder proportion, and avatar coordinates carrying the human confidence values.

The avatar keypoints are the estimator's output on the rendered frames, i.e. what the
recogniser would receive; the references are read only for scoring, after all translation.
"""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
import csv
from pathlib import Path
import statistics
import sys

import numpy as np

ROOT = REPO_ROOT
from scripts.diagnostics.validate_realtime_pipeline import read, save, sha
from scripts.animation.compare_avatar_human_motion import _human_series, _best_shift, WRISTS, SOURCE, _stats
from slbridge.uni_sign import TorchUniSignRuntime, UniSignConfig
from slbridge.uni_sign_preprocess import PoseWindow, prepare_pose_window

BUNDLE = ROOT / 'artifacts/linux-runtime/unisign-pose'
GROUPS = ('body', 'left', 'right', 'face')
H = 'human'; A = 'avatar'
VARIANTS = {
    'human': (H, H, H, H), 'avatar': (A, A, A, A),
    'avatar_hands': (H, A, A, H), 'avatar_body': (A, H, H, H), 'avatar_face': (H, H, H, A),
    'avatar_hands_face': (H, A, A, A), 'avatar_body_face': (A, H, H, A),
    'avatar_body_hands': (A, A, A, H),
}


def _part(window, group):
    return {'body': window.body, 'left': window.left, 'right': window.right, 'face': window.face_all}[group]


def _freeze(part):
    part = np.array(part, dtype=np.float32, copy=True); part.setflags(write=False)
    return part


def _window(parts, base):
    """PoseWindow from group -> array; the dataclass calls the face group `face_all`."""
    fields = {'face_all' if group == 'face' else group: part for group, part in parts.items()}
    return PoseWindow(**fields, sampled_indices=base.sampled_indices, quality=base.quality)


def _mix(windows, choice):
    return _window({group: _part(windows[who], group) for group, who in zip(GROUPS, choice)}, windows[H])


def _with_confidence(window, donor):
    """Same coordinates, confidence channel taken from the donor window."""
    parts = {}
    for group in GROUPS:
        part = np.array(_part(window, group), dtype=np.float32, copy=True)
        part[..., 2] = _part(donor, group)[..., 2]
        part[part[..., 2] <= 0.3] = 0  # the preprocessing zeroes low-confidence points
        parts[group] = _freeze(part)
    return _window(parts, window)


def _scaled_hands(window, factor):
    parts = {group: _part(window, group) for group in ('body', 'face')}
    for group in ('left', 'right'):
        part = np.array(_part(window, group), dtype=np.float32, copy=True)
        part[..., :2] = np.clip(part[..., :2] * factor, -1, 1)
        parts[group] = _freeze(part)
    return _window(parts, window)


def _hand_over_shoulder(xy):
    """Hand size in shoulder widths: wrist to index PIP divided by the shoulder width."""
    widths = np.linalg.norm(xy[:, 5] - xy[:, 6], axis=1)
    return float(np.median(np.linalg.norm(xy[:, 9] - xy[:, 97], axis=1) / widths))


def run(output, device):
    from experiments.p1.eval import metrics
    manifest = read(output / 'manifest.json')
    refs = {r['sample_id']: r for r in read(output / 'eval/references.json')}
    config = UniSignConfig.from_bundle(BUNDLE)
    runtime = TorchUniSignRuntime(config, device=device, dtype='bfloat16' if device == 'cuda' else 'float32')
    runtime.load()
    save(output / 'parts-runtime.json', dict(checkpoint=str(config.checkpoint),
                                            checkpoint_sha256=getattr(config, 'checkpoint_sha256', None),
                                            bundle=str(BUNDLE), device=device, num_beams=4, max_new_tokens=100,
                                            script_sha256=sha(__file__), variants=VARIANTS))
    rows = []
    for sample in manifest['samples']:
        index = sample['index']
        human_npz = dict(np.load(output / 'human' / f'{index:03d}.npz', allow_pickle=False))
        avatar_npz = dict(np.load(output / 'avatar-estimated' / f'{index:03d}.npz', allow_pickle=False))
        shift = int(np.median([_best_shift(_human_series(avatar_npz)[name], _human_series(human_npz)[name])[1]
                               for name in WRISTS]))
        n, m = len(avatar_npz['xy']), len(human_npz['xy']); low, high = max(0, -shift), min(n, m - shift)
        windows = {
            A: prepare_pose_window(avatar_npz['xy'][low:high] / 512.0, avatar_npz['score'][low:high], max_frames=256),
            H: prepare_pose_window(human_npz['xy'][low + shift:high + shift] / 512.0,
                                   human_npz['score'][low + shift:high + shift], max_frames=256)}
        if any(window.quality['body_scale'] == 0 for window in windows.values()):
            raise RuntimeError(f'no valid body in {sample["sample_id"]}')
        factor = _hand_over_shoulder(human_npz['xy']) / _hand_over_shoulder(avatar_npz['xy'])
        candidates = {name: _mix(windows, choice) for name, choice in VARIANTS.items()}
        candidates['avatar_hands_shrunk'] = _scaled_hands(windows[A], factor)
        candidates['avatar_human_confidence'] = _with_confidence(windows[A], windows[H])
        candidates['human_avatar_confidence'] = _with_confidence(windows[H], windows[A])
        target = metrics.normalize_text(refs[sample['sample_id']]['ref_sentence_upstream'])
        row = dict(index=index, sample_id=sample['sample_id'], shift=shift, frames=high - low,
                   hand_shrink_factor=round(factor, 4), outputs={})
        for name, window in candidates.items():
            text, _ = runtime.infer(window, num_beams=4, max_new_tokens=100)
            text = text.strip()
            row['outputs'][name] = dict(
                text=text, exact=metrics.normalize_text(text) == target,
                edit=round(metrics.edit_similarity(metrics.normalize_text(text), target), 4))
        rows.append(row)
        print(row['sample_id'], {name: int(value['exact']) for name, value in row['outputs'].items()}, flush=True)

    names = list(rows[0]['outputs'])
    summary = dict(
        protocol='avatar_keypoint_group_decomposition_v1', n=len(rows), device=device,
        caveat='keypoint groups exchanged between the human and the avatar window of the same frames; '
               'tells which group the pose-only model is sensitive to, not which performance is correct',
        hand_shrink_factor_avatar_to_human=_stats([r['hand_shrink_factor'] for r in rows]),
        variants={name: dict(sentence_exact=sum(int(r['outputs'][name]['exact']) for r in rows),
                             nonempty=sum(bool(r['outputs'][name]['text']) for r in rows),
                             mean_char_edit_similarity=round(statistics.fmean(r['outputs'][name]['edit'] for r in rows), 4),
                             groups={group: who for group, who in zip(GROUPS, VARIANTS[name])} if name in VARIANTS
                             else 'control')
                  for name in names})
    save(output / 'eval/recognition-parts.json', summary, evaluation=True)
    save(output / 'eval/recognition-parts-records.json', rows, evaluation=True)
    with (output / 'eval/recognition-parts.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['index', 'sample_id', 'reference', 'shift', 'frames', 'hand_shrink_factor'] + names)
        for r in rows:
            writer.writerow([r['index'], r['sample_id'], refs[r['sample_id']]['ref_sentence_upstream'], r['shift'],
                             r['frames'], r['hand_shrink_factor']] + [r['outputs'][name]['text'] for name in names])
    print({name: (value['sentence_exact'], value['mean_char_edit_similarity']) for name, value in summary['variants'].items()},
          flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/avatar-human-compare-20261124')
    parser.add_argument('--device', default='cuda')
    args = parser.parse_args(); output = args.output.resolve()
    if not output.is_relative_to(ROOT / 'artifacts'):
        parser.error('Use an artifact directory')
    run(output, args.device)
