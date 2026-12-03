"""Frontend-equivalent paced replay against the product live endpoint.

Records what the browser path cannot be trusted to report on its own: video
timestamps, duplicate frames, inferred missed slots, JPEG encode cost and size,
WebSocket write-buffer backlog, per-frame ack queue/processing, window resets
and stage timings. This is a baseline only; a real browser capture run is still
required to validate the capture path itself.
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
import ssl
import sys
import time
from urllib.parse import urlsplit

ROOT = REPO_ROOT


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


async def one(sample, ws_url, epoch, tail_seconds, ssl_context):
    import cv2
    from websockets.asyncio.client import connect
    from slbridge.slrt.backend import video_packets
    packets = video_packets(sample['video'])
    events = []
    frame_stats = []
    sent = 0
    error = None
    ready_wait = None
    fps = float(sample['fps'])
    seen = set()
    duplicates = 0
    missed = 0
    last_slot = None
    try:
        requested = time.perf_counter()
        async with connect(ws_url, ssl=ssl_context, proxy=None, max_size=262144, max_queue=64) as socket:
            await socket.send(json.dumps(dict(type='start', protocol='csl-realtime-v1',
                                              sign_language='csl', source_epoch=epoch, fps=fps)))
            ready = json.loads(await asyncio.wait_for(socket.recv(), 20))
            if ready.get('type') != 'ready':
                raise RuntimeError('Live runtime did not become ready')
            ready_wait = (time.perf_counter() - requested) * 1000
            started = time.perf_counter()

            async def receive():
                while True:
                    value = json.loads(await socket.recv())
                    value['received_ms'] = (time.perf_counter() - started) * 1000
                    events.append(value)
                    if value['type'] in {'finished', 'stopped', 'error'}:
                        return

            receiver = asyncio.create_task(receive())
            origin = None
            last = None

            async def send(image, index, stamp, video_ts):
                nonlocal sent, last_slot, duplicates, missed
                due = started + stamp
                await asyncio.sleep(max(0, due - time.perf_counter()))
                encode_start = time.perf_counter()
                ok, encoded = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 90])
                if not ok:
                    raise ValueError('JPEG encoding failed')
                jpeg = encoded.tobytes()
                encode_ms = (time.perf_counter() - encode_start) * 1000
                digest = hashlib.sha1(jpeg).hexdigest()
                duplicate = digest in seen
                duplicates += int(duplicate)
                seen.add(digest)
                slot = int(round(stamp * fps))
                if last_slot is not None and slot > last_slot + 1:
                    missed += slot - last_slot - 1
                last_slot = slot
                await socket.send(json.dumps(dict(type='frame', index=index, timestamp=stamp,
                                                  source_epoch=epoch, capture_ms=stamp * 1000,
                                                  jpeg=base64.b64encode(jpeg).decode('ascii'))))
                try:
                    backlog = socket.transport.get_write_buffer_size()
                except Exception:
                    backlog = None
                sent += 1
                frame_stats.append(dict(video_timestamp=round(video_ts, 4), send_timestamp=round(stamp, 4),
                                        frame_index=index, encode_ms=round(encode_ms, 3),
                                        jpeg_bytes=len(jpeg), duplicate=duplicate, missed_slots=missed,
                                        ws_backlog_bytes=backlog))

            for packet in packets:
                if receiver.done():
                    break
                if origin is None:
                    origin = packet.timestamp
                await send(packet.image, packet.frame_index, packet.timestamp - origin, packet.timestamp)
                last = packet
            source_end = sample['frames'] / fps
            if last is not None:
                for offset in range(int(round(tail_seconds * fps))):
                    if receiver.done():
                        break
                    await send(last.image, last.frame_index + 1 + offset,
                               source_end + offset / fps, source_end + offset / fps)
            if not receiver.done():
                await asyncio.sleep(max(0, started + source_end + tail_seconds - time.perf_counter()))
                await socket.send(json.dumps({'type': 'finish'}))
            await asyncio.wait_for(receiver, 30)
            if not events or events[-1]['type'] != 'finished':
                error = 'live_session_not_finished'
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
    finally:
        packets.close()
        if 'receiver' in locals() and not receiver.done():
            receiver.cancel()
            await asyncio.gather(receiver, return_exceptions=True)
    return dict(sample_id=sample['sample_id'], kind=sample.get('kind'), request_status='error' if error else 'ok',
                error=error, fps=fps, sent_frames=sent, ready_wait_ms=ready_wait,
                duplicate_frames=duplicates, missed_slots=missed, frame_stats=frame_stats,
                events=events)


def _percentile(values, q):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    import numpy as np
    return float(np.percentile(values, q))


def summarize(output, source_run):
    outputs = sorted((Path(output) / 'outputs').glob('*.json'))
    rows = [read(path) for path in outputs]
    positives = [row for row in rows if row['kind'] == 'positive']
    controls = [row for row in rows if row['kind'] != 'positive']

    def collect(items):
        enc = [f['encode_ms'] for row in items for f in row['frame_stats']]
        jpg = [f['jpeg_bytes'] for row in items for f in row['frame_stats']]
        backlog = [f['ws_backlog_bytes'] for row in items for f in row['frame_stats']]
        acks = [e for row in items for e in row['events'] if e['type'] == 'ack']
        words = [e for row in items for e in row['events'] if e['type'] == 'word' and 'available_time' in e]
        translations = [e['translation_ms'] for row in items for e in row['events']
                        if e['type'] == 'sentence' and e.get('translation_ms') is not None]
        summaries = [next((e for e in reversed(row['events']) if e['type'] == 'summary'), None) for row in items]
        summaries = [s for s in summaries if s]
        resets = {}
        for row in items:
            for e in row['events']:
                if e['type'] == 'utterance_reset':
                    resets[e.get('reason')] = resets.get(e.get('reason'), 0) + 1
        frames = sum(s.get('frames_processed') or 0 for s in summaries)
        duration = sum((row['sent_frames'] or 0) / row['fps'] for row in items)
        return dict(
            n=len(items), sent_frames=sum(row['sent_frames'] or 0 for row in items),
            measured_fps=round(sum(row['sent_frames'] or 0 for row in items) / duration, 3) if duration else None,
            duplicate_frames=sum(row['duplicate_frames'] for row in items),
            duplicate_ratio=round(sum(row['duplicate_frames'] for row in items)
                                  / max(1, sum(row['sent_frames'] or 0 for row in items)), 4),
            missed_slots=sum(row['missed_slots'] for row in items),
            encode_ms=dict(p50=_percentile(enc, 50), p95=_percentile(enc, 95), max=max(enc) if enc else None),
            jpeg_bytes=dict(p50=_percentile(jpg, 50), p95=_percentile(jpg, 95), max=max(jpg) if jpg else None),
            ws_backlog_bytes=dict(p50=_percentile(backlog, 50), p95=_percentile(backlog, 95),
                                  max=max(backlog) if backlog else None),
            ack_queue_ms=dict(p50=_percentile([a.get('queue_ms') for a in acks], 50),
                              p95=_percentile([a.get('queue_ms') for a in acks], 95)),
            ack_processing_ms=dict(p50=_percentile([a.get('processing_ms') for a in acks], 50),
                                   p95=_percentile([a.get('processing_ms') for a in acks], 95)),
            word_publish_ms=dict(p50=_percentile([(w['server_elapsed_ms'] / 1000 - w['available_time']) * 1000
                                                  for w in words], 50),
                                 p95=_percentile([(w['server_elapsed_ms'] / 1000 - w['available_time']) * 1000
                                                  for w in words], 95)),
            translation_ms=dict(p50=_percentile(translations, 50), p95=_percentile(translations, 95)),
            frames_processed=frames, dropped_input_frames=sum(s.get('dropped_input_frames') or 0 for s in summaries),
            blank_windows=sum(s.get('blank_windows') or 0 for s in summaries),
            window_count=sum(s.get('window_count') or 0 for s in summaries),
            blank_ratio=round(sum(s.get('blank_windows') or 0 for s in summaries)
                              / max(1, sum(s.get('window_count') or 0 for s in summaries)), 4),
            max_stride=sorted({s.get('max_stride') for s in summaries if s.get('max_stride')}),
            utterance_reset_reasons=dict(sorted(resets.items())),
            timings={k: round(sum((s.get('timings') or {}).get(k, {}).get('mean_ms') or 0
                                  for s in summaries) / max(1, len(summaries)), 2)
                     for k in ('pose_ms', 'inference_ms', 'window_total_ms', 'preprocess_ms')})
    summary = dict(protocol='frontend_equivalent_sampling_v1',
                   source_run=str(Path(source_run).resolve()),
                   source_manifest_sha256=sha(Path(source_run) / 'manifest.json'),
                   script_sha256=sha(__file__), positives=collect(positives), controls=collect(controls))
    save(Path(output) / 'eval/summary.json', summary)
    save(Path(output) / 'eval/records.json', rows)
    print(json.dumps(summary['positives'], ensure_ascii=False))
    print(json.dumps(summary['controls'], ensure_ascii=False))


def run(args):
    import httpx
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    source = read(Path(args.source_run) / 'manifest.json')
    samples = [s for s in source['samples'] if s['kind'] == 'positive']
    if args.limit:
        samples = samples[:args.limit]
    samples += [s for s in source['samples'] if s['kind'] != 'positive']
    parsed = urlsplit(args.base_url)
    if parsed.hostname not in {'127.0.0.1', 'localhost'} or not parsed.port:
        raise ValueError('Use a loopback base URL')
    prefix = '/v1/communication/realtime'
    with httpx.Client(verify=not args.insecure, trust_env=False, timeout=10) as client:
        health = client.get(args.base_url + prefix).json()
    assert health['enabled'] and health['ready'] and health['protocol'] == 'csl-realtime-v1'
    ssl_context = None
    if parsed.scheme == 'https':
        ssl_context = ssl.create_default_context()
        if args.insecure:
            ssl_context.check_hostname = False
            ssl_context.verify_mode = ssl.CERT_NONE
    ws_url = ('wss://' if parsed.scheme == 'https' else 'ws://') + parsed.netloc + prefix
    save(output / 'manifest.json', dict(protocol=summary_protocol(), base_url=args.base_url,
                                        source_manifest_sha256=sha(Path(args.source_run) / 'manifest.json'),
                                        script_sha256=sha(__file__), health=health,
                                        samples=samples, tail_seconds=args.tail_seconds,
                                        note='frontend-equivalent baseline; not a browser capture run'))
    for index, sample in enumerate(samples):
        result = asyncio.run(one(sample, ws_url, index + 1, args.tail_seconds, ssl_context))
        save(output / 'outputs' / f"{sample['sample_id']}.json", result)
        print(json.dumps(dict(sample_id=sample['sample_id'], status=result['request_status'],
                              sent=result['sent_frames'], duplicates=result['duplicate_frames'],
                              missed_slots=result['missed_slots']), ensure_ascii=False), flush=True)
    summarize(args.output, args.source_run)


def summary_protocol():
    return 'frontend_equivalent_sampling_v1'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-run', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--base-url', default='https://127.0.0.1:8879')
    parser.add_argument('--insecure', action='store_true')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--tail-seconds', type=float, default=1.2)
    args = parser.parse_args()
    args.output = args.output.resolve()
    run(args)