"""Measure how background, face occlusion, blur and lighting change SLRT blanking."""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = REPO_ROOT
VARIANTS = ('original', 'bg_gray', 'bg_noise', 'face_black', 'blur', 'dark')


def edit_distance(a, b):
    previous = list(range(len(b) + 1))
    for i, token in enumerate(a, 1):
        current = [i]
        for j, other in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (token != other)))
        previous = current
    return previous[-1]


def perturb(frame, variant, rng):
    height, width = frame.shape[:2]
    if variant == 'original':
        return frame
    if variant.startswith('scale'):
        scale = int(variant[5:]) / 100
        resized = cv2.resize(frame, (max(2, int(width * scale)), max(2, int(height * scale))))
        out = np.zeros((512, 512, 3), np.uint8)
        nh, nw = resized.shape[:2]
        x, y = (512 - nw) // 2, (512 - nh) // 2
        out[y:y + nh, x:x + nw] = resized
        return out
    if variant == 'letterbox':
        out = np.zeros((512, 512, 3), np.uint8)
        out[112:400] = cv2.resize(frame, (512, 288))
        return out
    if variant in ('bg_gray', 'bg_noise'):
        out = frame.copy()
        left, right = int(width * .1), int(width * .9)
        if variant == 'bg_gray':
            out[:, :left] = 128
            out[:, right:] = 128
        else:
            noise = rng.integers(0, 256, (height, width, 3), dtype=np.uint8)
            out[:, :left] = noise[:, :left]
            out[:, right:] = noise[:, right:]
        return out
    if variant == 'face_black':
        out = frame.copy()
        out[int(height * .05):int(height * .35), int(width * .3):int(width * .7)] = 0
        return out
    if variant == 'blur':
        return cv2.GaussianBlur(frame, (11, 11), 5)
    if variant == 'dark':
        return np.clip(frame.astype(np.float32) * .5, 0, 255).astype(np.uint8)
    raise ValueError(variant)


def write_variant(source, target, variant, rng):
    capture = cv2.VideoCapture(str(source))
    fps = capture.get(cv2.CAP_PROP_FPS) or 30
    frames = []
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        frames.append(perturb(frame, variant, rng))
    capture.release()
    if not frames:
        raise RuntimeError(f'No frames in {source}')
    height, width = frames[0].shape[:2]
    writer = cv2.VideoWriter(str(target), cv2.VideoWriter_fourcc(*'mp4v'), fps, (width, height))
    for frame in frames:
        writer.write(frame)
    writer.release()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source-run', type=Path, default=ROOT / 'artifacts/train-accuracy-linux-20261123')
    parser.add_argument('--slrt-config', type=Path, default=ROOT / 'artifacts/linux-runtime/slrt.json')
    parser.add_argument('--samples', type=int, default=10)
    parser.add_argument('--variants', default=','.join(VARIANTS))
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/blank-perturbation-20261128')
    parser.add_argument('--seed', type=int, default=0)
    args = parser.parse_args()
    started = time.perf_counter()
    variants = [item for item in args.variants.split(',') if item]
    from slbridge.slrt.assets import SLRTConfig
    from slbridge.slrt.backend import SLRTBackend
    manifest = json.loads((args.source_run / 'manifest.json').read_text(encoding='utf-8'))
    samples = [s for s in manifest['samples'] if s.get('kind') == 'positive'][:args.samples]
    records = {r['sample_id']: r for r in json.loads((args.source_run / 'eval/records.json').read_text(encoding='utf-8'))}
    config = SLRTConfig.from_file(args.slrt_config)
    backend = SLRTBackend(config)
    rng = np.random.default_rng(args.seed)
    try:
        backend.runtime.predict(np.zeros((16, 320, 320, 3), np.uint8), np.zeros((16, 133, 3), np.float32))
        results = {}
        for variant in variants:
            directory = args.output / 'variants' / variant
            directory.mkdir(parents=True, exist_ok=True)
            rows = []
            for sample in samples:
                target = directory / f"{sample['sample_id']}.mp4"
                write_variant(sample['video'], target, variant, rng)
                windows = []
                outcome = backend.recognize_video(target, window_sink=windows.append)
                glosses = [str(token) for token in outcome.get('gloss_sequence', [])]
                reference = str(records.get(sample['sample_id'], {}).get('gt_gloss', '')).split()
                blank = sum(1 for window in windows if int(window.get('top_id', 0)) == 0)
                rows.append(dict(sample_id=sample['sample_id'], windows=len(windows), blank=blank,
                                 blank_ratio=blank / max(len(windows), 1),
                                 mean_top_probability=float(np.mean([w.get('top_probability', 0.) for w in windows])) if windows else None,
                                 words=len(glosses), reference_words=len(reference),
                                 recall=len(set(glosses) & set(reference)) / max(len(reference), 1),
                                 wer=edit_distance(glosses, reference) / max(len(reference), 1)))
                print(json.dumps(dict(variant=variant, **{k: rows[-1][k] for k in
                     ('sample_id', 'windows', 'blank_ratio', 'words', 'reference_words', 'wer')}), ensure_ascii=False), flush=True)
            results[variant] = dict(
                blank_ratio=float(np.mean([r['blank_ratio'] for r in rows])),
                mean_top_probability=float(np.mean([r['mean_top_probability'] for r in rows if r['mean_top_probability'] is not None])),
                words=float(np.mean([r['words'] for r in rows])),
                recall=float(np.mean([r['recall'] for r in rows])),
                wer=float(np.mean([r['wer'] for r in rows])), rows=rows)
        summary = dict(samples=len(samples), variants=results, elapsed_s=time.perf_counter() - started,
                       scope='CSL-Daily seen-train clips with synthetic background/face/blur/dark perturbations; SLRT offline; not camera')
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
        for variant, value in results.items():
            print(f"{variant}: blank={value['blank_ratio']:.3f} top_prob={value['mean_top_probability']:.3f} "
                  f"words={value['words']:.1f} recall={value['recall']:.3f} wer={value['wer']:.3f}", flush=True)
    finally:
        backend.close()


if __name__ == '__main__':
    main()