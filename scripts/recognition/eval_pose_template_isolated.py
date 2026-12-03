"""Isolated-sign pose-template prototype: normalized hand trajectories + DTW.

Reads official CSL-Daily isolated-word intervals and 133-point keypoints, then
runs leave-one-signer-out template classification on CPU. No model training and
no GPU inference are involved; the output is a feasibility measurement, not a
deployment-quality camera result.
"""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
import collections
import json
import pickle
import random
import re
import time
from pathlib import Path

import numpy as np

ROOT = REPO_ROOT
ANNOTATIONS = ROOT / 'data/csl-daily/annotations-keypoints'
SCOPE = 'official isolated-word intervals, HRNet 133 keypoints, CPU DTW templates; not camera/RTMPose deployment'


def load_samples():
    rows = []
    for split in ('dev', 'test'):
        with (ANNOTATIONS / f'csl_iso_with_blank.{split}').open('rb') as f:
            rows.extend(pickle.load(f))
    return rows


def _cosine(a, b):
    denom = np.linalg.norm(a, axis=-1) * np.linalg.norm(b, axis=-1)
    return np.clip(np.sum(a * b, axis=-1) / np.maximum(denom, 1e-6), -1., 1.)


def hand_part(points, shoulder, width, mode):
    if mode == 'joint':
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
    xy = (points[:, :, :2] - shoulder[:, None, :]) / width[:, None, None]
    wrist = xy[:, 0]
    center = xy.mean(axis=1)
    if mode == 'basic':
        spread = np.linalg.norm(xy - wrist[:, None, :], axis=-1).mean(axis=1)
        return np.concatenate([wrist, center, spread[:, None]], axis=1)
    tips = xy[:, [4, 8, 12, 16, 20]]
    relative = (tips - wrist[:, None, :]).reshape(len(xy), -1)
    distances = np.linalg.norm(tips - wrist[:, None, :], axis=-1)
    return np.concatenate([wrist, center, relative, distances], axis=1)


def features(keypoints, mode='rich'):
    kp = np.asarray(keypoints, dtype=np.float32)
    shoulder = (kp[:, 5, :2] + kp[:, 6, :2]) / 2
    width = np.maximum(np.linalg.norm(kp[:, 5, :2] - kp[:, 6, :2], axis=-1), 32.)
    hands = kp[:, 91:, :]
    out = np.concatenate([hand_part(hands[:, :21], shoulder, width, mode),
                          hand_part(hands[:, 21:], shoulder, width, mode)], axis=1)
    return np.nan_to_num(out, nan=0., posinf=0., neginf=0.)


def dtw(a, b):
    cost = np.linalg.norm(a[:, None, :] - b[None, :, :], axis=-1)
    n, m = cost.shape
    dp = np.full((n + 1, m + 1), np.inf, dtype=np.float64)
    dp[0, 0] = 0.
    for i in range(1, n + 1):
        row, prev = dp[i], dp[i - 1]
        c = cost[i - 1]
        for j in range(1, m + 1):
            row[j] = c[j - 1] + min(prev[j], row[j - 1], prev[j - 1])
    return float(dp[n, m] / (n + m))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--labels', type=int, default=20)
    parser.add_argument('--labels-file', type=Path)
    parser.add_argument('--templates-per-signer', type=int, default=2)
    parser.add_argument('--feature', choices=('basic', 'rich', 'joint'), default='rich')
    parser.add_argument('--protocol', choices=('loso', 'within'), default='loso')
    parser.add_argument('--tests-per-signer', type=int, default=3)
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/pose-template-proto-20261127')
    parser.add_argument('--seed', type=int, default=0)
    args = parser.parse_args()
    started = time.perf_counter()
    rng = random.Random(args.seed)
    rows = [r for r in load_samples() if r['label'] != '<blank>']
    counts = collections.Counter(r['label'] for r in rows)
    labels = (json.loads(args.labels_file.read_text(encoding='utf-8')) if args.labels_file
              else [label for label, _ in counts.most_common(args.labels)])
    grouped = collections.defaultdict(list)
    for row in rows:
        if row['label'] not in labels:
            continue
        match = re.search(r'_P(\d+)_', row['video_file'])
        if not match:
            continue
        row['signer'] = match.group(1)
        grouped[(row['label'], row['signer'])].append(row)
    signers = sorted({row['signer'] for row in rows if row.get('signer')})
    needed = {row['video_file'] for row in rows if row['label'] in labels and row.get('signer')}
    print(f'labels={len(labels)} signers={len(signers)} videos={len(needed)}', flush=True)
    with (ANNOTATIONS / 'csl-daily-keypoints.pkl').open('rb') as f:
        keypoints = pickle.load(f)
    keypoints = {name: keypoints[name] for name in needed if name in keypoints}
    cache = {}

    def feature_for(row):
        name = row['name']
        if name not in cache:
            video = keypoints.get(row['video_file'])
            if video is None:
                cache[name] = None
            else:
                kp = video['keypoints'][row['start']:row['end']]
                cache[name] = features(kp, mode=args.feature) if len(kp) >= 3 else None
        return cache[name]

    args.output.mkdir(parents=True, exist_ok=True)
    predictions = []
    fold_metrics = []
    for held in signers:
        templates, tests = [], []
        for label in labels:
            for signer in signers:
                if args.protocol == 'within' and signer != held:
                    continue
                items = list(grouped.get((label, signer), []))
                rng.shuffle(items)
                if args.protocol == 'within':
                    templates.extend((label, row) for row in items[:args.templates_per_signer])
                    tests.extend((label, row) for row in items[args.templates_per_signer:
                                                               args.templates_per_signer + args.tests_per_signer])
                elif signer == held:
                    tests.extend((label, row) for row in items[:args.tests_per_signer])
                else:
                    templates.extend((label, row) for row in items[:args.templates_per_signer])
        template_features = [(label, feature_for(row)) for label, row in templates]
        template_features = [(label, f) for label, f in template_features if f is not None]
        if template_features:
            stacked = np.concatenate([f for _, f in template_features], axis=0)
            mean = stacked.mean(axis=0)
            std = stacked.std(axis=0)
            std[std < 1e-6] = 1.
            template_features = [(label, (f - mean) / std) for label, f in template_features]
        fold_start = time.perf_counter()
        for label, row in tests:
            feature = feature_for(row)
            if feature is None or not template_features:
                continue
            feature = (feature - mean) / std
            best = {}
            for template_label, template in template_features:
                distance = dtw(feature, template)
                if distance < best.get(template_label, (np.inf,))[0]:
                    best[template_label] = (distance, template_label)
            ranked = sorted(best.values())
            if not ranked:
                continue
            top = [item[1] for item in ranked]
            first = ranked[0][0]
            second = next((item[0] for item in ranked[1:] if item[1] != top[0]), np.inf)
            predictions.append(dict(fold=held, true=label, pred=top[0], top5=top[:5],
                                    best=first, second=None if not np.isfinite(second) else second,
                                    margin=first / second if second > 0 and np.isfinite(second) else None,
                                    sample=row['name']))
        correct = sum(p['pred'] == p['true'] for p in predictions if p['fold'] == held)
        n = sum(p['fold'] == held for p in predictions)
        top5 = sum(p['true'] in p['top5'] for p in predictions if p['fold'] == held)
        fold_metrics.append(dict(fold=held, n=n, top1=correct / max(n, 1), top5=top5 / max(n, 1),
                                 elapsed_s=time.perf_counter() - fold_start))
        print(f'fold {held}: n={n} top1={correct / max(n, 1):.3f} top5={top5 / max(n, 1):.3f} '
              f'templates={len(template_features)} elapsed={fold_metrics[-1]["elapsed_s"]:.1f}s', flush=True)
    n = len(predictions)
    top1 = sum(p['pred'] == p['true'] for p in predictions) / max(n, 1)
    top5 = sum(p['true'] in p['top5'] for p in predictions) / max(n, 1)
    per_class = {}
    for label in labels:
        subset = [p for p in predictions if p['true'] == label]
        if subset:
            per_class[label] = dict(n=len(subset),
                                    top1=sum(p['pred'] == label for p in subset) / len(subset),
                                    top5=sum(label in p['top5'] for p in subset) / len(subset))
    rejection = []
    for threshold in (0.5, 0.6, 0.7, 0.8, 0.9, 0.95):
        accepted = [p for p in predictions if p['margin'] is not None and p['margin'] <= threshold]
        rejection.append(dict(margin=threshold, coverage=len(accepted) / max(n, 1),
                              accuracy=sum(p['pred'] == p['true'] for p in accepted) / max(len(accepted), 1),
                              accepted=len(accepted)))
    summary = dict(labels=labels, folds=len(fold_metrics), n_tests=n,
                   top1=top1, top5=top5,
                   macro_recall=float(np.mean([v['top1'] for v in per_class.values()])),
                   per_class=per_class, rejection=rejection, fold_metrics=fold_metrics,
                   templates_per_signer=args.templates_per_signer, tests_per_signer=args.tests_per_signer,
                   seed=args.seed, feature=args.feature, protocol=args.protocol,
                   elapsed_s=time.perf_counter() - started, scope=SCOPE)
    (args.output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    with (args.output / 'predictions.jsonl').open('w', encoding='utf-8') as f:
        for row in predictions:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')
    print(json.dumps(dict(n=n, top1=round(top1, 4), top5=round(top5, 4),
                          macro_recall=round(summary['macro_recall'], 4),
                          elapsed_s=round(summary['elapsed_s'], 1)), ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()