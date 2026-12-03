"""Measure SLRT blanking/error on CE-CSL cross-signer test videos."""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
import collections
import csv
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--label', type=Path, default=ROOT / 'data/ce-csl/label/test.csv')
    parser.add_argument('--video-root', type=Path, default=ROOT / 'data/ce-csl/video/test')
    parser.add_argument('--slrt-config', type=Path, default=ROOT / 'artifacts/linux-runtime/slrt.json')
    parser.add_argument('--per-signer', type=int, default=3)
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/cecsl-cross-signer-20261128')
    args = parser.parse_args()
    started = time.perf_counter()
    from slbridge.slrt.assets import SLRTConfig
    from slbridge.slrt.backend import SLRTBackend
    rows = list(csv.DictReader(open(args.label, encoding='utf-8-sig')))
    grouped = collections.defaultdict(list)
    for row in rows:
        grouped[row['Translator']].append(row)
    chosen = [row for signer in sorted(grouped) for row in grouped[signer][:args.per_signer]]
    vocab = set(json.loads((ROOT / 'data/csl-daily/annotations-keypoints/csl_iso_with_blank.vocab').read_text(encoding='utf-8')))
    backend = SLRTBackend(SLRTConfig.from_file(args.slrt_config))
    results = []
    try:
        backend.runtime.predict(np.zeros((16, 320, 320, 3), np.uint8), np.zeros((16, 133, 3), np.float32))
        for row in chosen:
            video = args.video_root / row['Translator'] / f"{row['Number']}.mp4"
            if not video.is_file():
                continue
            windows = []
            outcome = backend.recognize_video(video, window_sink=windows.append)
            predicted = [str(token) for token in outcome.get('gloss_sequence', [])]
            reference = [token for token in row['Gloss'].split('/') if token]
            blank = sum(1 for window in windows if int(window.get('top_id', 0)) == 0)
            result = dict(number=row['Number'], translator=row['Translator'], windows=len(windows),
                          blank_ratio=blank / max(len(windows), 1),
                          mean_top_probability=float(np.mean([w.get('top_probability', 0.) for w in windows])) if windows else None,
                          words=len(predicted), reference_words=len(reference),
                          recall=len(set(predicted) & set(reference)) / max(len(reference), 1),
                          reference_in_vocab=len([t for t in reference if t in vocab]),
                          recall_in_vocab=len(set(predicted) & {t for t in reference if t in vocab}) / max(len([t for t in reference if t in vocab]), 1),
                          wer=edit_distance(predicted, reference) / max(len(reference), 1),
                          reference_oov=sum(token not in vocab for token in reference) / max(len(reference), 1))
            results.append(result)
            print(json.dumps(result, ensure_ascii=False), flush=True)
        summary = dict(samples=len(results), signers=len({r['translator'] for r in results}),
                       blank_ratio=float(np.mean([r['blank_ratio'] for r in results])),
                       mean_top_probability=float(np.mean([r['mean_top_probability'] for r in results if r['mean_top_probability'] is not None])),
                       words=float(np.mean([r['words'] for r in results])),
                       reference_words=float(np.mean([r['reference_words'] for r in results])),
                       recall=float(np.mean([r['recall'] for r in results])),
                       recall_in_vocab=float(np.mean([r['recall_in_vocab'] for r in results])),
                       per_signer={s: dict(n=sum(1 for r in results if r['translator'] == s),
                                           blank_ratio=float(np.mean([r['blank_ratio'] for r in results if r['translator'] == s])),
                                           recall_in_vocab=float(np.mean([r['recall_in_vocab'] for r in results if r['translator'] == s])))
                                   for s in sorted({r['translator'] for r in results})},
                       wer=float(np.mean([r['wer'] for r in results])),
                       reference_oov=float(np.mean([r['reference_oov'] for r in results])),
                       rows=results, elapsed_s=time.perf_counter() - started,
                       scope='CE-CSL test, 1920x1080, different signers/scenes; SLRT trained on CSL-Daily; cross-signer+cross-domain')
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({k: summary[k] for k in ('samples', 'signers', 'blank_ratio', 'mean_top_probability',
                                                   'words', 'reference_words', 'recall', 'recall_in_vocab', 'wer', 'reference_oov', 'elapsed_s')},
                         ensure_ascii=False), flush=True)
    finally:
        backend.close()


if __name__ == '__main__':
    main()