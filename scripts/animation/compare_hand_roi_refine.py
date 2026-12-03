"""Compare whole-body hand joints with hand-ROI refinement against official keypoints."""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
import json
import os
import pickle
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = REPO_ROOT
os.environ.setdefault('TORCH_HOME', str(ROOT / 'models/uni-sign/rtmlib-cache'))

from rtmlib import Hand, Wholebody  # noqa: E402

HAND_SLICES = ((91, 112), (112, 133))


def to_three(keypoints, scores):
    return np.concatenate([np.asarray(keypoints, np.float32),
                           np.asarray(scores, np.float32)[..., None]], axis=-1)[0]


def refine_hands(frame, kp, hand):
    out = kp.copy()
    height, width = frame.shape[:2]
    for a, b in HAND_SLICES:
        points = kp[a:b]
        valid = points[:, 2] > .2
        if valid.sum() < 5:
            continue
        low = points[valid, :2].min(0)
        high = points[valid, :2].max(0)
        pad = (high - low) * .25 + 6
        x1, y1 = np.maximum(low - pad, 0)
        x2, y2 = np.minimum(high + pad, [width, height])
        if x2 - x1 < 8 or y2 - y1 < 8:
            continue
        crop = frame[int(y1):int(y2), int(x1):int(x2)]
        crop = cv2.resize(crop, (256, 256))
        refined, score = hand.pose_model(crop, bboxes=[[0, 0, 256, 256]])
        mapped = np.asarray(refined, np.float32)[0] / 256 * np.array([x2 - x1, y2 - y1]) + np.array([x1, y1])
        out[a:b, :2] = mapped
        out[a:b, 2] = np.asarray(score, np.float32)[0]
    return out


def jitter(keypoints):
    if len(keypoints) < 2:
        return 0.
    return float(np.linalg.norm(np.diff(keypoints, axis=0), axis=-1).mean())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source-run', type=Path, default=ROOT / 'artifacts/train-accuracy-linux-20261123')
    parser.add_argument('--samples', type=int, default=5)
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/hand-roi-refine-20261127')
    args = parser.parse_args()
    started = time.perf_counter()
    manifest = json.loads((args.source_run / 'manifest.json').read_text(encoding='utf-8'))
    samples = [s for s in manifest['samples'] if s.get('kind') == 'positive'][:args.samples]
    with (ROOT / 'data/csl-daily/annotations-keypoints/csl-daily-keypoints.pkl').open('rb') as f:
        official = pickle.load(f)
    wholebody = Wholebody(to_openpose=False, mode='lightweight', backend='onnxruntime', device='cpu')
    hand = Hand(mode='lightweight', backend='onnxruntime', device='cpu')
    rows = []
    for sample in samples:
        cap = cv2.VideoCapture(sample['video'])
        frames = []
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frames.append(frame)
        cap.release()
        if not frames:
            continue
        ref = np.asarray(official[sample['sample_id']]['keypoints'], np.float32)
        n = min(len(frames), len(ref))
        full, roi = [], []
        for frame in frames[:n]:
            kp, score = wholebody(frame)
            full.append(to_three(kp, score))
            roi.append(refine_hands(frame, full[-1], hand))
        full, roi = np.stack(full), np.stack(roi)
        scale = np.maximum(np.linalg.norm(full[:, 5, :2] - full[:, 6, :2], axis=-1), 32.)
        def error(points):
            joints = points[:, 91:133, :2] - ref[:n, 91:133, :2]
            return float(np.linalg.norm(joints, axis=-1).mean() / scale.mean())
        row = dict(sample_id=sample['sample_id'], frames=n,
                   mpjpe_full=error(full), mpjpe_roi=error(roi),
                   jitter_full=jitter(full[:, 91:133, :2]) / scale.mean(),
                   jitter_roi=jitter(roi[:, 91:133, :2]) / scale.mean(),
                   confidence_full=float(full[:, 91:133, 2].mean()),
                   confidence_roi=float(roi[:, 91:133, 2].mean()))
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    summary = dict(samples=len(rows),
                   mpjpe_full=float(np.mean([r['mpjpe_full'] for r in rows])),
                   mpjpe_roi=float(np.mean([r['mpjpe_roi'] for r in rows])),
                   jitter_full=float(np.mean([r['jitter_full'] for r in rows])),
                   jitter_roi=float(np.mean([r['jitter_roi'] for r in rows])),
                   confidence_full=float(np.mean([r['confidence_full'] for r in rows])),
                   confidence_roi=float(np.mean([r['confidence_roi'] for r in rows])),
                   rows=rows, elapsed_s=time.perf_counter() - started,
                   scope='official HRNet 133 as reference; CPU RTMWholebody + hand5 ROI; not camera deployment')
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: summary[k] for k in ('samples', 'mpjpe_full', 'mpjpe_roi',
                                              'jitter_full', 'jitter_roi', 'elapsed_s')},
                     ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()