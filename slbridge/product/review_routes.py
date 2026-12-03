"""Read-only human review pages over frozen local evaluation artifacts.

Mounts four datasets (training-set recognition checks and avatar motion review)
plus a small human-mark store. No model imports; artifacts are never written
except the explicit marks file.
"""
from __future__ import annotations

import csv
import datetime
import hashlib
import io
import json
import os
import re
import subprocess
import threading
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, Response

_MAX_VIDEO = 32 * 1024 * 1024
_VIDEO_NAME = re.compile(r'[A-Za-z0-9_-]{1,80}\.mp4')
_ITEM_ID = re.compile(r'[A-Za-z0-9_.:-]{1,100}')
_MARK_STATUS = {'pass', 'issue', 'clear'}
_REVIEWER = re.compile(r'^[^\r\n]{0,80}$')
_NOTE = re.compile(r'^[^\r\n]{0,500}$')
# Field name itself carries the caveat (see R38): the beam score is not a
# correctness probability, the UI must keep labelling it as a raw score.
_SCORE_KIND_LABEL = 'length_penalized_beam_log_score_not_correctness_probability'

# Fixed frozen artifact directories (2026-11 Linux evaluation runs).
_DATASETS = {
    'candidates': {'dir': 'demo-candidates-20261126', 'media': {'-': 'inputs'}},
    'train': {'dir': 'train-accuracy-linux-20261123', 'media': {'-': 'inputs'}},
    'avatar100': {'dir': 'avatar-accuracy-linux-20261123', 'media': {'-': 'clips'}},
    'compare30': {'dir': 'avatar-human-compare-20261124',
                  'media': {'human': 'human-clips', 'avatar': 'avatar-clips'}},
}


def _load_json(path):
    with path.open('rb') as stream:
        return json.loads(stream.read(_MAX_VIDEO * 8 + 1).decode('utf-8'))


def _sha256_file(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(256 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _dataset_dir(root, key):
    return root / _DATASETS[key]['dir']


def _require(cond, message):
    if not cond:
        raise HTTPException(404, message)


def _join_scores(artifacts_root):
    """Beam scores from the rejection-signal probe, joined by sample_id."""
    path = artifacts_root / 'rejection-signal-linux-20261124' / 'outputs.jsonl'
    if not path.is_file():
        return {}
    scores = {}
    with path.open('r', encoding='utf-8') as stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get('score_kind') != _SCORE_KIND_LABEL:
                continue
            beam = row.get('beam_score')
            if isinstance(beam, (int, float)):
                scores[row.get('sample_id')] = beam
    return scores


def _channel(key, text, exact, gloss=None, **extra):
    entry = {'key': key, 'text': text, 'exact': exact, 'gloss': gloss}
    if extra:
        entry['extra'] = extra
    return entry


_QUALITY_ORDER = {'good': 0, 'fair': 1, 'poor': 2}


def _corpus_entry(corpus, sample_id):
    if corpus is None or not isinstance(sample_id, str):
        return None, None
    try:
        asset = corpus.detail(sample_id)
    except (KeyError, ValueError, OSError):
        return None, None
    if not asset.get('playable'):
        return None, None
    metrics = asset.get('metrics') or {}
    hand = metrics.get('hand_max_step_degrees')
    events = metrics.get('mapped_step_events_over60')
    quality = None
    if isinstance(hand, (int, float)):
        events = events if isinstance(events, int) else 0
        grade = ('good' if hand <= 60 and events <= 3
                 else 'fair' if hand <= 100 and events <= 15 else 'poor')
        quality = {'grade': grade, 'hand_max_step_degrees': round(float(hand), 1),
                   'events_over60': events,
                   'events_over30': metrics.get('mapped_step_events_over30')}
    return f'/v1/review/motions/corpus/{sample_id}', quality


def _best_quality(items):
    qualities = [item.get('motion_quality') for item in items if item.get('motion_quality')]
    if not qualities:
        return None
    return min(qualities, key=lambda quality: _QUALITY_ORDER.get(quality['grade'], 3))


def _items_candidates(root, corpus=None):
    data = _load_json(root / 'eval' / 'results.json')
    manifest = _load_json(root / 'manifest.json')
    versions = {}
    for sample in manifest.get('samples', []):
        for version in sample.get('versions', []):
            versions[version['sample_id']] = version
    groups = []
    for sentence in data.get('sentences', []):
        items = []
        for row in sentence.get('rows', []):
            sample_id = row.get('sample_id')
            version = versions.get(sample_id, {})
            motion_url, motion_quality = _corpus_entry(corpus, sample_id)
            items.append({
                'id': sample_id,
                'reference': sentence.get('reference', ''),
                'videos': [{'role': 'human', 'url': f'/v1/review/media/candidates/-/{sample_id}.mp4'}],
                'channels': [_channel('upload', row.get('text', ''), row.get('exact'),
                                      extra={'status': row.get('status'), 'relaxed': row.get('relaxed')})],
                'gloss_gt': None,
                'score': None,
                'motion_url': motion_url,
                'motion_quality': motion_quality,
                'meta': {'signer': row.get('signer'), 'frames': version.get('frames'),
                         'fps': version.get('fps'), 'span': row.get('span')},
            })
        groups.append({'id': sentence.get('sentence_id'), 'title': sentence.get('reference', ''),
                       'all_exact': sentence.get('all_exact'), 'items': items,
                       'motion_quality': _best_quality(items)})
    return groups


def _items_train(root, scores, corpus=None):
    records = _load_json(root / 'eval' / 'records.json')
    groups = []
    for record in records:
        sample_id = record['sample_id']
        motion_url, motion_quality = _corpus_entry(corpus, sample_id)
        clip = record.get('clip') or {}
        raw = record.get('raw') or {}
        live = record.get('live') or {}
        channels = [
            _channel('clip', clip.get('text', ''), record.get('clip_exact'),
                     extra={'http_ms': clip.get('http_ms'), 'status': clip.get('request_status')}),
            _channel('raw', raw.get('text', ''), record.get('raw_exact'),
                     extra={'http_ms': raw.get('http_ms'), 'status': raw.get('request_status')}),
            _channel('live', live.get('text', ''), record.get('realtime_exact'),
                     gloss=live.get('predicted_gloss'),
                     extra={'first_word_ms': live.get('first_word_ms'), 'status': live.get('request_status')}),
        ]
        beam = scores.get(sample_id)
        score = {'beam': beam, 'kind': _SCORE_KIND_LABEL} if beam is not None else None
        groups.append({
            'id': sample_id,
            'title': record.get('ref_sentence_upstream', ''),
            'motion_quality': motion_quality,
            'items': [{
                'id': sample_id,
                'reference': record.get('ref_sentence_upstream', ''),
                'videos': [{'role': 'human', 'url': f'/v1/review/media/train/-/{sample_id}.mp4'}],
                'channels': channels,
                'gloss_gt': record.get('gt_gloss'),
                'words_exact': record.get('words_exact'),
                'score': score,
                'motion_url': motion_url,
                'motion_quality': motion_quality,
                'meta': {'signer': record.get('signer_id'), 'frames': record.get('frames'),
                         'duration_s': record.get('duration_s'), 'error': record.get('error')},
            }],
        })
    return groups


def _items_avatar(root):
    references = {row['sample_id']: row for row in _load_json(root / 'eval' / 'references.json')}
    records = _load_json(root / 'eval' / 'records.json')
    groups = []
    for record in records:
        sample_id = record['sample_id']
        reference = references.get(sample_id, {})
        upload = record.get('upload') or {}
        live = record.get('live') or {}
        groups.append({
            'id': sample_id,
            'title': reference.get('ref_sentence_upstream', record.get('ref_sentence_upstream', '')),
            'items': [{
                'id': sample_id,
                'reference': reference.get('ref_sentence_upstream', ''),
                'videos': [{'role': 'avatar', 'url': f'/v1/review/media/avatar100/-/{sample_id}.mp4'}],
                'channels': [
                    _channel('upload', upload.get('text', ''), record.get('intended_sentence_exact_upload'),
                             extra={'http_ms': upload.get('http_ms'), 'status': upload.get('request_status')}),
                    _channel('live', live.get('text', ''), record.get('intended_sentence_exact_realtime'),
                             gloss=live.get('predicted_gloss'),
                             extra={'first_word_ms': live.get('first_word_ms'), 'status': live.get('request_status')}),
                ],
                'gloss_gt': None,
                'score': None,
                'motion_url': f'/v1/animation/motions/{sample_id}',
                'meta': {'frames': record.get('frames'), 'duration_s': record.get('duration_s'),
                         'motion_review': reference.get('motion_review'),
                         'language_review': reference.get('language_review'),
                         'quality_warning': reference.get('quality_warning'),
                         'intended_sentence_source': reference.get('intended_sentence_source'),
                         'render_ms_per_frame': record.get('render_ms_per_frame')},
            }],
        })
    return groups


def _items_compare(root):
    manifest = _load_json(root / 'manifest.json')
    samples = manifest.get('samples', [])
    records = _load_json(root / 'eval' / 'recognition-records.json')
    by_index = {}
    for row in records:
        by_index.setdefault(row.get('index'), {})[row.get('kind')] = row
    groups = []
    for entry in samples:
        index = entry.get('index')
        pair = by_index.get(index, {})
        reference = (pair.get('human') or pair.get('avatar') or {}).get('ref_sentence_upstream', '')
        items = []
        for kind, role in (('human', 'human'), ('avatar', 'avatar')):
            row = pair.get(kind) or {}
            items.append({
                'id': f"{index}-{kind}",
                'reference': reference,
                'videos': [{'role': role,
                            'url': f'/v1/review/media/compare30/{role}/{index:03d}.mp4'}],
                'channels': [_channel(kind, row.get('sentence', ''), row.get('sentence_exact'),
                                      gloss=row.get('gloss'),
                                      extra={'gloss_exact': row.get('gloss_exact'),
                                             'status': row.get('request_status')})],
                'gloss_gt': row.get('gt_gloss'),
                'score': None,
                'motion_url': f'/v1/review/motions/compare/{index}' if kind == 'avatar' else None,
                'meta': {'kind': kind, 'signer': entry.get('signer_id'),
                         'windows_sentence': row.get('windows_human_sentence' if kind == 'human'
                                                     else 'windows_avatar_sentence'),
                         'windows_sentence_exact': row.get('windows_sentence_exact'),
                         'motion_frames': entry.get('motion_frames')},
            })
        groups.append({'id': str(index), 'title': reference, 'sample_id': entry.get('sample_id'),
                       'items': items})
    return groups


_LOADERS = {'candidates': None, 'train': None,
            'avatar100': _items_avatar, 'compare30': _items_compare}


class _MarkStore:
    """Human review marks keyed by dataset:item_id; atomic single-file store."""

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()

    def _read(self):
        """Return just the marks mapping, whatever the on-disk shape."""
        try:
            with self.path.open('r', encoding='utf-8') as stream:
                data = json.load(stream)
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        source = data.get('marks') if isinstance(data.get('marks'), dict) else data
        return {key: row for key, row in source.items() if isinstance(key, str) and isinstance(row, dict)}

    def _write(self, marks):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({'schema_version': 1, 'marks': marks}, ensure_ascii=False, indent=1)
        temporary = self.path.with_suffix('.json.tmp')
        with temporary.open('w', encoding='utf-8') as stream:
            stream.write(payload)
        temporary.replace(self.path)

    def all(self):
        with self.lock:
            return dict(self._read())

    def put(self, dataset, item_id, status, note, reviewer):
        key = f'{dataset}:{item_id}'
        with self.lock:
            marks = self._read()
            if status == 'clear':
                marks.pop(key, None)
                self._write(marks)
                return {'cleared': True, 'key': key}
            mark = {'dataset': dataset, 'item_id': item_id, 'status': status,
                    'note': note, 'reviewer': reviewer,
                    'updated_at': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')}
            marks[key] = mark
            self._write(marks)
            return {'saved': True, 'mark': mark}

    def export_csv(self):
        rows = sorted(self._read().values(),
                      key=lambda row: (row.get('dataset', ''), row.get('item_id', '')))
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator='\n')
        writer.writerow(['dataset', 'item_id', 'status', 'note', 'reviewer', 'updated_at'])
        for row in rows:
            writer.writerow([row.get('dataset', ''), row.get('item_id', ''), row.get('status', ''),
                             row.get('note', ''), row.get('reviewer', ''), row.get('updated_at', '')])
        return buffer.getvalue()


def mount_review_routes(app, *, artifacts_root, marks_path, compare_motion_root=None,
                        ffmpeg=None, video_cache_dir=None, corpus=None):
    root = Path(artifacts_root).resolve()
    store = _MarkStore(marks_path)
    scores = _join_scores(root)
    _LOADERS['candidates'] = lambda dataset_root: _items_candidates(dataset_root, corpus)
    _LOADERS['train'] = lambda dataset_root: _items_train(dataset_root, scores, corpus)

    def _expanded_compare(dataset_root):
        merged = _items_compare(dataset_root)
        for key, prefix in (('train', 'v3d-train'), ('candidates', 'v3d-cand')):
            try:
                extra = _LOADERS[key](_dataset_dir(root, key))
            except (OSError, ValueError, KeyError):
                continue
            for group in extra:
                items = [item for item in group.get('items', []) if item.get('motion_url')]
                if not items:
                    continue
                group['items'] = items
                group['id'] = f'{prefix}:{group["id"]}'
                group['source'] = key
                merged.append(group)
        return merged

    _LOADERS['compare30'] = _expanded_compare
    # 评测产物是 MPEG-4 Part 2（浏览器 <video> 不支持），按需转码 H.264 并按源
    # 文件 SHA256 持久缓存；未配置 ffmpeg 时直接回源（仅完整下载可用）。
    transcode_lock = threading.Lock()
    cache_dir = Path(video_cache_dir) if video_cache_dir is not None else None

    def _playable(path):
        if ffmpeg is None or cache_dir is None:
            return path
        digest = _sha256_file(path)
        cached = cache_dir / f'{digest}.mp4'
        if cached.is_file():
            return cached
        with transcode_lock:
            if cached.is_file():
                return cached
            cache_dir.mkdir(parents=True, exist_ok=True)
            temporary = cache_dir / f'{digest}.{os.getpid()}.tmp.mp4'
            try:
                subprocess.run([ffmpeg, '-y', '-hide_banner', '-loglevel', 'error',
                                '-i', str(path), '-an', '-c:v', 'libx264',
                                '-preset', 'veryfast', '-crf', '23',
                                '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
                                str(temporary)], check=True, timeout=180)
                temporary.replace(cached)
            except (subprocess.SubprocessError, OSError) as error:
                temporary.unlink(missing_ok=True)
                raise HTTPException(409, f'Video transcoding failed: {error}') from error
        return cached

    def _dataset_state(key):
        directory = _dataset_dir(root, key)
        required = {'candidates': ['eval/results.json', 'manifest.json'],
                    'train': ['eval/records.json'],
                    'avatar100': ['eval/records.json', 'eval/references.json'],
                    'compare30': ['manifest.json', 'eval/recognition-records.json']}[key]
        missing = [name for name in required if not (directory / name).is_file()]
        return directory, missing

    @app.get('/v1/review/datasets')
    def datasets():
        listing = []
        for key in _DATASETS:
            _, missing = _dataset_state(key)
            available = not missing
            counts = {'groups': 0, 'items': 0}
            if available:
                try:
                    groups = _LOADERS[key](_dataset_dir(root, key))
                    counts = {'groups': len(groups),
                              'items': sum(len(group['items']) for group in groups)}
                except (OSError, ValueError, KeyError):
                    available = False
            listing.append({'key': key, 'available': available,
                            'reason': 'missing_artifacts' if not available else None,
                            'counts': counts})
        return {'enabled': True, 'datasets': listing}

    @app.get('/v1/review/datasets/{key}/items')
    def items(key: str):
        _require(key in _DATASETS, 'Unknown review dataset')
        directory, missing = _dataset_state(key)
        if missing:
            raise HTTPException(404, f'Review artifacts unavailable: {missing[0]}')
        try:
            groups = _LOADERS[key](directory)
        except (OSError, ValueError, KeyError) as error:
            raise HTTPException(409, f'Review artifacts unreadable: {error}') from error
        marks = store.all()
        for group in groups:
            for item in group['items']:
                item['mark'] = marks.get(f"{key}:{item['id']}")
        return {'key': key, 'groups': groups}

    @app.get('/v1/review/media/{key}/{sub}/{name}')
    def media(key: str, sub: str, name: str):
        _require(key in _DATASETS, 'Unknown review dataset')
        mapping = _DATASETS[key]['media']
        _require(sub in mapping, 'Unknown media folder')
        _require(_VIDEO_NAME.fullmatch(name) is not None, 'Unknown media file')
        folder = root / _DATASETS[key]['dir'] / mapping[sub]
        path = (folder / name).resolve()
        _require(path.is_relative_to(folder.resolve()) and path.is_file(), 'Media unavailable')
        size = path.stat().st_size
        _require(12 <= size <= _MAX_VIDEO, 'Media out of size bounds')
        with path.open('rb') as stream:
            header = stream.read(12)
        _require(len(header) == 12 and header[4:8] == b'ftyp', 'Media must be MP4')
        return FileResponse(_playable(path), media_type='video/mp4', headers={
            'Cache-Control': 'no-cache', 'X-Content-Type-Options': 'nosniff'})

    @app.get('/v1/review/motions/compare/{index}')
    def compare_motion(index: int):
        directory, missing = _dataset_state('compare30')
        if missing:
            raise HTTPException(404, 'Review artifacts unavailable')
        manifest = _load_json(directory / 'manifest.json')
        samples = manifest.get('samples', [])
        _require(isinstance(index, int) and 0 <= index < len(samples), 'Unknown motion index')
        entry = samples[index]
        recorded = Path(entry.get('motion', ''))
        if compare_motion_root is not None:
            path = Path(compare_motion_root) / recorded.name
        else:
            path = recorded
        path = path.resolve()
        expected_sha = entry.get('motion_sha256')
        _require(path.is_file(), 'Motion file unavailable')
        actual_sha = _sha256_file(path)
        _require(expected_sha is None or actual_sha == expected_sha, 'Motion file changed')
        document = _load_json(path)
        motion = document.get('motion') if isinstance(document.get('motion'), dict) else document
        _require({'clip', 'parents'} <= set(motion), 'Unexpected motion format')
        return {'sha256': actual_sha, 'motion': motion}

    @app.get('/v1/review/motions/corpus/{sample_id}')
    def corpus_motion(sample_id: str):
        _require(corpus is not None, 'Corpus unavailable')
        _require(_ITEM_ID.fullmatch(sample_id) is not None, 'Unknown sample')
        try:
            result = corpus.motion(sample_id)
        except (KeyError, ValueError, OSError) as error:
            raise HTTPException(404, 'Corpus motion unavailable') from error
        return {'sha256': result.get('sha256'), 'motion': result}

    @app.get('/v1/review/marks')
    def marks():
        return {'marks': store.all()}

    @app.put('/v1/review/marks')
    async def save_mark(request: Request):
        try:
            body = await request.json()
        except ValueError as error:
            raise HTTPException(422, 'Invalid mark payload') from error
        _require(isinstance(body, dict), 'Invalid mark payload')
        dataset = body.get('dataset')
        item_id = body.get('item_id')
        status = body.get('status')
        note = body.get('note') or ''
        reviewer = body.get('reviewer') or ''

        def invalid(message):
            raise HTTPException(422, message)
        if dataset not in _DATASETS: invalid('Unknown review dataset')
        if not (isinstance(item_id, str) and _ITEM_ID.fullmatch(item_id)): invalid('Invalid item id')
        if status not in _MARK_STATUS: invalid('Invalid mark status')
        if not (isinstance(note, str) and _NOTE.fullmatch(note)): invalid('Invalid note')
        if not (isinstance(reviewer, str) and _REVIEWER.fullmatch(reviewer)): invalid('Invalid reviewer')
        return store.put(dataset, item_id, status, note.strip(), reviewer.strip())

    @app.get('/v1/review/marks/export.csv')
    def export_marks():
        content = store.export_csv()
        return Response(content, media_type='text/csv; charset=utf-8', headers={
            'Content-Disposition': 'attachment; filename="review-marks.csv"',
            'X-Content-Type-Options': 'nosniff'})
