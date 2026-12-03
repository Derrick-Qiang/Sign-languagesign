"""Map extracted hand landmarks onto avatar-space drive payloads.

Input : extraction NPZ files from ``extract_hand_poses.py`` (MediaPipe world landmarks per
        crop frame, handedness labels swapped to anatomical sides), the frozen same-content
        manifest, and ``palm-frame.json`` (the avatar's rest palm basis per side, dumped by
        ``prototype_hand_drive.py palm``).
Output: ``hands-mapped.json`` keyed by motion clip id.  Per frame, per side: the desired
        hand world orientation quaternion ``hand_quat`` (the browser composes it with the
        hand bone's rest orientation) and per finger-bone unit direction vectors ``bones``
        in avatar world space.  The browser only applies rotations; wrist positions stay
        with the production arm tracking, which was measured accurate.

Frames where the hand model found nothing carry ``null`` for that side and the prototype
leaves the production pose for that frame.

MediaPipe handedness assumes mirrored (selfie) input; the extractor already swapped the
labels, so the sides here are anatomical.
"""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
import json
import math
from pathlib import Path
import sys

import numpy as np

ROOT = REPO_ROOT
from scripts.diagnostics.validate_realtime_pipeline import read, save

TIPS = [4, 8, 12, 16, 20]; MCPS = [2, 5, 9, 13, 17]
MIN_SCORE = 0.7
# MediaPipe landmark chain per finger: avatar finger bone b points along chain[b] -> chain[b + 1].
CHAINS = {'Thumb': [1, 2, 3, 4], 'Index': [5, 6, 7, 8], 'Middle': [9, 10, 11, 12],
          'Ring': [13, 14, 15, 16], 'Little': [17, 18, 19, 20]}
BONE_SUFFIX = {'Thumb': ['Metacarpal', 'Proximal', 'Distal']}
for finger in ('Index', 'Middle', 'Ring', 'Little'):
    BONE_SUFFIX[finger] = ['Proximal', 'Intermediate', 'Distal']


def _basis_from(wrist, index_mcp, little_mcp):
    """Palm basis (3x3, columns x/y/z) from wrist, index-MCP and little-MCP directions."""
    x = index_mcp - wrist; y = little_mcp - wrist
    x = x / max(np.linalg.norm(x), 1e-6); y = y / max(np.linalg.norm(y), 1e-6)
    z = np.cross(x, y); z = z / max(np.linalg.norm(z), 1e-6)
    y = np.cross(z, x)
    return np.stack([x, y, z], axis=1)


def _quat_to_matrix(quat):
    """[x, y, z, w] -> 3x3 rotation matrix (columns are the rotated axes)."""
    x, y, z, w = quat
    n = math.sqrt(x * x + y * y + z * z + w * w)
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.asarray([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]], np.float64)


def _quat(matrix):
    """Row-major 3x3 whose columns are the rotated axes -> quaternion [x, y, z, w]."""
    m = np.asarray(matrix, np.float64)
    trace = m[0, 0] + m[1, 1] + m[2, 2]
    if trace > 0:
        s = np.sqrt(trace + 1) * 2
        w = 0.25 * s; x = (m[2, 1] - m[1, 2]) / s; y = (m[0, 2] - m[2, 0]) / s; z = (m[1, 0] - m[0, 1]) / s
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = np.sqrt(1 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        w = (m[2, 1] - m[1, 2]) / s; x = 0.25 * s; y = (m[0, 1] + m[1, 0]) / s; z = (m[0, 2] + m[2, 0]) / s
    elif m[1, 1] > m[2, 2]:
        s = np.sqrt(1 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        w = (m[0, 2] - m[2, 0]) / s; x = (m[0, 1] + m[1, 0]) / s; y = 0.25 * s; z = (m[1, 2] + m[2, 1]) / s
    else:
        s = np.sqrt(1 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        w = (m[1, 0] - m[0, 1]) / s; x = (m[0, 2] + m[2, 0]) / s; y = (m[1, 2] + m[2, 1]) / s; z = 0.25 * s
    return [round(float(v), 6) for v in (x, y, z, w)]


def _canonical(world, present, score):
    """The most open, confidently detected frame as the hand model's canonical shape."""
    best = None; best_value = -1
    for t in range(world.shape[0]):
        if not present[t] or score[t] < MIN_SCORE:
            continue
        wrist = world[t, 0]
        palm = np.linalg.norm(world[t, MCPS] - wrist, axis=1).mean()
        tip = np.linalg.norm(world[t, TIPS] - wrist, axis=1).mean()
        value = tip / max(palm, 1e-6)
        if value > best_value:
            best_value = value; best = t
    return best


def map_clips(extract_dir, manifest_path, palm_path, output):
    manifest = read(Path(manifest_path))
    palm = read(Path(palm_path))
    rest_palm = {side: np.asarray(palm[side]['rest_palm_world'], np.float64).reshape(3, 3)
                 for side in ('left', 'right')}
    # The browser composes payload quat * hand-rest-world, so the payload must carry
    # D * rest_world^-1 for the hand bone to land exactly on D.
    inv_rest_world = {side: _quat_to_matrix(palm[side]['rest_world_quat']).T
                      for side in ('left', 'right')}
    out = {}
    for sample in manifest['samples']:
        npz_path = Path(extract_dir) / f"{sample['index']:03d}.npz"
        data = dict(np.load(npz_path, allow_pickle=False))
        crop_frames = int(data['frames']); motion_frames = sample['motion_frames']

        # Per-side calibration: the canonical (most open) frame defines the hand model's palm
        # frame; R rotates it onto the avatar's rest palm axes.
        canon = {}; calib = {}
        for side in ('left', 'right'):
            world = data[f'world_{side}']; present = data[f'present_{side}']; score = data[f'score_{side}']
            best = _canonical(world, present, score)
            if best is None:
                canon[side] = None; calib[side] = None
                continue
            canon[side] = dict(basis=_basis_from(world[best, 0], world[best, 5], world[best, 17]))
            calib[side] = rest_palm[side] @ canon[side]['basis'].T

        frames = []
        for i in range(motion_frames):
            crop = int(round(i * (crop_frames - 1) / max(1, motion_frames - 1)))
            entry = {}
            for side in ('left', 'right'):
                if canon[side] is None:
                    entry[side] = None
                    continue
                world = data[f'world_{side}']; present = data[f'present_{side}']; score = data[f'score_{side}']
                if not present[crop] or score[crop] < MIN_SCORE:
                    entry[side] = None
                    continue
                rotation = calib[side]
                basis = _basis_from(world[crop, 0], world[crop, 5], world[crop, 17])
                hand_world = rotation @ basis @ canon[side]['basis'].T
                hand_quat = _quat(hand_world @ inv_rest_world[side])
                # Landmarks relative to this frame's wrist, expressed in THIS frame's palm
                # basis, then carried into avatar world by the driven hand orientation:
                # avatar_offset = hand_world @ rest_palm @ basis.T @ mp_offset.  Mapping the
                # raw MediaPipe-world direction through the fixed rotation only would drop
                # the hand's own rotation and leave the fingers detached from the palm.
                rest = rest_palm[side]
                offsets = (hand_world @ rest @ basis.T @
                           (world[crop] - world[crop, 0])[:, :, None])[:, :, 0]
                bones = {}
                for finger, chain in CHAINS.items():
                    for b in range(3):
                        direction = offsets[chain[b + 1]] - offsets[chain[b]]
                        norm = float(np.linalg.norm(direction))
                        if norm < 1e-6:
                            continue
                        bones[f'{side}{finger}{BONE_SUFFIX[finger][b]}'] = [
                            round(float(v), 5) for v in direction / norm]
                entry[side] = dict(hand_quat=hand_quat, bones=bones)
            frames.append(entry)

        covered = sum(1 for f in frames if f['left'] or f['right'])
        out[f'train-native-{sample["sample_id"]}'] = dict(
            index=sample['index'], motion_frames=motion_frames, crop_frames=crop_frames, frames=frames)
        print(json.dumps(dict(mapped=sample['sample_id'], motion_frames=motion_frames,
                              crop_frames=crop_frames, frames_with_hands=covered)), flush=True)
    save(output, out)
    print(json.dumps(dict(clips=len(out))), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--extract', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, default=ROOT / 'artifacts/avatar-human-compare-20261124/manifest.json')
    parser.add_argument('--palm', type=Path, default=ROOT / 'artifacts/hand-drive-prototype/palm-frame.json')
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/hand-drive-prototype/hands-mapped.json')
    args = parser.parse_args()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    map_clips(args.extract.resolve(), args.manifest.resolve(), args.palm.resolve(), output)
