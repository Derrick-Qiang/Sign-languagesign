"""Single-variable CE-CSL framing comparison: direct stretch vs square cover."""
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
from datetime import datetime, timezone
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


def select_rows(label, per_signer, max_samples):
    rows = list(csv.DictReader(open(label, encoding='utf-8-sig')))
    grouped = collections.defaultdict(list)
    for row in rows:
        grouped[row['Translator']].append(row)
    chosen = [row for signer in sorted(grouped) for row in grouped[signer][:per_signer]]
    return chosen[:max_samples] if max_samples else chosen


def recognize_cover(backend, video, size, window_sink):
    from slbridge.sources import FramePacket
    from slbridge.slrt.backend import video_packets
    from slbridge.slrt.framing import cover_square

    stream = backend.new_stream(video_path=video, window_sink=window_sink)
    packets = video_packets(video)
    try:
        for packet in packets:
            frame = cover_square(packet.image, size=size)
            stream.feed(FramePacket(frame, packet.timestamp, packet.frame_index, packet.source_id))
        stream.flush()
        return stream.result()
    finally:
        packets.close()
        stream.close()


def score(outcome, reference, vocab, windows):
    predicted = [str(token) for token in outcome.get('gloss_sequence', [])]
    blank = sum(1 for window in windows if int(window.get('top_id', 0)) == 0)
    in_vocab = [token for token in reference if token in vocab]
    distance = edit_distance(predicted, reference)
    return dict(
        windows=len(windows),
        blank_ratio=blank / max(len(windows), 1),
        mean_top_probability=float(np.mean([w.get('top_probability', 0.) for w in windows])) if windows else None,
        words=len(predicted),
        reference_words=len(reference),
        edits=distance,
        recall=len(set(predicted) & set(reference)) / max(len(reference), 1),
        reference_in_vocab=len(in_vocab),
        recall_in_vocab=len(set(predicted) & set(in_vocab)) / max(len(in_vocab), 1),
        wer=distance / max(len(reference), 1),
        reference_oov=sum(token not in vocab for token in reference) / max(len(reference), 1),
        frames_received=outcome.get('frames_received'),
        windows_processed=outcome.get('windows_processed'),
        quality_rejected_frames=outcome.get('quality_rejected_frames'),
        dropped_frames=outcome.get('dropped_frames'),
    )


def aggregate(results):
    signers = sorted({row['translator'] for row in results})
    reference_words = sum(row['reference_words'] for row in results)
    edits = sum(row['edits'] for row in results)
    return dict(
        samples=len(results),
        signers=len(signers),
        blank_ratio=float(np.mean([row['blank_ratio'] for row in results])),
        words=float(np.mean([row['words'] for row in results])),
        reference_words=float(np.mean([row['reference_words'] for row in results])),
        recall=float(np.mean([row['recall'] for row in results])),
        recall_in_vocab=float(np.mean([row['recall_in_vocab'] for row in results])),
        wer=float(np.mean([row['wer'] for row in results])),
        corpus_wer=edits / max(reference_words, 1),
        reference_oov=float(np.mean([row['reference_oov'] for row in results])),
        quality_rejected_frames=sum(row['quality_rejected_frames'] or 0 for row in results),
        dropped_frames=sum(row['dropped_frames'] or 0 for row in results),
        frames_received=sum(row['frames_received'] or 0 for row in results),
        per_signer={
            signer: dict(
                n=sum(1 for row in results if row['translator'] == signer),
                blank_ratio=float(np.mean([row['blank_ratio'] for row in results if row['translator'] == signer])),
                recall_in_vocab=float(np.mean([row['recall_in_vocab'] for row in results if row['translator'] == signer])),
                wer=float(np.mean([row['wer'] for row in results if row['translator'] == signer])),
            )
            for signer in signers
        },
    )


def compare(baseline, variant):
    by_number = {row['number']: row for row in baseline}
    rows = []
    for row in variant:
        base = by_number.get(row['number'])
        if base is None:
            continue
        rows.append(dict(
            number=row['number'],
            translator=row['translator'],
            delta_wer=row['wer'] - base['wer'],
            delta_recall_in_vocab=row['recall_in_vocab'] - base['recall_in_vocab'],
            delta_blank_ratio=row['blank_ratio'] - base['blank_ratio'],
        ))
    return dict(
        samples=len(rows),
        mean_delta_wer=float(np.mean([row['delta_wer'] for row in rows])) if rows else None,
        mean_delta_recall_in_vocab=float(np.mean([row['delta_recall_in_vocab'] for row in rows])) if rows else None,
        mean_delta_blank_ratio=float(np.mean([row['delta_blank_ratio'] for row in rows])) if rows else None,
        wer_improved=sum(1 for row in rows if row['delta_wer'] < -1e-12),
        wer_worse=sum(1 for row in rows if row['delta_wer'] > 1e-12),
        wer_tied=sum(1 for row in rows if abs(row['delta_wer']) <= 1e-12),
        rows=rows,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--label', type=Path, default=ROOT / 'data/ce-csl/label/test.csv')
    parser.add_argument('--video-root', type=Path, default=ROOT / 'data/ce-csl/video/test')
    parser.add_argument('--vocab', type=Path,
                        default=ROOT / 'data/csl-daily/annotations-keypoints/csl_iso_with_blank.vocab')
    parser.add_argument('--slrt-config', type=Path, default=ROOT / 'artifacts/linux-runtime/slrt.json')
    parser.add_argument('--per-signer', type=int, default=4)
    parser.add_argument('--max-samples', type=int, default=0)
    parser.add_argument('--framings', default='stretch,cover')
    parser.add_argument('--cover-size', type=int, default=512)
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/cecsl-framing-20261128')
    args = parser.parse_args()

    framings = [value.strip() for value in args.framings.split(',') if value.strip()]
    if not framings or any(value not in {'stretch', 'cover'} for value in framings):
        raise SystemExit('--framings must contain stretch and/or cover')
    if 'cover' in framings and args.cover_size < 1:
        raise SystemExit('--cover-size must be positive')

    from slbridge.slrt.assets import SLRTConfig, sha256
    from slbridge.slrt.backend import SLRTBackend

    config = SLRTConfig.from_file(args.slrt_config)
    vocab = set(json.loads(args.vocab.read_text(encoding='utf-8')))
    rows = select_rows(args.label, args.per_signer, args.max_samples)
    backend = SLRTBackend(config)
    started = time.perf_counter()
    samples = []
    results = {framing: [] for framing in framings}
    try:
        backend.runtime.predict(np.zeros((16, 320, 320, 3), np.uint8), np.zeros((16, 133, 3), np.float32))
        for row in rows:
            video = args.video_root / row['Translator'] / f"{row['Number']}.mp4"
            if not video.is_file():
                continue
            reference = [token for token in row['Gloss'].split('/') if token]
            samples.append(dict(number=row['Number'], translator=row['Translator'], video=str(video),
                                video_sha256=sha256(video), reference=reference))
            for framing in framings:
                windows = []
                if framing == 'stretch':
                    outcome = backend.recognize_video(video, window_sink=windows.append)
                else:
                    outcome = recognize_cover(backend, video, args.cover_size, windows.append)
                item = dict(number=row['Number'], translator=row['Translator'], framing=framing,
                            **score(outcome, reference, vocab, windows))
                results[framing].append(item)
                print(json.dumps({k: item[k] for k in ('number', 'translator', 'framing', 'blank_ratio',
                                                       'recall_in_vocab', 'wer', 'quality_rejected_frames',
                                                       'dropped_frames')}, ensure_ascii=False), flush=True)
    finally:
        backend.close()

    args.output.mkdir(parents=True, exist_ok=True)
    manifest = dict(
        experiment='cecsl_framing_single_variable',
        created_at=datetime.now(timezone.utc).isoformat(),
        framings=framings,
        cover_size=args.cover_size if 'cover' in framings else None,
        slrt_config_path=str(args.slrt_config),
        slrt_config=config.to_dict(),
        checkpoint_sha256=sha256(Path(config.checkpoint_path)),
        vocabulary_sha256=sha256(Path(config.vocabulary_path)),
        label=str(args.label),
        video_root=str(args.video_root),
        per_signer=args.per_signer,
        samples=samples,
        scope='CE-CSL test; same samples/model/decode; only frame geometry differs',
        stretch_definition='canonical_frame direct resize of the full frame to 320x320',
        cover_definition=f'center-crop to square then resize to {args.cover_size} before canonical_frame',
        elapsed_s=time.perf_counter() - started,
    )
    (args.output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')

    summaries = {}
    for framing in framings:
        if not results[framing]:
            continue
        summary = aggregate(results[framing])
        summaries[framing] = summary
        (args.output / f'summary_{framing}.json').write_text(
            json.dumps(dict(summary, rows=results[framing]), ensure_ascii=False, indent=2), encoding='utf-8')
        (args.output / f'samples_{framing}.jsonl').write_text(
            '\n'.join(json.dumps(row, ensure_ascii=False) for row in results[framing]) + '\n', encoding='utf-8')

    comparison = None
    if 'stretch' in summaries and 'cover' in summaries:
        comparison = compare(results['stretch'], results['cover'])
        (args.output / 'comparison.json').write_text(json.dumps(comparison, ensure_ascii=False, indent=2),
                                                     encoding='utf-8')

    print(json.dumps(dict(
        output=str(args.output),
        summaries={name: {k: value[k] for k in ('samples', 'signers', 'blank_ratio', 'recall_in_vocab',
                                                 'wer', 'corpus_wer', 'quality_rejected_frames', 'dropped_frames')}
                   for name, value in summaries.items()},
        comparison={k: comparison[k] for k in ('samples', 'mean_delta_wer', 'mean_delta_recall_in_vocab',
                                               'wer_improved', 'wer_worse', 'wer_tied')} if comparison else None,
        elapsed_s=manifest['elapsed_s'],
    ), ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()