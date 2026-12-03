"""Select mutually distinctive isolated-sign labels using pose DTW distances."""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

import argparse
import collections
import json
import pickle
import re
import time
from pathlib import Path

import numpy as np

from scripts.recognition.eval_pose_template_isolated import ANNOTATIONS, ROOT, dtw, features, load_samples


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--candidates', type=int, default=100)
    parser.add_argument('--labels', type=int, default=20)
    parser.add_argument('--min-samples', type=int, default=30)
    parser.add_argument('--representatives', type=int, default=3)
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/pose-template-labels-distinct-20261127')
    args = parser.parse_args()
    started = time.perf_counter()
    rows = [r for r in load_samples() if r['label'] != '<blank>']
    counts = collections.Counter(r['label'] for r in rows)
    candidates = [label for label, n in counts.most_common(args.candidates) if n >= args.min_samples]
    grouped = collections.defaultdict(list)
    for row in rows:
        if row['label'] not in candidates:
            continue
        match = re.search(r'_P(\d+)_', row['video_file'])
        if match:
            row['signer'] = match.group(1)
            grouped[row['label']].append(row)
    needed = {row['video_file'] for label in candidates for row in grouped[label]}
    with (ANNOTATIONS / 'csl-daily-keypoints.pkl').open('rb') as f:
        keypoints = pickle.load(f)
    keypoints = {name: keypoints[name] for name in needed if name in keypoints}
    reps = {}
    for label in candidates:
        seen, chosen = set(), []
        for row in grouped[label]:
            if row['signer'] in seen:
                continue
            video = keypoints.get(row['video_file'])
            if video is None:
                continue
            kp = video['keypoints'][row['start']:row['end']]
            if len(kp) < 3:
                continue
            chosen.append(features(kp))
            seen.add(row['signer'])
            if len(chosen) >= args.representatives:
                break
        if chosen:
            reps[label] = chosen
    labels = [label for label in candidates if label in reps]
    index = {label: i for i, label in enumerate(labels)}
    n = len(labels)
    dist = np.zeros((n, n), dtype=np.float64)
    for i, a in enumerate(labels):
        for j in range(i + 1, n):
            b = labels[j]
            values = [dtw(x, y) for x in reps[a] for y in reps[b]]
            dist[i, j] = dist[j, i] = float(np.mean(values))
    selected = [labels[0]]
    while len(selected) < min(args.labels, n):
        best, best_score = None, -1.
        for label in labels:
            if label in selected:
                continue
            score = min(dist[index[label], index[other]] for other in selected)
            if score > best_score:
                best, best_score = label, score
        selected.append(best)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'labels.json').write_text(json.dumps(selected, ensure_ascii=False), encoding='utf-8')
    report = dict(candidates=n, selected=selected,
                  mean_selected_distance=float(np.mean([dist[index[a], index[b]]
                                                        for i, a in enumerate(selected) for b in selected[i + 1:]])),
                  mean_all_distance=float(dist[np.triu_indices(n, 1)].mean()),
                  elapsed_s=time.perf_counter() - started)
    (args.output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()