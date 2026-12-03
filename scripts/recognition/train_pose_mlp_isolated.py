"""Train a lightweight MLP on isolated-word pose statistics and test leave-one-signer-out."""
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
import re
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn

ROOT = REPO_ROOT
ANNOTATIONS = ROOT / 'data/csl-daily/annotations-keypoints'
FEATURE_VERSION = 'pose_stats_v1'


def _cosine(a, b):
    denom = np.linalg.norm(a, axis=-1) * np.linalg.norm(b, axis=-1)
    return np.clip(np.sum(a * b, axis=-1) / np.maximum(denom, 1e-6), -1., 1.)


def hand_features(points):
    wrist = points[:, 0, :2]
    scale = np.maximum(np.linalg.norm(points[:, 9, :2] - wrist, axis=-1), 8.)
    relative = ((points[:, :, :2] - wrist[:, None, :]) / scale[:, None, None]).reshape(len(points), -1)
    angles = []
    for a, b, c, d in ((1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12),
                       (13, 14, 15, 16), (17, 18, 19, 20)):
        v0 = points[:, b, :2] - points[:, a, :2]
        v1 = points[:, c, :2] - points[:, b, :2]
        v2 = points[:, d, :2] - points[:, c, :2]
        angles.extend([_cosine(v0, v1), _cosine(v1, v2)])
    tips = points[:, [4, 8, 12, 16, 20], :2] - wrist[:, None, :]
    angles.extend([_cosine(tips[:, i], tips[:, i + 1]) for i in range(4)])
    angles = np.stack(angles, axis=1)
    return np.concatenate([relative.mean(0), relative.std(0), angles.mean(0), angles.std(0)])


def clip_features(keypoints):
    kp = np.asarray(keypoints, np.float32)
    shoulder = (kp[:, 5, :2] + kp[:, 6, :2]) / 2
    width = np.maximum(np.linalg.norm(kp[:, 5, :2] - kp[:, 6, :2], axis=-1), 32.)
    hands = kp[:, 91:, :]
    parts = [hand_features(hands[:, :21]), hand_features(hands[:, 21:])]
    for wrist in (hands[:, 0, :2], hands[:, 21, :2]):
        track = (wrist - shoulder) / width[:, None]
        parts.extend([track.mean(0), track.std(0), track[-1] - track[0]])
    return np.nan_to_num(np.concatenate(parts), nan=0., posinf=0., neginf=0.).astype(np.float32)


def load_rows():
    with (ANNOTATIONS / 'csl_iso_center_label_bag2items_halfblk.train').open('rb') as f:
        bags = pickle.load(f)
    seen, train = set(), []
    for bag in bags.values():
        for row in bag:
            if row.get('aug', 0) != 0 or row['name'] in seen:
                continue
            seen.add(row['name'])
            train.append(row)
    eval_rows = []
    for split in ('dev', 'test'):
        with (ANNOTATIONS / f'csl_iso_with_blank.{split}').open('rb') as f:
            eval_rows.extend(pickle.load(f))
    return train, eval_rows


def signer_of(name):
    match = re.search(r'_P(\d+)_', name)
    return match.group(1) if match else '?'


def build_features(rows, labels, keypoints, output, name):
    path = output / f'features_{name}_{FEATURE_VERSION}.npz'
    if path.exists():
        data = np.load(path, allow_pickle=True)
        return data['x'], data['y'], data['signer'], data['sample']
    index = {label: i for i, label in enumerate(labels)}
    features, targets, signers, samples = [], [], [], []
    for row in rows:
        if row['label'] not in index:
            continue
        video = keypoints.get(row['video_file'])
        if video is None:
            continue
        kp = video['keypoints'][row['start']:row['end']]
        if len(kp) < 3:
            continue
        features.append(clip_features(kp))
        targets.append(index[row['label']])
        signers.append(signer_of(row['video_file']))
        samples.append(row['name'])
    x = np.stack(features)
    y = np.asarray(targets, np.int64)
    signers = np.asarray(signers)
    samples = np.asarray(samples)
    np.savez_compressed(path, x=x, y=y, signer=signers, sample=samples)
    return x, y, signers, samples


class MLP(nn.Module):
    def __init__(self, width, classes):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(width, 512), nn.BatchNorm1d(512), nn.ReLU(), nn.Dropout(.3),
            nn.Linear(512, 256), nn.BatchNorm1d(256), nn.ReLU(), nn.Dropout(.3),
            nn.Linear(256, classes))

    def forward(self, x):
        return self.net(x)


def evaluate(model, x, y, device, batch=1024):
    model.eval()
    correct = top5 = 0
    with torch.no_grad():
        for start in range(0, len(x), batch):
            logits = model(torch.from_numpy(x[start:start + batch]).to(device))
            ranked = logits.argsort(dim=1, descending=True)
            correct += (ranked[:, 0].cpu().numpy() == y[start:start + batch]).sum()
            top5 += np.isin(y[start:start + batch], ranked[:, :5].cpu().numpy()).sum()
    return correct / max(len(x), 1), top5 / max(len(x), 1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--labels', type=int, default=20)
    parser.add_argument('--held', default=None)
    parser.add_argument('--epochs', type=int, default=20)
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/pose-mlp-isolated-20261127')
    parser.add_argument('--refresh', action='store_true')
    args = parser.parse_args()
    started = time.perf_counter()
    args.output.mkdir(parents=True, exist_ok=True)
    train_rows, eval_rows = load_rows()
    counts = collections.Counter(r['label'] for r in train_rows)
    labels = [label for label, _ in counts.most_common(args.labels + 1) if label != '<blank>'][:args.labels]
    print(f'train={len(train_rows)} eval={len(eval_rows)} labels={len(labels)}', flush=True)
    needed = {r['video_file'] for r in train_rows + eval_rows if r['label'] in labels}
    with (ANNOTATIONS / 'csl-daily-keypoints.pkl').open('rb') as f:
        keypoints = pickle.load(f)
    keypoints = {name: keypoints[name] for name in needed if name in keypoints}
    if args.refresh:
        for path in args.output.glob(f'features_*_{FEATURE_VERSION}.npz'):
            path.unlink()
    train = build_features(train_rows, labels, keypoints, args.output, 'train')
    eval_set = build_features(eval_rows, labels, keypoints, args.output, 'eval')
    del keypoints
    signers = sorted(set(train[2]) | set(eval_set[2]))
    held_list = [args.held] if args.held else signers
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    results = []
    for held in held_list:
        train_mask = train[2] != held
        eval_mask = eval_set[2] == held
        x_train, y_train = train[0][train_mask], train[1][train_mask]
        x_eval, y_eval = eval_set[0][eval_mask], eval_set[1][eval_mask]
        mean, std = x_train.mean(0), x_train.std(0)
        std[std < 1e-6] = 1.
        x_train = (x_train - mean) / std
        x_eval = (x_eval - mean) / std
        model = MLP(x_train.shape[1], len(labels)).to(device)
        optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
        loss_fn = nn.CrossEntropyLoss(label_smoothing=.05)
        dataset = torch.utils.data.TensorDataset(torch.from_numpy(x_train), torch.from_numpy(y_train))
        loader = torch.utils.data.DataLoader(dataset, batch_size=512, shuffle=True, drop_last=True)
        fold_start = time.perf_counter()
        for epoch in range(args.epochs):
            model.train()
            for xb, yb in loader:
                optimizer.zero_grad()
                loss = loss_fn(model(xb.to(device)), yb.to(device))
                loss.backward()
                optimizer.step()
        top1, top5 = evaluate(model, x_eval, y_eval, device)
        results.append(dict(held=held, n=int(eval_mask.sum()), top1=float(top1), top5=float(top5),
                            train=int(train_mask.sum()), elapsed_s=time.perf_counter() - fold_start))
        print(json.dumps(results[-1], ensure_ascii=False), flush=True)
    summary = dict(labels=labels, folds=results, epochs=args.epochs,
                   top1=float(np.mean([r['top1'] for r in results])),
                   top5=float(np.mean([r['top5'] for r in results])),
                   elapsed_s=time.perf_counter() - started,
                   scope='CSL-Daily isolated-word intervals; official HRNet 133; pose statistics + MLP; not camera')
    (args.output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: summary[k] for k in ('top1', 'top5', 'elapsed_s')}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()