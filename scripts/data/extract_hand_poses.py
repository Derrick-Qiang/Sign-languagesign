"""Hand poses from the signer's own video, with a dedicated hand model.

The whole-body monocular fits that drive the avatar's fingers get palm facing and
handshape wrong.  This extracts each hand with MediaPipe Hands on the original
resolution frames of the signer's video (official crop range), so the fingers can be
driven from the hand model instead.

MediaPipe is not part of the project environment; run this with the interpreter of an
isolated environment that has ``mediapipe==0.10.14``.  Only numpy, opencv and the
standard library are used here, and nothing is written outside the output directory.

MediaPipe reports handedness assuming a mirrored (selfie) image.  Dataset videos are not
mirrored, so the label is swapped to obtain the anatomical side.
"""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np

ROOT = REPO_ROOT


def _sha(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def extract(manifest_path, output, complexity):
    import mediapipe as mp
    manifest = json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    output.mkdir(parents=True, exist_ok=True)
    report = dict(mediapipe_version=mp.__version__, model_complexity=complexity, samples=[],
                  handedness='MediaPipe label swapped (videos are not mirrored)')
    hands = mp.solutions.hands.Hands(static_image_mode=False, max_num_hands=2, model_complexity=complexity,
                                     min_detection_confidence=0.5, min_tracking_confidence=0.5)
    try:
        for sample in manifest['samples']:
            target = output / f"{sample['index']:03d}.npz"
            if target.exists():
                continue
            source = Path(sample['source_video'])
            assert _sha(source) == sample['source_video_sha256'], f'source changed: {source}'
            capture = cv2.VideoCapture(str(source))
            width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)); height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
            start, end = sample['crop_start'], sample['crop_end_exclusive']
            data = {side: dict(world=[], pixels=[], present=[], score=[]) for side in ('left', 'right')}
            for index in range(end):
                ok, frame = capture.read()
                if not ok:
                    raise RuntimeError(f'{source.name} ended at frame {index}, crop needs {end}')
                if index < start:
                    continue
                result = hands.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                found = {}
                if result.multi_hand_landmarks:
                    for landmarks, world, handed in zip(result.multi_hand_landmarks,
                                                        result.multi_hand_world_landmarks,
                                                        result.multi_handedness):
                        label = handed.classification[0]
                        side = 'left' if label.label == 'Right' else 'right'   # un-mirrored input
                        found[side] = dict(
                            world=np.asarray([[p.x, p.y, p.z] for p in world.landmark], np.float32),
                            pixels=np.asarray([[p.x * width, p.y * height] for p in landmarks.landmark], np.float32),
                            score=float(label.score))
                for side in ('left', 'right'):
                    entry = data[side]
                    if side in found:
                        entry['world'].append(found[side]['world']); entry['pixels'].append(found[side]['pixels'])
                        entry['present'].append(True); entry['score'].append(found[side]['score'])
                    else:
                        entry['world'].append(np.full((21, 3), np.nan, np.float32))
                        entry['pixels'].append(np.full((21, 2), np.nan, np.float32))
                        entry['present'].append(False); entry['score'].append(0.0)
            capture.release()
            frames = end - start
            arrays = {}
            for side in ('left', 'right'):
                arrays[f'world_{side}'] = np.stack(data[side]['world']).astype(np.float32)
                arrays[f'pixels_{side}'] = np.stack(data[side]['pixels']).astype(np.float32)
                arrays[f'present_{side}'] = np.asarray(data[side]['present'], bool)
                arrays[f'score_{side}'] = np.asarray(data[side]['score'], np.float32)
            assert arrays['world_left'].shape[0] == frames
            np.savez_compressed(target, width=width, height=height, frames=frames, crop_start=start, **arrays)
            row = dict(index=sample['index'], sample_id=sample['sample_id'], frames=frames,
                       left_present=int(arrays['present_left'].sum()), right_present=int(arrays['present_right'].sum()))
            report['samples'].append(row)
            print(json.dumps(row), flush=True)
    finally:
        hands.close()
    (output / 'extraction.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--complexity', type=int, default=1, choices=(0, 1))
    args = parser.parse_args()
    started = time.perf_counter()
    extract(args.manifest, args.output.resolve(), args.complexity)
    print(f'done in {time.perf_counter() - started:.0f}s', file=sys.stderr)
