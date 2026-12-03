"""Fuse hand-shape statistics with DTW trajectories for isolated-sign templates."""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

import argparse
import collections
import json
import pickle
import random
import re
import time
from pathlib import Path

import numpy as np

from scripts.recognition.eval_pose_template_isolated import ANNOTATIONS, ROOT, dtw, load_samples


def _cosine(a, b):
    denom = np.linalg.norm(a, axis=-1) * np.linalg.norm(b, axis=-1)
    return np.clip(np.sum(a * b, axis=-1) / np.maximum(denom, 1e-6), -1., 1.)


def trajectory(kp):
    shoulder = (kp[:, 5, :2] + kp[:, 6, :2]) / 2
    width = np.maximum(np.linalg.norm(kp[:, 5, :2] - kp[:, 6, :2], axis=-1), 32.)
    hands = kp[:, 91:, :2]
    left_wrist, right_wrist = hands[:, 0], hands[:, 21]
    return np.concatenate([(left_wrist - shoulder) / width[:, None],
                           (right_wrist - shoulder) / width[:, None]], axis=1)


def hand_shape(points):
    wrist = points[:, 0, :2]
    scale = np.maximum(np.linalg.norm(points[:, 9, :2] - wrist, axis=-1), 8.)
    relative = ((points[:, :, :2] - wrist[:, None, :]) / scale[:, None, None]).reshape(len(points), -1)
    angles = []
    for a, b, c, d in ((1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12),
                       (13, 14, 15, 16), (17, 18, 19, 20)):
        v0 = points[:, b, :2] - points[:, a, :2]
        v1 = points[:, c, :2] - points[:, b, :2]
        v2 = points[:, d, :2] - points[:, c, :2]
        angles.extend([_cosine(v0, v1)[:, None], _cosine(v1, v2)[:, None]])
    tips = points[:, [4, 8, 12, 16, 20], :2] - wrist[:, None, :]
    opening = [_cosine(tips[:, i], tips[:, i + 1])[:, None] for i in range(4)]
    return np.concatenate([relative, *angles, *opening], axis=1)


def shape_summary(kp):
    hands = kp[:, 91:, :]
    both = np.concatenate([hand_shape(hands[:, :21]), hand_shape(hands[:, 21:])], axis=1)
    return np.concatenate([both.mean(axis=0), both.std(axis=0)])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--labels', type=int, default=20)
    parser.add_argument('--templates-per-signer', type=int, default=2)
    parser.add_argument('--tests-per-signer', type=int, default=3)
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/pose-template-fusion-20261127')
    parser.add_argument('--seed', type=int, default=0)
    args = parser.parse_args()
    started = time.perf_counter()
    rng = random.Random(args.seed)
    rows = [r for r in load_samples() if r['label'] != '<blank>']
    counts = collections.Counter(r['label'] for r in rows)
    labels = [label for label, _ in counts.most_common(args.labels)]
    grouped = collections.defaultdict(list)
    for row in rows:
        if row['label'] not in labels:
            continue
        match = re.search(r'_P(\d+)_', row['video_file'])
        if match:
            row['signer'] = match.group(1)
            grouped[(row['label'], row['signer'])].append(row)
    signers = sorted({row['signer'] for row in rows if row.get('signer')})
    needed = {row['video_file'] for row in rows if row['label'] in labels and row.get('signer')}
    with (ANNOTATIONS / 'csl-daily-keypoints.pkl').open('rb') as f:
        keypoints = pickle.load(f)
    keypoints = {name: keypoints[name] for name in needed if name in keypoints}
    cache = {}

    def features_for(row):
        name = row['name']
        if name not in cache:
            video = keypoints.get(row['video_file'])
            if video is None:
                cache[name] = None
            else:
                kp = video['keypoints'][row['start']:row['end']]
                cache[name] = (np.nan_to_num(trajectory(kp)), np.nan_to_num(shape_summary(kp))) if len(kp) >= 3 else None
        return cache[name]

    predictions = {lam: [] for lam in (0.2, 0.5, 1.0, 2.0)}
    for held in signers:
        templates, tests = [], []
        for label in labels:
            for signer in signers:
                items = list(grouped.get((label, signer), []))
                rng.shuffle(items)
                if signer == held:
                    tests.extend((label, row) for row in items[:args.tests_per_signer])
                else:
                    templates.extend((label, row) for row in items[:args.templates_per_signer])
        template_data = [(label, features_for(row)) for label, row in templates]
        template_data = [(label, f) for label, f in template_data if f is not None]
        if not template_data:
            continue
        traj = np.concatenate([f[0] for _, f in template_data], axis=0)
        shape = np.stack([f[1] for _, f in template_data])
        traj_mean, traj_std = traj.mean(axis=0), traj.std(axis=0)
        shape_mean, shape_std = shape.mean(axis=0), shape.std(axis=0)
        traj_std[traj_std < 1e-6] = 1.
        shape_std[shape_std < 1e-6] = 1.
        prepared = [(label, (f[0] - traj_mean) / traj_std, (f[1] - shape_mean) / shape_std)
                    for label, f in template_data]
        for label, row in tests:
            data = features_for(row)
            if data is None:
                continue
            test_traj = (data[0] - traj_mean) / traj_std
            test_shape = (data[1] - shape_mean) / shape_std
            best_traj = {}
            for template_label, template_traj, _ in prepared:
                distance = dtw(test_traj, template_traj)
                if distance < best_traj.get(template_label, np.inf):
                    best_traj[template_label] = distance
            shape_distance = {}
            for template_label, _, template_shape in prepared:
                value = float(np.linalg.norm(test_shape - template_shape) / np.sqrt(len(test_shape)))
                if value < shape_distance.get(template_label, np.inf):
                    shape_distance[template_label] = value
            for lam in predictions:
                scored = sorted((best_traj[k] + lam * shape_distance[k], k) for k in best_traj)
                predictions[lam].append(dict(fold=held, true=label, pred=scored[0][1],
                                             top5=[item[1] for item in scored[:5]]))
    results = {}
    for lam, rows_out in predictions.items():
        n = len(rows_out)
        results[str(lam)] = dict(n=n,
                                 top1=sum(p['pred'] == p['true'] for p in rows_out) / max(n, 1),
                                 top5=sum(p['true'] in p['top5'] for p in rows_out) / max(n, 1))
    args.output.mkdir(parents=True, exist_ok=True)
    report = dict(results=results, labels=labels, elapsed_s=time.perf_counter() - started,
                  scope='shape statistics + trajectory DTW; official HRNet 133; CPU only')
    (args.output / 'summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()