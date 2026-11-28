"""Training-set recognition accuracy on the current Linux deployment.

Measurement protocol follows ``validate_training_application.py``: author
``[start, end)`` crop, 512 square MP4V at the original FPS, paced realtime replay
with a 1.2 s tail, references kept under ``eval/`` until the evaluate phase.

Differences: the sample is a frozen signer-stratified draw from the full local
CSL-Daily train split (seeded shuffle inside each signer), and the uncropped
source file is also uploaded because that is what ``raw-video/`` holds.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import gzip
import io
import json
import os
from pathlib import Path
import pickle
import pickletools
import random
import re
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_realtime_pipeline import one, read, save, sha
from validate_training_application import live_result, write_clip

ANNOTATIONS = ROOT / 'data/csl-daily/annotations-keypoints'
POSE_ARCHIVE = ROOT / 'data/csl-daily/reference/csl_daily_pose_format.zip'
VIDEOS = ROOT / 'data/csl-daily/raw-video'
PRODUCT = 'http://127.0.0.1:8879'
# Live sessions and the identity checks around them can be pointed at a private instance of
# the same model service. The shared service deadlocks when both status pollers of an open
# product page hit it during a session, so a measurement must not depend on who has a page open.
LIVE_WS = os.environ.get('SLBRIDGE_EVAL_LIVE_WS', 'ws://127.0.0.1:8879/v1/communication/realtime')
LIVE_STATUS = os.environ.get('SLBRIDGE_EVAL_LIVE_STATUS', PRODUCT + '/v1/communication/realtime')
LIVE_MODELS = os.environ.get('SLBRIDGE_EVAL_LIVE_MODELS', 'http://127.0.0.1:8765/v3/models')
UNI_SHA = '73bea87a9603f719b4f4a481a3a1a5ed24e7e5f7b81afd14ef498c40469c1a6c'
SLRT_SHA = 'e9fdd3a66d9667e7685c2b1437c67b8cbc9e45d2562730f04c0226717b7cbd4d'
SEED = 20261123
MIN_SPAN, MAX_SPAN = 4, 200
TAIL_SECONDS = 1.2
LIVE_ATTEMPTS, RETRY_PAUSE = 3, 2.0

# Trailing dict items of the author pose pickle: unicode key, MEMOIZE, int.
_INTERVAL = re.compile(rb"\x8c\x05start\x94([KM])([\s\S]{1,2})\x8c\x03end\x94([KM])([\s\S]{1,2})")


class Skipped:
    """Placeholder for an object that a pickle would build through a global."""

    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return f'<skipped {self.name}>'


def _plain_pickle(raw):
    """Reconstruct plain data only.

    The annotation files are pickles that reach torch globals
    (``torch._utils._rebuild_tensor_v2``), so ``pickle.load`` would import and
    run third-party code on dataset content.  This stack machine understands
    data opcodes only; anything constructed through a global becomes Skipped.
    """
    stack = []; memo = {}; marks = []

    def pop_mark():
        index = marks.pop(); items = stack[index:]; del stack[index:]; return items

    for op, arg, _ in pickletools.genops(io.BytesIO(raw)):
        name = op.name
        if name in ('PROTO', 'FRAME'):
            continue
        if name == 'MARK':
            marks.append(len(stack))
        elif name == 'EMPTY_DICT':
            stack.append({})
        elif name == 'EMPTY_LIST':
            stack.append([])
        elif name == 'EMPTY_TUPLE':
            stack.append(())
        elif name == 'MEMOIZE':
            memo[len(memo)] = stack[-1]
        elif name == 'BINPUT' or name == 'LONG_BINPUT':
            memo[arg] = stack[-1]
        elif name in ('BINGET', 'LONG_BINGET'):
            stack.append(memo[arg])
        elif name in ('SHORT_BINUNICODE', 'BINUNICODE', 'BININT', 'BININT1', 'BININT2', 'BINFLOAT', 'LONG1', 'LONG4',
                      'SHORT_BININT', 'BYTEARRAY8', 'BINBYTES', 'SHORT_BINBYTES'):
            stack.append(arg)
        elif name == 'NEWTRUE':
            stack.append(True)
        elif name == 'NEWFALSE':
            stack.append(False)
        elif name == 'NONE':
            stack.append(None)
        elif name == 'TUPLE':
            stack.append(tuple(pop_mark()))
        elif name in ('TUPLE1', 'TUPLE2', 'TUPLE3'):
            count = int(name[-1]); items = stack[-count:]; del stack[-count:]; stack.append(tuple(items))
        elif name == 'DICT':
            items = pop_mark(); stack.append(dict(zip(items[0::2], items[1::2])))
        elif name == 'SETITEM':
            value = stack.pop(); key = stack.pop()
            if isinstance(stack[-1], dict):
                stack[-1][key] = value
        elif name == 'SETITEMS':
            items = pop_mark()
            if isinstance(stack[-1], dict):
                stack[-1].update(zip(items[0::2], items[1::2]))
        elif name == 'APPEND':
            value = stack.pop()
            if isinstance(stack[-1], list):
                stack[-1].append(value)
        elif name == 'APPENDS':
            items = pop_mark()
            if isinstance(stack[-1], list):
                stack[-1].extend(items)
        elif name == 'STACK_GLOBAL':
            attribute = stack.pop(); module = stack.pop(); stack.append(Skipped(f'{module}.{attribute}'))
        elif name in ('GLOBAL', 'INST'):
            stack.append(Skipped(str(arg)))
        elif name in ('REDUCE', 'NEWOBJ', 'NEWOBJ_EX'):
            count = 3 if name == 'NEWOBJ_EX' else 2
            parts = stack[-count:]; del stack[-count:]
            stack.append(Skipped(getattr(parts[0], 'name', type(parts[0]).__name__)))
        elif name == 'BUILD':
            state = stack.pop()
            if isinstance(stack[-1], dict) and isinstance(state, dict):
                stack[-1].update(state)
        elif name == 'POP':
            stack.pop()
        elif name == 'POP_MARK':
            pop_mark()
        elif name == 'DUP':
            stack.append(stack[-1])
        elif name == 'STOP':
            return stack.pop()
        else:
            raise pickle.UnpicklingError(f'unsupported opcode {name} at {op.pos}')
    raise pickle.UnpicklingError('pickle ended without STOP')


def load_annotations(split):
    with gzip.open(ANNOTATIONS / f'csl-daily.{split}', 'rb') as stream:
        rows = _plain_pickle(stream.read())
    return {row['name']: row for row in rows}


def _int(kind, data):
    return data[0] if kind == b'K' else int.from_bytes(data, 'little')


def crop_interval(raw):
    """Read start/end without deserializing the numpy arrays."""
    match = _INTERVAL.search(raw[-512:])
    if not match:
        raise ValueError('start/end not found at the end of the pose pickle')
    start, end = _int(match[1], match[2]), _int(match[3], match[4])
    if end <= start:
        raise ValueError(f'invalid crop interval {start}..{end}')
    return start, end


def pose_static(raw):
    """Independent full-disassembly check of start, end and stored frame count."""
    start = end = arrays = 0
    pending = None
    for op, arg, _ in pickletools.genops(io.BytesIO(raw)):
        if op.name in ('MEMOIZE', 'BINPUT', 'LONG_BINPUT'):
            continue
        if op.name in ('SHORT_BINUNICODE', 'BINUNICODE') and arg in ('start', 'end'):
            pending = arg
        elif pending is not None:
            if op.name in ('BININT', 'BININT1', 'BININT2'):
                if pending == 'start':
                    start = arg
                else:
                    end = arg
            pending = None
        elif op.name == 'REDUCE':
            arrays += 1
    # One REDUCE builds the memoized dtype; every stored frame costs two more.
    return dict(start=start, end=end, pose_frames=(arrays - 1) // 2)


def _pose_members(archive):
    return {name.rsplit('/', 1)[-1]: name for name in archive.namelist() if name.endswith('.pkl')}


def inventory(output):
    if (output / 'inventory.json').exists():
        raise ValueError('Use a new output directory')
    train, dev, test = load_annotations('train'), load_annotations('dev'), load_annotations('test')
    assert not set(train) & set(dev) and not set(train) & set(test)
    rows = []
    missing_video = missing_pose = bad_interval = 0
    with zipfile.ZipFile(POSE_ARCHIVE) as archive:
        members = _pose_members(archive)
        for name, record in sorted(train.items()):
            if not (VIDEOS / f'{name}.mp4').is_file():
                missing_video += 1
                continue
            member = members.get(name + '.pkl')
            if member is None:
                missing_pose += 1
                continue
            try:
                start, end = crop_interval(archive.read(member))
            except ValueError:
                bad_interval += 1
                continue
            rows.append(dict(sample_id=name, signer=str(record.get('signer')), start=start, end=end, span=end - start))
    save(output / 'inventory.json', dict(
        protocol='train_inventory_v1', created_at=datetime.now(timezone.utc).isoformat(),
        train_annotations=len(train), rows=rows, missing_video=missing_video, missing_pose=missing_pose,
        bad_interval=bad_interval,
        annotation_sha256={s: sha(ANNOTATIONS / f'csl-daily.{s}') for s in ('train', 'dev', 'test')},
        pose_archive=str(POSE_ARCHIVE), pose_archive_member_count=len(members), script_sha256=sha(__file__)))
    signers = sorted({r['signer'] for r in rows})
    print(json.dumps(dict(
        rows=len(rows), signers=len(signers), missing_video=missing_video, missing_pose=missing_pose,
        bad_interval=bad_interval, eligible=sum(MIN_SPAN <= r['span'] <= MAX_SPAN for r in rows),
        eligible_by_signer={s: sum(MIN_SPAN <= r['span'] <= MAX_SPAN for r in rows if r['signer'] == s) for s in signers},
        span_over_256=sum(r['span'] > 256 for r in rows)), ensure_ascii=False), flush=True)


async def _probe(output, count):
    """Check the quick crop reader and frame count against real videos before selecting."""
    import cv2
    rows = sorted(read(output / 'inventory.json')['rows'], key=lambda r: r['sample_id'])
    report = []
    with zipfile.ZipFile(POSE_ARCHIVE) as archive:
        members = _pose_members(archive)
        for row in rows[::max(1, len(rows) // count)][:count]:
            name = row['sample_id']
            full = pose_static(archive.read(members[name + '.pkl']))
            cap = cv2.VideoCapture(str(VIDEOS / f'{name}.mp4'))
            frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); fps = float(cap.get(cv2.CAP_PROP_FPS))
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            cap.release()
            report.append(dict(
                sample_id=name, quick=[row['start'], row['end']], full=full, video_frames=frames, fps=round(fps, 3),
                size=[width, height], interval_agrees=(full['start'], full['end']) == (row['start'], row['end']),
                frames_agree=full['pose_frames'] == frames))
    agreed = all(r['interval_agrees'] and r['frames_agree'] for r in report)
    save(output / 'inventory-check.json', dict(checked=report, all_agree=agreed))
    print(json.dumps(dict(
        checked=len(report), all_agree=agreed,
        mismatches=[r for r in report if not (r['interval_agrees'] and r['frames_agree'])][:5],
        sizes=dict(Counter(f"{r['size'][0]}x{r['size'][1]}" for r in report)),
        fps=dict(Counter(r['fps'] for r in report))), ensure_ascii=False), flush=True)


def _source_usable(row):
    import cv2
    cap = cv2.VideoCapture(str(VIDEOS / f"{row['sample_id']}.mp4"))
    fps = float(cap.get(cv2.CAP_PROP_FPS)); total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    return 10 <= fps <= 30 and width == height and 0 <= row['start'] < row['end'] <= total


def prepare(output, per_signer):
    import cv2
    import numpy as np
    if (output / 'manifest.json').exists():
        raise ValueError('Use a new output directory')
    assert read(output / 'inventory-check.json')['all_agree'], 'Crop reader disagrees with full disassembly'
    rows = read(output / 'inventory.json')['rows']
    buckets = defaultdict(list)
    for row in rows:
        if MIN_SPAN <= row['span'] <= MAX_SPAN:
            buckets[row['signer']].append(row)
    rng = random.Random(SEED); pools = {}
    for signer in sorted(buckets):
        pools[signer] = sorted(buckets[signer], key=lambda r: r['sample_id']); rng.shuffle(pools[signer])
    cursor = {signer: 0 for signer in pools}; selected = []; replaced = []
    # An unusable source is replaced by the next seeded candidate of the same signer.
    while any(cursor[s] < len(pools[s]) for s in pools) and len(selected) < per_signer * len(pools):
        for signer in sorted(pools):
            if sum(r['signer'] == signer for r in selected) >= per_signer:
                continue
            while cursor[signer] < len(pools[signer]):
                row = pools[signer][cursor[signer]]; cursor[signer] += 1
                if not _source_usable(row):
                    replaced.append(dict(sample_id=row['sample_id'], reason='source_shape_fps_or_range')); continue
                selected.append(row); break
    selected.sort(key=lambda r: r['sample_id'])
    save(output / 'selection.json', dict(
        rule=f'seeded_shuffle_within_signer_{per_signer}_each_span_{MIN_SPAN}_to_{MAX_SPAN}_no_word_or_prediction_filter',
        seed=SEED, per_signer=per_signer, samples=selected, replaced=replaced,
        eligible={s: len(v) for s, v in buckets.items()}))
    train, dev, test = load_annotations('train'), load_annotations('dev'), load_annotations('test')
    ids = {r['sample_id'] for r in selected}
    assert ids <= set(train) and not ids & set(dev) and not ids & set(test)
    samples = []; references = []; first_frame = None
    with zipfile.ZipFile(POSE_ARCHIVE) as archive:
        members = _pose_members(archive)
        for row in selected:
            name = row['sample_id']; source = VIDEOS / f'{name}.mp4'; video = output / 'inputs' / f'{name}.mp4'
            info, first = write_clip(source, video, row['start'], row['end'])
            full = pose_static(archive.read(members[name + '.pkl']))
            if full['pose_frames'] != info['raw_frames'] or (full['start'], full['end']) != (row['start'], row['end']):
                raise ValueError(f'{name}: pose archive and source video disagree')
            samples.append(dict(
                sample_id=name, case_id=name, kind='positive', source_split='train', signer_id=row['signer'],
                video=str(video), video_sha256=sha(video), source_video=str(source),
                source_video_sha256=sha(source), crop_start=row['start'], crop_end_exclusive=row['end'], **info))
            ref = train[name]
            references.append(dict(sample_id=name, signer=str(ref.get('signer')), gt_gloss=ref['gloss'],
                                   ref_sentence_upstream=ref['text']))
            if first_frame is None:
                first_frame = first
            print(json.dumps(dict(prepared=name, frames=info['frames'], raw_frames=info['raw_frames'])), flush=True)
    for name, image in [('black', np.zeros_like(first_frame)), ('static_signer', first_frame)]:
        video = output / 'inputs' / f'{name}.mp4'
        writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*'mp4v'), 30, (512, 512))
        assert writer.isOpened()
        for _ in range(90):
            writer.write(image)
        writer.release()
        samples.append(dict(sample_id=name, case_id=name, kind='control', video=str(video),
                            video_sha256=sha(video), fps=30, frames=90))
    save(output / 'eval/references.json', references, evaluation=True)
    save(output / 'manifest.json', dict(
        protocol='train_accuracy_linux_v1', created_at=datetime.now(timezone.utc).isoformat(),
        data_scope='seen_train_split_short_sentences_not_generalization_or_camera',
        selection_sha256=sha(output / 'selection.json'), samples=samples, llm_assistance=False,
        image_protocol='author_pose_start_end_exclusive_512_square_MP4V_original_fps', realtime_tail_seconds=TAIL_SECONDS,
        conditions=dict(clip='cropped single sentence, upload', raw='uncropped source file, upload',
                        realtime='cropped single sentence, paced WebSocket replay'),
        annotation_sha256={s: sha(ANNOTATIONS / f'csl-daily.{s}') for s in ('train', 'dev', 'test')},
        script_sha256=sha(__file__), camera_and_new_signers='NOT_RUN'))


async def _runtime(output, name='runtime.json'):
    import httpx
    async with httpx.AsyncClient(trust_env=False, timeout=60) as client:
        status = (await client.get(LIVE_STATUS)).json()
        models = (await client.get(LIVE_MODELS)).json()
    assert status['ready'] and not status['busy'], status
    assert status['pipeline']['translation_model_id'] == 'uni-sign-csl-daily-pose-only-182913ca'
    assert status['pipeline']['slrt_checkpoint_sha256'] == SLRT_SHA
    assert models['capabilities']['csl']['model_version'] == UNI_SHA
    save(output / name, dict(
        live_ws=LIVE_WS, live_status_url=LIVE_STATUS, live_models_url=LIVE_MODELS,
        live=status, uni_checkpoint_sha256=UNI_SHA, slrt_checkpoint_sha256=SLRT_SHA,
        unisign_runtime=models['status']['csl']['active']['runtime'], script_sha256=sha(__file__)))


async def _upload(client, video, request_id):
    started = time.perf_counter()
    try:
        response = await client.post(
            PRODUCT + '/v1/communication/recognitions',
            params=dict(sign_language='csl', request_id=request_id, filename=video.name),
            content=video.read_bytes(), headers={'Content-Type': 'video/mp4'})
        response.raise_for_status(); data = response.json()
        return dict(request_status='ok', text=data['text'], recognized=data.get('recognized'),
                    http_ms=round((time.perf_counter() - started) * 1000, 1))
    except Exception as error:
        return dict(request_status='error', error=type(error).__name__, text='')


async def run_upload(output):
    import httpx
    manifest = read(output / 'manifest.json'); assert manifest['script_sha256'] == sha(__file__)
    await _runtime(output)
    async with httpx.AsyncClient(trust_env=False, timeout=180) as client:
        for sample in manifest['samples']:
            path = output / 'outputs-upload' / f"{sample['case_id']}.json"
            if path.exists():
                raise ValueError('Refusing to overwrite a sample result')
            video = Path(sample['video']); assert sha(video) == sample['video_sha256']
            record = dict(sample_id=sample['sample_id'], case_id=sample['case_id'], kind=sample['kind'],
                          clip=await _upload(client, video, 'train-acc-clip-' + sample['case_id']))
            if sample['kind'] == 'positive':
                source = Path(sample['source_video']); assert sha(source) == sample['source_video_sha256']
                record['raw'] = await _upload(client, source, 'train-acc-raw-' + sample['case_id'])
            save(path, record)
            print(json.dumps(dict(
                case_id=sample['case_id'], clip=record['clip']['text'], clip_ms=record['clip']['http_ms'],
                raw=record.get('raw', {}).get('text'), raw_ms=record.get('raw', {}).get('http_ms')),
                ensure_ascii=False), flush=True)


def _live_ok(output, sample):
    path = output / 'outputs-live' / f"{sample['case_id']}.json"
    return path.exists() and read(path)['request_status'] == 'ok'


async def run_realtime(output, gap=0.0):
    manifest = read(output / 'manifest.json')
    # The runner gained resume/gap handling after the first pass hit a service deadlock;
    # sample preparation is unchanged, so record both script digests instead of asserting one.
    save(output / 'realtime-pass.json', dict(
        manifest_script_sha256=manifest['script_sha256'], runner_script_sha256=sha(__file__), gap_seconds=gap,
        live_ws=LIVE_WS, live_status_url=LIVE_STATUS,
        kept_successful=sum(_live_ok(output, s) for s in manifest['samples']),
        redone=[s['sample_id'] for s in manifest['samples'] if not _live_ok(output, s)]))
    await _runtime(output, 'runtime-realtime.json')
    attempts_log = output / 'realtime-retries.json'
    retries = read(attempts_log) if attempts_log.exists() else []
    for index, sample in enumerate(manifest['samples']):
        if _live_ok(output, sample):
            continue  # a resumed pass keeps earlier successful results untouched
        path = output / 'outputs-live' / f"{sample['case_id']}.json"
        if path.exists():
            # Keep the failed record beside the results instead of deleting it.
            failed = output / 'outputs-live-failed' / path.name
            serial = 1
            while failed.exists():
                serial += 1
                failed = failed.with_name(f'{path.stem}.{serial}{path.suffix}')
            failed.parent.mkdir(exist_ok=True)
            path.replace(failed)
        await asyncio.sleep(gap)
        video = Path(sample['video']); assert sha(video) == sample['video_sha256']
        live = None
        # A session that fails (e.g. cold-start overload right after a service restart) is
        # retried a bounded number of times and every failed attempt is logged.
        for attempt in range(1, LIVE_ATTEMPTS + 1):
            if attempt > 1:
                await asyncio.sleep(RETRY_PAUSE)
            live = await one(sample, LIVE_WS, index + 1, TAIL_SECONDS)
            if live['request_status'] == 'ok':
                break
            retries.append(dict(sample_id=sample['sample_id'], attempt=attempt, error=live.get('error'),
                                sent_frames=live['sent_frames']))
            save(attempts_log, retries)
        save(path, live)
        result = live_result(live)
        print(json.dumps(dict(
            case_id=sample['case_id'], status=live['request_status'], error=live.get('error'),
            attempts=attempt, sent=live['sent_frames'], frames=sample['frames'], text=result['text'],
            words=result['predicted_gloss'], first_word_ms=result['first_word_ms']), ensure_ascii=False), flush=True)
        if live['request_status'] != 'ok':
            raise SystemExit('A live session kept failing; stopping instead of sending more sessions to the service.')


def _p(values, q):
    import numpy as np
    return round(float(np.percentile(values, q)), 1) if values else None


def _rates(rows):
    return dict(
        n=len(rows), clip_exact=sum(r['clip_exact'] for r in rows), raw_exact=sum(r['raw_exact'] for r in rows),
        realtime_exact=sum(r['realtime_exact'] for r in rows),
        realtime_nonempty=sum(bool(r['live']['text']) for r in rows),
        realtime_request_ok=sum(r['live']['request_status'] == 'ok' for r in rows),
        word_sequence_exact=sum(r['words_exact'] for r in rows))


def _text_metrics(rows, name):
    """Exact match and character metrics always; BLEU/chrF only where sacrebleu exists."""
    import statistics
    from experiments.p1.eval import metrics
    key = 'live' if name == 'realtime' else name  # rows keep the live result under `live`
    pairs = [(r['ref_sentence_upstream'], r[key]['text']) for r in rows]
    normalized = [(metrics.normalize_text(a), metrics.normalize_text(b)) for a, b in pairs]
    out = dict(
        n=len(pairs), request_ok=sum(r[key]['request_status'] == 'ok' for r in rows),
        nonempty=sum(bool(b) for _, b in pairs),
        exact_match_count=sum(a == b for a, b in normalized),
        mean_char_edit_similarity=round(statistics.fmean(metrics.edit_similarity(a, b) for a, b in normalized), 4),
        char_rouge_l_f1=round(statistics.fmean(metrics.rouge_l_f1_char(a, b) for a, b in normalized), 4))
    try:
        import sacrebleu  # noqa: F401
    except ImportError:
        out.update(bleu4_13a=None, chrf=None,
                   bleu_note='sacrebleu is not installed on this machine and it has no package-index access')
        return out
    canonical = metrics.corpus_metrics_cslt(pairs)
    out.update({k: v for k, v in canonical.items() if k.startswith('bleu') or k == 'chrf'})
    return out


def evaluate(output):
    from experiments.p1.eval import metrics as metrics
    manifest = read(output / 'manifest.json')
    refs = {r['sample_id']: r for r in read(output / 'eval/references.json')}
    rows = []; controls = []; summaries = []
    for sample in manifest['samples']:
        upload = read(output / 'outputs-upload' / f"{sample['case_id']}.json")
        data = read(output / 'outputs-live' / f"{sample['case_id']}.json")
        live = live_result(data)
        committed = [e for e in data['events'] if e['type'] == 'sentence' and e.get('status') == 'committed']
        summary = next((e for e in reversed(data['events']) if e['type'] == 'summary'), None)
        if sample['kind'] == 'control':
            controls.append(dict(case_id=sample['case_id'], clip=upload['clip'], live=live,
                                 committed_sentences=len(committed), request_status=data['request_status'],
                                 error=data.get('error')))
            continue
        if summary:
            summaries.append(summary)
        ref = dict(refs[sample['sample_id']]); ref.pop('sample_id'); target = metrics.normalize_text(ref['ref_sentence_upstream'])
        row = dict(
            sample_id=sample['sample_id'], signer_id=sample['signer_id'], frames=sample['frames'], fps=sample['fps'],
            duration_s=round(sample['frames'] / sample['fps'], 2), **ref, clip=upload['clip'], raw=upload['raw'],
            live=live, committed_sentences=[e['text'] for e in committed], ready_wait_ms=data.get('ready_wait_ms'),
            producer_max_lateness_ms=data.get('producer_max_lateness_ms'), sent_frames=data['sent_frames'],
            error=data.get('error'))
        for name, pred in [('clip', upload['clip']['text']), ('raw', upload['raw']['text']), ('realtime', live['text'])]:
            row[name + '_exact'] = metrics.normalize_text(pred) == target
        row['words_exact'] = metrics.gloss_tokens(ref['gt_gloss']) == metrics.gloss_tokens(' '.join(live['predicted_gloss']))
        rows.append(row)
    live_ok = all(r['live']['request_status'] == 'ok' for r in rows)

    def pct(values):
        return {f'p{q}': _p([v for v in values if v is not None], q) for q in (50, 95)}

    def timing(key):
        return [s['timings'][key]['mean_ms'] for s in summaries if s['timings'].get(key, {}).get('mean_ms') is not None]

    buckets = ('≤2 s', '2–4 s', '4–6.7 s')

    def bucket(frames):
        return buckets[0] if frames <= 60 else buckets[1] if frames <= 120 else buckets[2]

    summary = dict(
        n=len(rows), split='train', signers=len({r['signer_id'] for r in rows}), data_scope=manifest['data_scope'],
        llm_assistance=False,
        clip=_text_metrics(rows, 'clip'), raw=_text_metrics(rows, 'raw'), realtime=_text_metrics(rows, 'realtime'),
        realtime_words=metrics.corpus_wer([(r['gt_gloss'], ' '.join(r['live']['predicted_gloss'])) for r in rows])
        if live_ok else None,
        realtime_word_sequence_exact=sum(r['words_exact'] for r in rows),
        realtime_frames_sent=sum(r['sent_frames'] for r in rows),
        realtime_frames_expected=sum(r['frames'] + round(TAIL_SECONDS * r['fps']) for r in rows),
        realtime_dropped_input_frames=sum(s['dropped_input_frames'] for s in summaries),
        realtime_translation_rejected=sum(s['translation_rejected'] for s in summaries),
        samples_with_not_exactly_one_committed_sentence=sum(len(r['committed_sentences']) != 1 for r in rows),
        latency_ms=dict(
            clip_http=pct([r['clip']['http_ms'] for r in rows if r['clip']['request_status'] == 'ok']),
            raw_http=pct([r['raw']['http_ms'] for r in rows if r['raw']['request_status'] == 'ok']),
            realtime_ready_wait=pct([r['ready_wait_ms'] for r in rows]),
            realtime_first_word=pct([r['live']['first_word_ms'] for r in rows]),
            realtime_first_word_including_ready=pct([
                r['live']['first_word_ms'] + r['ready_wait_ms'] for r in rows
                if r['live']['first_word_ms'] is not None and r['ready_wait_ms'] is not None]),
            realtime_last_sentence_extra_after_source_end=pct([r['live']['extra_after_source_end_ms'] for r in rows]),
            realtime_producer_max_lateness=pct([r['producer_max_lateness_ms'] for r in rows]),
            realtime_pose_per_frame=pct(timing('pose_ms')), realtime_window=pct(timing('window_total_ms'))),
        by_signer={s: _rates([r for r in rows if r['signer_id'] == s]) for s in sorted({r['signer_id'] for r in rows})},
        by_clip_length={b: _rates([r for r in rows if bucket(r['frames']) == b]) for b in buckets},
        failed_live_attempts=read(output / 'realtime-retries.json') if (output / 'realtime-retries.json').exists() else [],
        controls=controls, camera_and_new_signers='NOT_RUN')
    save(output / 'eval/records.json', rows, evaluation=True)
    save(output / 'eval/summary.json', summary, evaluation=True)
    with (output / 'eval/comparison.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['sample_id', 'signer', 'frames', 'expected', 'clip', 'raw', 'realtime', 'slrt_words',
                         'clip_exact', 'raw_exact', 'realtime_exact', 'clip_ms', 'raw_ms', 'first_word_ms'])
        for r in rows:
            writer.writerow([
                r['sample_id'], r['signer_id'], r['frames'], r['ref_sentence_upstream'], r['clip']['text'],
                r['raw']['text'], r['live']['text'], ' '.join(r['live']['predicted_gloss']), r['clip_exact'],
                r['raw_exact'], r['realtime_exact'], r['clip']['http_ms'], r['raw']['http_ms'],
                r['live']['first_word_ms']])
    print(json.dumps({k: v for k, v in summary.items()
                      if k not in ('controls', 'by_signer', 'by_clip_length', 'failed_live_attempts')},
                     ensure_ascii=False), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('phase', choices=['inventory', 'probe', 'prepare', 'run-upload', 'run-realtime', 'evaluate'])
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/train-accuracy-linux-20261123')
    parser.add_argument('--per-signer', type=int, default=20)
    parser.add_argument('--probe-count', type=int, default=24)
    parser.add_argument('--gap', type=float, default=0.0,
                        help='seconds to wait before each live session of run-realtime')
    args = parser.parse_args(); output = args.output.resolve()
    if not output.is_relative_to(ROOT / 'artifacts'):
        parser.error('Use an artifact directory')
    if args.phase == 'inventory':
        inventory(output)
    elif args.phase == 'probe':
        asyncio.run(_probe(output, args.probe_count))
    elif args.phase == 'prepare':
        prepare(output, args.per_signer)
    elif args.phase == 'run-upload':
        asyncio.run(run_upload(output))
    elif args.phase == 'run-realtime':
        if not 0 <= args.gap <= 10:
            parser.error('Invalid gap')
        asyncio.run(run_realtime(output, args.gap))
    else:
        evaluate(output)
