"""Train a lightweight 133-point CTC model for continuous CSL-Daily gloss recognition."""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
import gzip
import json
import math
import pickle
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn

ROOT = REPO_ROOT
ANNOTATIONS = ROOT / 'data/csl-daily/annotations-keypoints'
POINT_INDICES = tuple(range(11)) + tuple(range(91, 133))


def load_split(split):
    with gzip.open(ANNOTATIONS / f'csl.{split}', 'rb') as f:
        return pickle.load(f)


def load_vocabulary():
    vocabulary = json.loads((ANNOTATIONS / 'csl_iso_with_blank.vocab').read_text(encoding='utf-8'))
    return vocabulary, {token: i for i, token in enumerate(vocabulary)}


def frame_features(keypoints, points='upper', velocity=False):
    kp = np.asarray(keypoints, np.float32)
    shoulder = (kp[:, 5, :2] + kp[:, 6, :2]) / 2
    width = np.maximum(np.linalg.norm(kp[:, 5, :2] - kp[:, 6, :2], axis=-1), 32.)
    indices = POINT_INDICES if points == 'upper' else tuple(range(133))
    xy = (kp[:, indices, :2] - shoulder[:, None, :]) / width[:, None, None]
    if velocity:
        xy = np.concatenate([xy, np.diff(xy, axis=0, prepend=xy[:1])], axis=-1)
    return np.nan_to_num(xy.reshape(len(kp), -1), nan=0., posinf=0., neginf=0.).astype(np.float32)


def prepare(rows, keypoints, vocabulary_index, limit=0, min_frames=4, points='upper', velocity=False):
    features, targets, names = [], [], []
    for row in rows[:limit] if limit else rows:
        video = keypoints.get(row['name'])
        if video is None:
            continue
        kp = video['keypoints']
        if len(kp) < min_frames:
            continue
        tokens = [token for token in str(row['gloss']).split() if token]
        if not tokens or any(token not in vocabulary_index for token in tokens):
            continue
        features.append(frame_features(kp, points=points, velocity=velocity))
        targets.append([vocabulary_index[token] for token in tokens])
        names.append(row['name'])
    return features, targets, names


class PoseCTC(nn.Module):
    def __init__(self, input_dim, classes):
        super().__init__()
        self.conv = nn.Sequential(
            nn.Conv1d(input_dim, 256, 5, padding=2), nn.BatchNorm1d(256), nn.ReLU(), nn.MaxPool1d(2),
            nn.Conv1d(256, 256, 5, padding=2), nn.BatchNorm1d(256), nn.ReLU())
        self.gru = nn.GRU(256, 256, num_layers=2, batch_first=True, bidirectional=True, dropout=.2)
        self.classifier = nn.Linear(512, classes)

    def forward(self, x, lengths):
        h = self.conv(x.transpose(1, 2))
        h = h.transpose(1, 2)
        out_lengths = torch.div(lengths, 2, rounding_mode='floor')
        h, _ = self.gru(h)
        return self.classifier(h), out_lengths


def collate(batch, input_dim):
    features = [item[0] for item in batch]
    targets = [item[1] for item in batch]
    max_t = max(len(f) for f in features)
    max_l = max(len(t) for t in targets)
    x = np.zeros((len(batch), max_t, input_dim), np.float32)
    y = np.zeros((len(batch), max_l), np.int64)
    for i, (feature, target) in enumerate(zip(features, targets)):
        x[i, :len(feature)] = feature
        y[i, :len(target)] = target
    return torch.from_numpy(x), torch.from_numpy(y), torch.tensor([len(f) for f in features]), torch.tensor([len(t) for t in targets])


def greedy_decode(logits, lengths):
    predictions = []
    ids = logits.argmax(-1)
    for row, length in zip(ids, lengths):
        previous, output = -1, []
        for token in row[:int(length)].tolist():
            if token != previous and token != 0:
                output.append(token)
            previous = token
        predictions.append(output)
    return predictions


def edit_distance(a, b):
    prev = list(range(len(b) + 1))
    for i, token in enumerate(a, 1):
        current = [i]
        for j, other in enumerate(b, 1):
            current.append(min(prev[j] + 1, current[j - 1] + 1, prev[j - 1] + (token != other)))
        prev = current
    return prev[-1]


def corpus_wer(references, predictions):
    errors = sum(edit_distance(ref, hyp) for ref, hyp in zip(references, predictions))
    length = sum(len(ref) for ref in references)
    return errors / max(length, 1)


def run_epoch(model, data, input_dim, batch_size, device, optimizer=None):
    features, targets, names = data
    order = np.arange(len(features))
    if optimizer is not None:
        np.random.shuffle(order)
    total_loss, count = 0., 0
    model.train(optimizer is not None)
    for start in range(0, len(order), batch_size):
        index = order[start:start + batch_size]
        x, y, x_len, y_len = collate([(features[i], targets[i]) for i in index], input_dim)
        x, y = x.to(device), y.to(device)
        logits, out_len = model(x, x_len)
        if (out_len < y_len).any():
            continue
        log_probs = torch.log_softmax(logits, dim=-1).transpose(0, 1)
        loss = nn.functional.ctc_loss(log_probs, y, out_len, y_len, blank=0, zero_infinity=True)
        if optimizer is not None:
            optimizer.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 5.)
            optimizer.step()
        total_loss += float(loss)
        count += 1
    predictions = []
    if optimizer is None:
        with torch.no_grad():
            for start in range(0, len(features), batch_size):
                index = np.arange(start, min(start + batch_size, len(features)))
                x, _, x_len, _ = collate([(features[i], targets[i]) for i in index], input_dim)
                logits, out_len = model(x.to(device), x_len)
                predictions.extend(greedy_decode(logits.cpu(), out_len))
    return total_loss / max(count, 1), predictions, names


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--epochs', type=int, default=30)
    parser.add_argument('--batch', type=int, default=16)
    parser.add_argument('--limit', type=int, default=0)
    parser.add_argument('--lr', type=float, default=1e-3)
    parser.add_argument('--points', choices=('upper', 'all'), default='upper')
    parser.add_argument('--velocity', action='store_true')
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/pose-ctc-sentence-20261127')
    args = parser.parse_args()
    started = time.perf_counter()
    args.output.mkdir(parents=True, exist_ok=True)
    vocabulary, vocabulary_index = load_vocabulary()
    train_rows, dev_rows, test_rows = load_split('train'), load_split('dev'), load_split('test')
    names = {row['name'] for row in train_rows + dev_rows + test_rows}
    with (ANNOTATIONS / 'csl-daily-keypoints.pkl').open('rb') as f:
        keypoints = pickle.load(f)
    keypoints = {name: keypoints[name] for name in names if name in keypoints}
    train = prepare(train_rows, keypoints, vocabulary_index, args.limit,
                    points=args.points, velocity=args.velocity)
    dev = prepare(dev_rows, keypoints, vocabulary_index, points=args.points, velocity=args.velocity)
    test = prepare(test_rows, keypoints, vocabulary_index, points=args.points, velocity=args.velocity)
    del keypoints
    input_dim = train[0][0].shape[1]
    print(f'train={len(train[0])} dev={len(dev[0])} test={len(test[0])} input_dim={input_dim} classes={len(vocabulary)}', flush=True)
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    model = PoseCTC(input_dim, len(vocabulary)).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    best_wer, best_path = 1e9, args.output / 'ctc_pose.pt'
    history = []
    for epoch in range(args.epochs):
        epoch_start = time.perf_counter()
        loss, _, _ = run_epoch(model, train, input_dim, args.batch, device, optimizer)
        _, predictions, names = run_epoch(model, dev, input_dim, args.batch, device)
        references = [target for target in dev[1]]
        wer = corpus_wer(references, predictions)
        history.append(dict(epoch=epoch + 1, loss=loss, dev_wer=float(wer), elapsed_s=time.perf_counter() - epoch_start))
        print(json.dumps(history[-1]), flush=True)
        if wer < best_wer:
            best_wer = wer
            torch.save(dict(model=model.state_dict(), vocabulary=vocabulary, input_dim=input_dim,
                            point_indices=list(POINT_INDICES) if args.points == 'upper' else list(range(133)),
                            points=args.points, velocity=args.velocity, dev_wer=wer), best_path)
    checkpoint = torch.load(best_path, map_location=device)
    model.load_state_dict(checkpoint['model'])
    _, predictions, _ = run_epoch(model, test, input_dim, args.batch, device)
    test_wer = corpus_wer(test[1], predictions)
    summary = dict(best_dev_wer=float(best_wer), test_wer=float(test_wer), epochs=args.epochs,
                   train=len(train[0]), dev=len(dev[0]), test=len(test[0]), classes=len(vocabulary),
                   points=args.points, velocity=args.velocity,
                   history=history, elapsed_s=time.perf_counter() - started,
                   scope='CSL-Daily sentence gloss + official 133 points + CTC; not camera/RTMPose')
    (args.output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: summary[k] for k in ('best_dev_wer', 'test_wer', 'elapsed_s')}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()