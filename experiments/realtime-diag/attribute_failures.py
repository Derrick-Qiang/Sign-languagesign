"""Offline attribution of SLRT failures and boundary effects.

Reads a dense-window run produced by ``dense_windows.py``. References are used
only after inference, for grouping and scoring; they never reach the model.

    python experiments/realtime-diag/attribute_failures.py \
        --run-dir experiments/realtime-diag/runs/<id> \
        --reference-gloss "你 房子 人 多少"
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
for path in (str(ROOT), str(HERE)):
    if path not in sys.path:
        sys.path.insert(0, path)

from common import read_json, read_jsonl, write_json  # noqa: E402


def load_run(run_dir):
    import numpy as np
    run_dir = Path(run_dir).resolve()
    manifest = read_json(run_dir / 'manifest.json')
    summary = read_json(run_dir / 'summary.json')
    repeat = run_dir / 'repeat-01'
    windows = read_jsonl(repeat / 'windows.jsonl')
    events = read_jsonl(repeat / 'events.jsonl')
    with np.load(repeat / 'scores.npz', allow_pickle=False) as data:
        vocabulary = json.loads(str(data['vocabulary_json'].item()))
        ensemble = data['ensemble'].copy()
        constrained = data['constrained'].copy()
        heads = data['heads'].copy() if 'heads' in data.files else None
        anchor_time = data['anchor_time'].copy()
    return dict(run_dir=run_dir, manifest=manifest, summary=summary, windows=windows,
                events=events, vocabulary=vocabulary, ensemble=ensemble,
                constrained=constrained, heads=heads, anchor_time=anchor_time)


def word_support(run, word, *, a_threshold, b_threshold, score_key):
    if word not in run['vocabulary']:
        return dict(word=word, in_vocabulary=False)
    index = run['vocabulary'].index(word)
    scores = run[score_key]
    column = scores[:, index]
    peak_index = int(column.argmax())
    peak = float(column[peak_index])
    ranks = (scores > scores[:, index:index + 1]).sum(1) + 1
    top1 = int((scores.argmax(1) == index).sum())
    top5 = int((ranks <= 5).sum())
    window = run['windows'][peak_index] if peak_index < len(run['windows']) else {}
    published = word in run['summary']['repeats'][0]['gloss_sequence']
    if peak >= a_threshold and not published:
        group = 'A_decode_failure'
    elif peak < b_threshold:
        group = 'B_no_class_support'
    else:
        group = 'uncertain_band'
    row = dict(word=word, in_vocabulary=True, class_index=index, peak_score=peak,
               peak_window=peak_index, peak_anchor_frame=window.get('anchor_frame'),
               peak_anchor_time=window.get('anchor_time'),
               peak_left_edge_repeats=window.get('left_edge_repeats'),
               best_rank=int(ranks.min()), top1_windows=top1, top5_windows=top5,
               published_in_gloss=published, group=group, score_key=score_key)
    if run['heads'] is not None:
        row['head_peaks'] = {name: float(run['heads'][:, position, index].max())
                             for position, name in enumerate(('rgb', 'pose', 'fuse'))}
        row['head_top1_windows'] = {name: int((run['heads'][:, position].argmax(1) == index).sum())
                                    for position, name in enumerate(('rgb', 'pose', 'fuse'))}
    return row


def region_summary(windows):
    rows = [w.get('pose_region') for w in windows if w.get('pose_region')]
    if not rows:
        return dict(windows_with_region=0)
    totals = {key: sum(int(r.get(key) or 0) for r in rows)
              for key in ('bodies_visible', 'bodies_outside', 'hands_visible', 'hands_outside',
                          'face_visible', 'face_outside', 'fingertips_visible',
                          'fingertips_outside')}
    fractions = [float(r.get('outside_fraction') or 0.) for r in rows]
    return dict(windows_with_region=len(rows), **totals,
                hands_outside_fraction=(totals['hands_outside'] / totals['hands_visible']
                                        if totals['hands_visible'] else None),
                fingertips_outside_fraction=(totals['fingertips_outside'] / totals['fingertips_visible']
                                             if totals['fingertips_visible'] else None),
                face_outside_fraction=(totals['face_outside'] / totals['face_visible']
                                       if totals['face_visible'] else None),
                windows_with_any_outside=int(sum(f > 0 for f in fractions)),
                mean_outside_fraction=sum(fractions) / len(fractions),
                max_outside_fraction=max(fractions))


def boundary_summary(run):
    edge = [w for w in run['windows'] if int(w.get('left_edge_repeats') or 0) > 0]
    finals = [e for e in run['events'] if e.get('status') == 'final']
    first = finals[0] if finals else None
    first_window = None
    if first is not None:
        anchor = first.get('time_range', [None])[0]
        first_window = next((w for w in run['windows'] if w.get('anchor_time') == anchor), None)
    edge_anchor = max((int(w.get('left_edge_repeats') or 0) for w in run['windows']), default=0)
    return dict(windows_with_left_edge_repeats=len(edge), max_left_edge_repeats=edge_anchor,
                first_final_gloss=(first or {}).get('gloss'),
                first_final_anchor_time=(first_window or {}).get('anchor_time'),
                first_final_left_edge_repeats=(first_window or {}).get('left_edge_repeats'),
                edge_padded_top1={str(int(w.get('top_id') or 0)): sum(
                    1 for x in edge if int(x.get('top_id') or 0) == int(w.get('top_id') or 0))
                    for w in edge})


def parse_grid(value):
    specs = []
    for item in (value or '').split(','):
        item = item.strip()
        if not item:
            continue
        parts = item.split(':')
        if len(parts) != 3:
            raise ValueError(f'Expected stride:vote:soft_blank, got {item}')
        stride, vote, soft = int(parts[0]), int(parts[1]), parts[2]
        specs.append(dict(stride=stride, vote=vote,
                          soft_blank=None if soft.lower() == 'none' else float(soft)))
    return specs


def replay_decoder(run, spec, *, score_key, window_size=16, fps=None):
    from slbridge.slrt.decoder import IncrementalGlossDecoder
    scores = run[score_key]
    fps = fps or run['manifest']['fps']
    half_left, half_right = window_size // 2 - 1, window_size // 2
    decoder = IncrementalGlossDecoder(run['vocabulary'], vote_size=spec['vote'],
                                      soft_blank_threshold=spec['soft_blank'], top_k=3)
    events = []
    for index in range(0, len(scores), spec['stride']):
        anchor = float(run['anchor_time'][index])
        events += decoder.push(scores[index], anchor_time=anchor,
                               available_time=anchor + half_right / fps,
                               evidence_range=(anchor - half_left / fps, anchor + half_right / fps))
    events += decoder.flush()
    return [e['gloss'] for e in events if e.get('status') == 'final']


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--reference-gloss', default=None,
                        help='Space-separated Gloss tokens; used only after inference')
    parser.add_argument('--watch', default=None,
                        help='Comma-separated words; defaults to the reference tokens')
    parser.add_argument('--a-threshold', type=float, default=0.20,
                        help='Correct class at/above this peak with no publication -> A group')
    parser.add_argument('--b-threshold', type=float, default=0.05,
                        help='Correct class below this peak -> B group')
    parser.add_argument('--scores', choices=('raw', 'constrained'), default='constrained')
    parser.add_argument('--grid', default=None,
                        help='Optional stride:vote:soft_blank list, e.g. 1:3:0.25,2:3:0.25,4:3:0.25')
    parser.add_argument('--output-dir', type=Path)
    args = parser.parse_args(argv)
    if args.a_threshold <= args.b_threshold:
        parser.error('--a-threshold must exceed --b-threshold')

    run = load_run(args.run_dir)
    score_key = 'ensemble' if args.scores == 'raw' else 'constrained'
    reference = (args.reference_gloss or '').split()
    watch = [w.strip() for w in (args.watch or '').split(',') if w.strip()] or reference

    attribution = dict(
        run_dir=str(run['run_dir']), input_protocol=run['manifest']['input_protocol'],
        input_identity=run['manifest'].get('input_identity'),
        score_key=score_key, score_scope='uncalibrated class probabilities, not P(correct)',
        thresholds=dict(A_peak_at_or_above=args.a_threshold, B_peak_below=args.b_threshold),
        reference=reference, reference_used_in_model=False,
        groups={group: [] for group in ('A_decode_failure', 'B_no_class_support', 'uncertain_band')},
        region=region_summary(run['windows']), boundary=boundary_summary(run),
        windows=len(run['windows']), heads_available=run['heads'] is not None)

    for word in watch:
        row = word_support(run, word, a_threshold=args.a_threshold, b_threshold=args.b_threshold,
                           score_key=score_key)
        attribution['groups'][row.get('group', 'B_no_class_support')].append(row)

    if reference:
        from experiments.p1.eval.metrics import wer_breakdown
        attribution['final_wer'] = wer_breakdown(' '.join(reference),
                                                 ' '.join(run['summary']['repeats'][0]['gloss_sequence']))
        specs = parse_grid(args.grid) if args.grid else [dict(
            stride=run['manifest']['config']['stride'], vote=run['manifest']['config']['vote_size'],
            soft_blank=run['manifest']['config'].get('soft_blank_threshold'))]
        replays = []
        for spec in specs:
            gloss = replay_decoder(run, spec, score_key=score_key)
            replays.append(dict(spec=spec, gloss=gloss,
                                wer=wer_breakdown(' '.join(reference), ' '.join(gloss)),
                                scope='Anchor subsampling replay over cached scores; not re-inference.'))
        attribution['decoder_replays'] = replays

    output = (args.output_dir or run['run_dir']).resolve()
    write_json(output / 'attribution.json', attribution)
    lines = ['# Failures and boundary attribution', '',
             f'- run: `{run["run_dir"]}`', f'- input: {run["manifest"]["input_protocol"]}',
             f'- windows: {attribution["windows"]}; heads available: {attribution["heads_available"]}',
             '', '## Word support', '']
    for group, rows in attribution['groups'].items():
        lines.append(f'### {group}')
        if not rows:
            lines.append('- none')
        for row in rows:
            if not row.get('in_vocabulary', True):
                lines.append(f'- `{row["word"]}`: not in the SLRT vocabulary')
                continue
            lines.append(f'- `{row["word"]}` peak {row["peak_score"]:.6f} at frame '
                         f'{row["peak_anchor_frame"]} (rank {row["best_rank"]}, '
                         f'top1 {row["top1_windows"]}, top5 {row["top5_windows"]})')
        lines.append('')
    lines += ['## Effective-region coverage', '', f'- {json.dumps(attribution["region"], ensure_ascii=False)}',
              '', '## Boundary', '', f'- {json.dumps(attribution["boundary"], ensure_ascii=False)}', '']
    if 'decoder_replays' in attribution:
        lines += ['## Decoder replays', '']
        for row in attribution['decoder_replays']:
            lines.append(f'- {row["spec"]}: {row["gloss"]} WER {row["wer"]["wer"]}')
        lines.append('')
    (output / 'attribution.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps(attribution, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())