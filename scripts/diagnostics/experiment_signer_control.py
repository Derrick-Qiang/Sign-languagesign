"""Controlled same-utterance, multiple-signer comparison for SLRT blanking/error."""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
import collections
import csv
import glob
import json
import time
from pathlib import Path

import numpy as np

ROOT = REPO_ROOT


def edit_distance(a, b):
    previous = list(range(len(b) + 1))
    for i, token in enumerate(a, 1):
        current = [i]
        for j, other in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (token != other)))
        previous = current
    return previous[-1]


def cecsl_pairs(limit):
    rows = []
    for path in glob.glob(str(ROOT / 'data/ce-csl/label/*.csv')):
        rows += list(csv.DictReader(open(path, encoding='utf-8-sig')))
    grouped = collections.defaultdict(list)
    for row in rows:
        grouped[row['Gloss']].append(row)
    pairs = []
    for gloss, items in grouped.items():
        chosen, seen = [], set()
        for row in items:
            if row['Translator'] in seen:
                continue
            seen.add(row['Translator'])
            chosen.append(row)
            if len(chosen) >= 2:
                break
        if len(chosen) >= 2:
            pairs.append((gloss, chosen))
    pairs.sort(key=lambda item: item[1][0]['Number'])
    return pairs[:limit]


def csl_pairs(limit):
    import gzip
    import pickle
    with gzip.open(ROOT / 'data/csl-daily/annotations-keypoints/csl.train', 'rb') as f:
        rows = pickle.load(f)
    grouped = collections.defaultdict(list)
    for row in rows:
        match = __import__('re').match(r'(S\d+)_P', row['name'])
        if match:
            grouped[match.group(1)].append(row)
    pairs = []
    for base, items in grouped.items():
        signers = {}
        for row in items:
            signers.setdefault(row['signer'], row)
        if len(signers) >= 2:
            pairs.append((base, list(signers.values())[:3]))
    pairs.sort(key=lambda item: item[0])
    return pairs[:limit]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dataset', choices=('cecsl', 'csl'), default='cecsl')
    parser.add_argument('--pairs', type=int, default=14)
    parser.add_argument('--slrt-config', type=Path, default=ROOT / 'artifacts/linux-runtime/slrt.json')
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/signer-control-20261128')
    args = parser.parse_args()
    started = time.perf_counter()
    from slbridge.slrt.assets import SLRTConfig
    from slbridge.slrt.backend import SLRTBackend
    backend = SLRTBackend(SLRTConfig.from_file(args.slrt_config))
    results = []
    try:
        backend.runtime.predict(np.zeros((16, 320, 320, 3), np.uint8), np.zeros((16, 133, 3), np.float32))
        if args.dataset == 'cecsl':
            pairs = cecsl_pairs(args.pairs)
            for gloss, items in pairs:
                reference = [token for token in gloss.split('/') if token]
                group = []
                for row in items:
                    split = row['Number'].split('-')[0]
                    video = ROOT / 'data/ce-csl/video' / split / row['Translator'] / f"{row['Number']}.mp4"
                    if not video.is_file():
                        continue
                    windows = []
                    outcome = backend.recognize_video(video, window_sink=windows.append)
                    predicted = [str(token) for token in outcome.get('gloss_sequence', [])]
                    blank = sum(1 for window in windows if int(window.get('top_id', 0)) == 0)
                    group.append(dict(signer=row['Translator'], blank_ratio=blank / max(len(windows), 1),
                                      words=len(predicted), wer=edit_distance(predicted, reference) / max(len(reference), 1)))
                if len(group) >= 2:
                    results.append(dict(utterance=gloss, reference_words=len(reference), members=group))
        else:
            pairs = csl_pairs(args.pairs)
            for base, items in pairs:
                reference = str(items[0]['gloss']).split()
                group = []
                for row in items:
                    video = ROOT / 'data/csl-daily/raw-video' / f"{row['name']}.mp4"
                    if not video.is_file():
                        continue
                    windows = []
                    outcome = backend.recognize_video(video, window_sink=windows.append)
                    predicted = [str(token) for token in outcome.get('gloss_sequence', [])]
                    blank = sum(1 for window in windows if int(window.get('top_id', 0)) == 0)
                    group.append(dict(signer=str(row['signer']), blank_ratio=blank / max(len(windows), 1),
                                      words=len(predicted), wer=edit_distance(predicted, reference) / max(len(reference), 1)))
                if len(group) >= 2:
                    results.append(dict(utterance=base, reference_words=len(reference), members=group))
    finally:
        backend.close()
    blank_ranges = [max(m['blank_ratio'] for m in r['members']) - min(m['blank_ratio'] for m in r['members']) for r in results]
    wer_ranges = [max(m['wer'] for m in r['members']) - min(m['wer'] for m in r['members']) for r in results]
    all_members = [m for r in results for m in r['members']]
    summary = dict(dataset=args.dataset, utterances=len(results), samples=len(all_members),
                   mean_blank_ratio=float(np.mean([m['blank_ratio'] for m in all_members])),
                   mean_wer=float(np.mean([m['wer'] for m in all_members])),
                   mean_within_utterance_blank_range=float(np.mean(blank_ranges)) if blank_ranges else None,
                   mean_within_utterance_wer_range=float(np.mean(wer_ranges)) if wer_ranges else None,
                   rows=results, elapsed_s=time.perf_counter() - started,
                   scope='same utterance, multiple signers, same dataset/scene/resolution; SLRT offline')
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / f'summary_{args.dataset}.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: summary[k] for k in ('dataset', 'utterances', 'samples', 'mean_blank_ratio', 'mean_wer',
                                               'mean_within_utterance_blank_range', 'mean_within_utterance_wer_range', 'elapsed_s')},
                     ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()