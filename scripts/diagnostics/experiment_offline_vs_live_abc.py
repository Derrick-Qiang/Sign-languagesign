"""A/B/C pairing for the offline-vs-live question.

A = file inference (existing ``clip`` or ``raw`` record for the same video)
B = paced WS live replay (``live`` record plus raw ``outputs/*.json`` events)
C = real camera sessions (``live-events`` status snapshots, manual boundaries)

Nothing is re-run: the script joins existing artifacts and reports the paired
A-vs-B delta together with the link diagnostics that could explain a gap.
Ground truth stays in ``eval/``; ``manifest.json`` is guarded by ``gt_guard``.
"""

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
import asyncio
import base64
import hashlib
import json
from pathlib import Path
import sys

ROOT = REPO_ROOT
from experiments.p1.gt_guard import assert_gt_clean


NEUTRAL_EDIT = 0.98
DEGRADED_EDIT = 0.95
SUMMARY_KEYS = ('frames_processed', 'dropped_input_frames', 'quality_rejected_frames',
                'window_count', 'blank_windows', 'windows_processed', 'current_stride',
                'max_stride', 'translation_deferred', 'translation_rejected',
                'mean_top_probability', 'top_window_classes', 'stride_changes')


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, data, evaluation=False):
    if not evaluation:
        assert_gt_clean(data, context=str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def text_metrics(pairs):
    """Canonical sentence metrics; degrade to edit/exact when sacrebleu is absent."""
    from experiments.p1.eval import metrics as m
    try:
        return m.corpus_metrics_cslt(pairs)
    except ModuleNotFoundError as error:
        normalized = [(m.normalize_text(a), m.normalize_text(b)) for a, b in pairs]
        edits = [m.edit_similarity(a, b) for a, b in normalized]
        return dict(n=len(pairs),
                    metric_definition_version=getattr(m, 'METRIC_DEFINITION_VERSION', None),
                    mean_char_edit_similarity=round(sum(edits) / len(edits), 4) if edits else None,
                    exact_match_count=sum(1 for a, b in normalized if a == b),
                    bleu_unavailable=f'{getattr(error, "name", error)} is not installed')


def pair_records(live_records, baseline_field):
    """Join the baseline text (A) with the live text (B) for every identical sample."""
    rows = []
    for record in live_records:
        baseline = record[baseline_field]
        live = record['live']
        rows.append(dict(
            sample_id=record['sample_id'],
            signer_id=record.get('signer_id', record.get('signer')),
            source_split=record.get('source_split'),
            ref_sentence_upstream=record['ref_sentence_upstream'],
            gt_gloss=record.get('gt_gloss'),
            baseline_text=baseline.get('text'),
            baseline_status=baseline.get('request_status'),
            live_text=live.get('text'),
            live_status=live.get('request_status'),
            live_gloss=live.get('predicted_gloss'),
            live_summary={k: (live.get('summary') or {}).get(k) for k in SUMMARY_KEYS}))
    return rows


def _event_diagnostics(outputs_dir):
    resets, codes = {}, {}
    samples = errors = events = 0
    for path in sorted(Path(outputs_dir).glob('*.json')):
        data = read(path)
        samples += 1
        errors += bool(data.get('error'))
        for event in data.get('events') or []:
            events += 1
            if event.get('type') == 'utterance_reset':
                resets[event.get('reason')] = resets.get(event.get('reason'), 0) + 1
            elif event.get('type') == 'error':
                codes[event.get('code')] = codes.get(event.get('code'), 0) + 1
    return dict(samples=samples, error_samples=errors, event_count=events,
                utterance_reset_reasons=dict(sorted(resets.items())),
                error_codes=dict(sorted(codes.items())),
                input_discontinuity_resets=resets.get('input_discontinuity', 0))


def _summary_diagnostics(rows):
    summaries = [row['live_summary'] for row in rows]
    windows = sum(x.get('window_count') or 0 for x in summaries)
    blank = sum(x.get('blank_windows') or 0 for x in summaries)
    return dict(
        samples_with_dropped_input_frames=sum(1 for x in summaries if x.get('dropped_input_frames')),
        total_dropped_input_frames=sum(x.get('dropped_input_frames') or 0 for x in summaries),
        samples_with_quality_rejected=sum(1 for x in summaries if x.get('quality_rejected_frames')),
        samples_with_translation_rejected=sum(1 for x in summaries if x.get('translation_rejected')),
        samples_with_stride_escalation=sum(1 for x in summaries if (x.get('max_stride') or 0) > 4),
        windows=windows, blank_windows=blank,
        blank_window_ratio=round(blank / windows, 4) if windows else None)


def verdict(summary):
    """Turn the paired delta and link diagnostics into an actionable state."""
    change = summary['metrics']['live_vs_clip']
    link = summary['link']
    edit = change.get('mean_char_edit_similarity')
    identical = change.get('exact_match_count') or 0
    identical_ratio = identical / max(1, summary['n'])
    discontinuity = link['events']['input_discontinuity_resets']
    dropped = link['summary']['total_dropped_input_frames']
    if discontinuity or dropped:
        return dict(state='link_degraded',
                    reason=f'input_discontinuity={discontinuity}, dropped_frames={dropped}',
                    next_step='先修采样/队列稳定性，再评估数据域，否则无法归因')
    if edit is not None and edit >= NEUTRAL_EDIT and identical_ratio >= 0.95:
        return dict(state='link_neutral',
                    reason=f'A/B edit={edit}, identical={identical}/{summary["n"]}, no discontinuity',
                    next_step='链路在同域数据上无损；摄像头差距应转向 C 组与跨签者/构图控制实验')
    if edit is not None and edit < DEGRADED_EDIT:
        return dict(state='link_degraded',
                    reason=f'A/B edit={edit} below {DEGRADED_EDIT} without recorded discontinuity',
                    next_step='补采逐窗日志，确认是采样、分段还是解码参数而非队列')
    return dict(state='inconclusive',
                reason=f'A/B edit={edit}, identical={identical}/{summary["n"]}',
                next_step='扩大样本或固定单一变量后重跑，再下结论')


def _ensure_fresh(output):
    marker = Path(output) / 'manifest.json'
    if marker.exists():
        raise ValueError('Use a fresh output directory')


def _assert_artifact(output):
    if not Path(output).resolve().is_relative_to(ROOT / 'artifacts'):
        raise ValueError('Output must live under artifacts/')


def pair(args):
    _ensure_fresh(args.output)
    _assert_artifact(args.output)
    live_manifest = read(args.live_run / 'manifest.json')
    if sha(args.source_run / 'manifest.json') != live_manifest['source_manifest_sha256']:
        raise ValueError('Live run does not derive from the given source run')
    live_records = read(args.live_run / 'eval/records.json')
    source_ids = {r['sample_id'] for r in read(args.source_run / 'eval/records.json')}
    live_ids = {r['sample_id'] for r in live_records}
    if source_ids != live_ids:
        difference = sorted(source_ids ^ live_ids)[:5]
        raise ValueError(f'sample sets differ, first five: {difference}')

    rows = pair_records(live_records, args.baseline_field)
    from experiments.p1.eval import metrics as m
    summary = dict(
        protocol='abc_offline_vs_live_pairing_v1',
        n=len(rows),
        baseline_field=args.baseline_field,
        metrics=dict(
            baseline_vs_gt=text_metrics([(r['ref_sentence_upstream'], r['baseline_text']) for r in rows]),
            live_vs_gt=text_metrics([(r['ref_sentence_upstream'], r['live_text']) for r in rows]),
            live_vs_clip=text_metrics([(r['baseline_text'], r['live_text']) for r in rows])),
        word=m.corpus_wer([(r['gt_gloss'], ' '.join(r['live_gloss'] or [])) for r in rows]),
        link=dict(summary=_summary_diagnostics(rows),
                  events=_event_diagnostics(args.live_run / 'outputs')),
        data_scope=live_manifest.get('data_scope'),
        camera_and_new_signers='NOT_RUN')
    summary['verdict'] = verdict(summary)

    save(Path(args.output) / 'manifest.json', dict(
        protocol=summary['protocol'], baseline_field=args.baseline_field,
        source_run=str(args.source_run.resolve()), live_run=str(args.live_run.resolve()),
        source_manifest_sha256=sha(args.source_run / 'manifest.json'),
        live_manifest_sha256=sha(args.live_run / 'manifest.json'),
        script_sha256=sha(__file__), n=summary['n'], data_scope=summary['data_scope'],
        camera_and_new_signers='NOT_RUN'))
    save(Path(args.output) / 'eval/records.json', rows, evaluation=True)
    save(Path(args.output) / 'eval/summary.json', summary, evaluation=True)
    print(json.dumps({k: summary[k] for k in ('n', 'verdict', 'link')}, ensure_ascii=False))


def _session_events(path):
    """Read sibling ``*.jsonl`` logs, keeping rows for this session only."""
    folder = Path(path).parent
    session_id = read(path).get('session_id') or folder.name
    reasons = {}
    for log in sorted(folder.glob('*.jsonl')):
        for line in log.read_text(encoding='utf-8', errors='replace').splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get('type') != 'utterance_reset':
                continue
            if event.get('session_id') not in (None, session_id):
                continue
            reasons[event.get('reason')] = reasons.get(event.get('reason'), 0) + 1
    return dict(sorted(reasons.items()))


def _camera_row(path):
    data = read(path)
    outer = data.get('response', data)
    last = (outer.get('performance') or {}).get('last') or {}
    native = last.get('native') or last
    reasons = _session_events(path) or data.get('utterance_reset_reasons') or {}
    return dict(source=str(path), session_id=data.get('session_id') or Path(path).parent.name,
                frames_processed=native.get('frames_processed') or last.get('frames_completed'),
                dropped_input_frames=native.get('dropped_input_frames') or last.get('input_dropped'),
                quality_rejected_frames=native.get('quality_rejected_frames'),
                windows_processed=native.get('windows_processed'),
                window_count=native.get('window_count'),
                blank_windows=native.get('blank_windows'),
                blank_window_ratio=(round(native['blank_windows'] / native['window_count'], 4)
                                    if native.get('window_count') else None),
                current_stride=native.get('current_stride'), max_stride=native.get('max_stride'),
                utterance_reset_reasons=reasons,
                manual_boundary=bool(data.get('manual_boundary') or 'manual_empty' in reasons
                                     or 'manual' in reasons))


def camera(args):
    _ensure_fresh(args.output)
    _assert_artifact(args.output)
    paths = []
    for item in args.camera:
        item = Path(item)
        paths.extend(sorted(item.rglob('*status*.json')) if item.is_dir() else [item])
    if not paths:
        raise ValueError('No camera status snapshots found')
    rows = [_camera_row(path) for path in paths]
    save(Path(args.output) / 'manifest.json',
         dict(protocol='abc_camera_sessions_v1', script_sha256=sha(__file__), n=len(rows)),
         evaluation=False)
    save(Path(args.output) / 'camera/sessions.json', rows, evaluation=False)
    print(json.dumps(rows, ensure_ascii=False))


def template_payload():
    payload = dict(
        schema_version=1,
        purpose='C 组现场记录：必须与同一参考视频的 A/B 配对联合解读',
        camera_session_id=None,
        paired_video=dict(video=None, sha256=None, sample_id=None),
        signer=dict(pseudonym=None, same_as_paired_video=None),
        framing=dict(square_512_cover=None, person_height_ratio=None, letterbox_present=None),
        lighting=dict(front_lit=None, dimmed=None),
        face_visible=None,
        manual_boundary_enabled=None,
        sentences=[dict(gloss=[], text=None, start_s=None, end_s=None)],
        blank_window_ratio=None,
        dropped_input_frames=None,
        utterance_reset_reasons={},
        measured_at=None)
    assert_gt_clean(payload)
    return payload


def template(args):
    _ensure_fresh(args.output)
    _assert_artifact(args.output)
    payload = template_payload()
    (Path(args.output) / 'manifest.json').parent.mkdir(parents=True, exist_ok=True)
    (Path(args.output) / 'manifest.json').write_text(
        json.dumps(dict(protocol='abc_template_v1', script_sha256=sha(__file__)), indent=2), encoding='utf-8')
    save(Path(args.output) / 'camera_record.template.json', payload, evaluation=False)
    print(json.dumps(payload, ensure_ascii=False))


async def _replay(sample, ws_url, epoch, boundaries):
    import cv2
    from websockets.asyncio.client import connect
    from slbridge.slrt.backend import video_packets
    packets = video_packets(sample['video'])
    events = []
    due_boundaries = sorted(float(x) for x in boundaries)
    sent = 0
    try:
        async with connect(ws_url, proxy=None, max_size=262144, max_queue=64) as socket:
            await socket.send(json.dumps(dict(type='start', protocol='csl-realtime-v1',
                                              sign_language='csl', source_epoch=epoch, fps=sample['fps'])))
            ready = json.loads(await asyncio.wait_for(socket.recv(), 20))
            if ready.get('type') != 'ready':
                raise RuntimeError('Live runtime did not become ready')

            async def receive():
                while True:
                    event = json.loads(await socket.recv())
                    events.append(event)
                    if event.get('type') in {'finished', 'stopped', 'error'}:
                        return

            receiver = asyncio.create_task(receive())
            origin = None
            for packet in packets:
                if receiver.done():
                    break
                if origin is None:
                    origin = packet.timestamp
                stamp = packet.timestamp - origin
                ok, encoded = cv2.imencode('.jpg', packet.image, [cv2.IMWRITE_JPEG_QUALITY, 90])
                if not ok:
                    raise ValueError('JPEG encoding failed')
                await socket.send(json.dumps(dict(type='frame', index=packet.frame_index, timestamp=stamp,
                                                  source_epoch=epoch, capture_ms=stamp * 1000,
                                                  jpeg=base64.b64encode(encoded).decode('ascii'))))
                sent += 1
                while due_boundaries and due_boundaries[0] <= stamp:
                    due_boundaries.pop(0)
                    await socket.send(json.dumps(dict(type='boundary')))
                    await asyncio.sleep(0)
            await socket.send(json.dumps(dict(type='finish')))
            await asyncio.wait_for(receiver, 60)
    finally:
        packets.close()
    return dict(sample_id=sample.get('sample_id'), sent_frames=sent, events=events)


def replay(args):
    from urllib.parse import urlsplit
    _ensure_fresh(args.output)
    _assert_artifact(args.output)
    sample = read(args.sample)
    parsed = urlsplit(args.base_url)
    if parsed.scheme not in {'http', 'ws'} or parsed.hostname not in {'127.0.0.1', 'localhost'} or not parsed.port:
        raise ValueError('Use a loopback base URL')
    ws_url = 'ws://' + parsed.netloc + (args.path or '/v3/realtime')
    result = asyncio.run(_replay(sample, ws_url, args.epoch, args.boundary_at or []))
    save(Path(args.output) / 'manifest.json',
         dict(protocol='abc_manual_boundary_replay_v1', script_sha256=sha(__file__),
              sample=str(Path(args.sample).resolve()), boundary_at=args.boundary_at or []), evaluation=False)
    save(Path(args.output) / 'outputs/replay.json', result, evaluation=False)
    print(json.dumps(dict(sent_frames=result['sent_frames'],
                          resets=[e.get('reason') for e in result['events'] if e.get('type') == 'utterance_reset'],
                          sentences=[e.get('text') for e in result['events'] if e.get('type') == 'sentence']),
                     ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('pair'); p.add_argument('--source-run', type=Path, required=True)
    p.add_argument('--live-run', type=Path, required=True); p.add_argument('--output', type=Path, required=True)
    p.add_argument('--baseline-field', choices=('clip', 'raw'), default='clip'); p.set_defaults(func=pair)
    c = sub.add_parser('camera'); c.add_argument('--camera', nargs='+', required=True)
    c.add_argument('--output', type=Path, required=True); c.set_defaults(func=camera)
    t = sub.add_parser('template'); t.add_argument('--output', type=Path, required=True); t.set_defaults(func=template)
    r = sub.add_parser('replay'); r.add_argument('--sample', type=Path, required=True)
    r.add_argument('--output', type=Path, required=True); r.add_argument('--base-url', default='http://127.0.0.1:8765')
    r.add_argument('--path', default='/v3/realtime'); r.add_argument('--epoch', type=int, default=1)
    r.add_argument('--boundary-at', type=float, nargs='*'); r.set_defaults(func=replay)
    a = parser.parse_args()
    if hasattr(a, 'output'):
        a.output = a.output.resolve()
    a.func(a)