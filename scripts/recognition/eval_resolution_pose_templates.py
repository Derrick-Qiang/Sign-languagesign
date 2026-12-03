"""Compare 512-crop and raw-1280 pose templates with the same RTMPose model."""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
import collections
import json
import os
import pickle
import random
import re
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = REPO_ROOT
os.environ.setdefault('TORCH_HOME', str(ROOT / 'models/uni-sign/rtmlib-cache'))

from rtmlib import Wholebody  # noqa: E402

from scripts.recognition.eval_pose_template_isolated import ANNOTATIONS, dtw, features  # noqa: E402


def to_three(keypoints, scores):
    return np.concatenate([np.asarray(keypoints, np.float32),
                           np.asarray(scores, np.float32)[..., None]], axis=-1)[0]


def extract_frames(path, wanted, offset, wholebody):
    cap = cv2.VideoCapture(str(path))
    out, index, last = {}, 0, max(wanted) + offset
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        target = index - offset
        if target in wanted:
            kp, score = wholebody(frame)
            out[target] = to_three(kp, score)
        if index >= last:
            break
        index += 1
    cap.release()
    return out


def hand_sizes(keypoints):
    sizes = []
    for a, b in ((91, 112), (112, 133)):
        valid = keypoints[a:b, 2] > .2
        if valid.sum() > 2:
            points = keypoints[a:b, :2][valid]
            sizes.append(points.max(0) - points.min(0))
    return sizes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source-run', type=Path, default=ROOT / 'artifacts/train-accuracy-linux-20261123')
    parser.add_argument('--labels', type=int, default=20)
    parser.add_argument('--per-label', type=int, default=6)
    parser.add_argument('--feature', choices=('rich', 'joint'), default='rich')
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/resolution-pose-templates-20261127')
    parser.add_argument('--seed', type=int, default=0)
    args = parser.parse_args()
    started = time.perf_counter()
    manifest = json.loads((args.source_run / 'manifest.json').read_text(encoding='utf-8'))
    by_id = {s['sample_id']: s for s in manifest['samples'] if s.get('kind') == 'positive'}
    with (ANNOTATIONS / 'csl_iso_center_label_bag2items_halfblk.train').open('rb') as f:
        raw = pickle.load(f)
    unique, seen = [], set()
    for bag in raw.values():
        for row in bag:
            if row['video_file'] not in by_id or row.get('aug', 0) != 0 or row['name'] in seen:
                continue
            seen.add(row['name'])
            unique.append(row)
    counts = collections.Counter(r['label'] for r in unique)
    labels = [label for label, _ in counts.most_common(args.labels + 1) if label != '<blank>'][:args.labels]
    rng = random.Random(args.seed)
    grouped = collections.defaultdict(list)
    for row in unique:
        if row['label'] in labels:
            match = re.search(r'_P(\d+)_', row['video_file'])
            if match:
                row['signer'] = match.group(1)
                grouped[row['label']].append(row)
    chosen = []
    for label in labels:
        items = grouped[label][:]
        rng.shuffle(items)
        chosen.extend(items[:args.per_label])
    videos = {row['video_file'] for row in chosen}
    print(f'samples={len(chosen)} videos={len(videos)} labels={len(set(r["label"] for r in chosen))}', flush=True)
    wholebody = Wholebody(to_openpose=False, mode='lightweight', backend='onnxruntime', device='cpu')
    with (ANNOTATIONS / 'csl-daily-keypoints.pkl').open('rb') as f:
        official = pickle.load(f)
    wanted = collections.defaultdict(set)
    for row in chosen:
        wanted[row['video_file']].update(range(row['start'], row['end']))
    pose_512, pose_raw, sizes_512, sizes_raw = {}, {}, [], []
    for video_file, frames in wanted.items():
        sample = by_id[video_file]
        pose_512[video_file] = extract_frames(sample['video'], frames, 0, wholebody)
        pose_raw[video_file] = extract_frames(sample['source_video'], frames, sample['crop_start'], wholebody)
        for keypoints in pose_512[video_file].values():
            sizes_512.extend(hand_sizes(keypoints))
        for keypoints in pose_raw[video_file].values():
            sizes_raw.extend(hand_sizes(keypoints))
    cache = {}

    def feat(modality, row):
        key = (modality, row['name'])
        if key not in cache:
            if modality == 'official':
                kp = np.asarray(official[row['video_file']]['keypoints'], np.float32)[row['start']:row['end']]
            elif modality == '512':
                kp = np.stack([pose_512[row['video_file']][i] for i in range(row['start'], row['end'])
                               if i in pose_512[row['video_file']]])
            else:
                kp = np.stack([pose_raw[row['video_file']][i] for i in range(row['start'], row['end'])
                               if i in pose_raw[row['video_file']]])
            cache[key] = features(kp, mode=args.feature) if len(kp) >= 3 else None
        return cache[key]

    signers = sorted({row['signer'] for row in chosen})
    results = {modality: [] for modality in ('official', '512', 'raw')}
    for held in signers:
        templates, tests = [], []
        for label in labels:
            for signer in signers:
                items = [r for r in chosen if r['label'] == label and r['signer'] == signer]
                if signer == held:
                    tests.extend((label, row) for row in items[:1])
                else:
                    templates.extend((label, row) for row in items[:1])
        for modality in results:
            prepared = [(label, feat(modality, row)) for label, row in templates]
            prepared = [(label, f) for label, f in prepared if f is not None]
            if not prepared:
                continue
            stacked = np.concatenate([f for _, f in prepared], axis=0)
            mean, std = stacked.mean(axis=0), stacked.std(axis=0)
            std[std < 1e-6] = 1.
            normalized = [(label, (f - mean) / std) for label, f in prepared]
            for label, row in tests:
                data = feat(modality, row)
                if data is None:
                    continue
                data = (data - mean) / std
                best = {}
                for template_label, template in normalized:
                    distance = dtw(data, template)
                    if distance < best.get(template_label, np.inf):
                        best[template_label] = distance
                ranked = sorted((value, key) for key, value in best.items())
                results[modality].append(dict(true=label, pred=ranked[0][1],
                                              top5=[item[1] for item in ranked[:5]]))
    summary = {}
    for modality, rows in results.items():
        n = len(rows)
        summary[modality] = dict(n=n,
                                 top1=sum(r['pred'] == r['true'] for r in rows) / max(n, 1),
                                 top5=sum(r['true'] in r['top5'] for r in rows) / max(n, 1))
    summary['hand_size_512'] = float(np.median(sizes_512)) if sizes_512 else None
    summary['hand_size_raw'] = float(np.median(sizes_raw)) if sizes_raw else None
    summary['labels'] = labels
    summary['feature'] = args.feature
    summary['samples'] = len(chosen)
    summary['videos'] = len(videos)
    summary['elapsed_s'] = time.perf_counter() - started
    summary['scope'] = 'same RTMPose model; 512 crop vs raw 1280; runtime CPU; isolated-word boundaries'
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()