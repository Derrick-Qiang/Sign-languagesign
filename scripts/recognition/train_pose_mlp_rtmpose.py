"""Compare MLP isolated-sign accuracy on official HRNet points vs 512 RTMPose points."""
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
import time
from pathlib import Path

import cv2
import numpy as np
import torch
from torch import nn

ROOT = REPO_ROOT
os.environ.setdefault('TORCH_HOME', str(ROOT / 'models/uni-sign/rtmlib-cache'))

from rtmlib import Wholebody  # noqa: E402

from scripts.recognition.eval_resolution_pose_templates import extract_frames, to_three  # noqa: E402
from scripts.recognition.train_pose_mlp_isolated import ANNOTATIONS, MLP, clip_features, evaluate, signer_of  # noqa: E402


def train_model(x_train, y_train, classes, epochs, device):
    model = MLP(x_train.shape[1], classes).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
    loss_fn = nn.CrossEntropyLoss(label_smoothing=.05)
    dataset = torch.utils.data.TensorDataset(torch.from_numpy(x_train), torch.from_numpy(y_train))
    loader = torch.utils.data.DataLoader(dataset, batch_size=512, shuffle=True, drop_last=len(x_train) > 512)
    for _ in range(epochs):
        model.train()
        for xb, yb in loader:
            optimizer.zero_grad()
            loss = loss_fn(model(xb.to(device)), yb.to(device))
            loss.backward()
            optimizer.step()
    return model


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--videos', type=int, default=80)
    parser.add_argument('--labels', type=int, default=20)
    parser.add_argument('--epochs', type=int, default=20)
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/pose-mlp-rtmpose-20261127')
    args = parser.parse_args()
    started = time.perf_counter()
    manifest = json.loads((ROOT / 'artifacts/train-accuracy-linux-20261123/manifest.json').read_text(encoding='utf-8'))
    by_id = {s['sample_id']: s for s in manifest['samples'] if s.get('kind') == 'positive'}
    subset_ids = {s['sample_id'] for s in list(by_id.values())[:args.videos]}
    with (ANNOTATIONS / 'csl_iso_center_label_bag2items_halfblk.train').open('rb') as f:
        bags = pickle.load(f)
    seen, rows = set(), []
    for bag in bags.values():
        for row in bag:
            if row['video_file'] not in subset_ids or row.get('aug', 0) != 0 or row['name'] in seen:
                continue
            seen.add(row['name'])
            rows.append(row)
    counts = collections.Counter(r['label'] for r in rows)
    labels = [label for label, _ in counts.most_common(args.labels + 1) if label != '<blank>'][:args.labels]
    rows = [r for r in rows if r['label'] in labels]
    index = {label: i for i, label in enumerate(labels)}
    wanted = collections.defaultdict(set)
    for row in rows:
        wanted[row['video_file']].update(range(row['start'], row['end']))
    with (ANNOTATIONS / 'csl-daily-keypoints.pkl').open('rb') as f:
        official_all = pickle.load(f)
    wholebody = Wholebody(to_openpose=False, mode='lightweight', backend='onnxruntime', device='cpu')
    pose = {}
    for video_file, frames in wanted.items():
        pose[video_file] = extract_frames(by_id[video_file]['video'], frames, 0, wholebody)
    x_official, x_rtm, y, signers = [], [], [], []
    for row in rows:
        rtm = [pose[row['video_file']][i] for i in range(row['start'], row['end'])
               if i in pose[row['video_file']]]
        off = np.asarray(official_all[row['video_file']]['keypoints'], np.float32)[row['start']:row['end']]
        if len(rtm) < 3 or len(off) < 3:
            continue
        x_rtm.append(clip_features(np.stack(rtm)))
        x_official.append(clip_features(off))
        y.append(index[row['label']])
        signers.append(signer_of(row['video_file']))
    x_official, x_rtm = np.stack(x_official), np.stack(x_rtm)
    y, signers = np.asarray(y, np.int64), np.asarray(signers)
    print(f'rows={len(y)} videos={len(wanted)} labels={len(labels)}', flush=True)
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    results = {'official': [], 'rtmpose': []}
    for held in sorted(set(signers)):
        train_mask, eval_mask = signers != held, signers == held
        for name, x in (('official', x_official), ('rtmpose', x_rtm)):
            x_train, x_eval = x[train_mask], x[eval_mask]
            mean, std = x_train.mean(0), x_train.std(0)
            std[std < 1e-6] = 1.
            model = train_model((x_train - mean) / std, y[train_mask], len(labels), args.epochs, device)
            top1, top5 = evaluate(model, (x_eval - mean) / std, y[eval_mask], device)
            results[name].append(dict(held=held, n=int(eval_mask.sum()), top1=float(top1), top5=float(top5)))
    summary = {name: dict(top1=float(np.mean([r['top1'] for r in rows_])),
                          top5=float(np.mean([r['top5'] for r in rows_])), folds=rows_)
               for name, rows_ in results.items()}
    summary.update(samples=len(y), videos=len(wanted), labels=labels, epochs=args.epochs,
                   elapsed_s=time.perf_counter() - started,
                   scope='same subset; official HRNet vs 512 RTMPose; MLP pose statistics; CPU pose extraction')
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({name: {'top1': summary[name]['top1'], 'top5': summary[name]['top5']}
                      for name in ('official', 'rtmpose')}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()