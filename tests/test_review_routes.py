"""Human review routes over frozen evaluation artifacts (synthetic fixtures)."""
import hashlib
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from slbridge.review_routes import mount_review_routes

MP4 = b'\x00\x00\x00\x20ftypisom\x00\x00\x02\x00isomiso2avc1mp41' + b'\x00' * 32


def mp4_file(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(MP4)
    return hashlib.sha256(MP4).hexdigest()


@pytest.fixture()
def client(tmp_path):
    root = tmp_path / 'artifacts'

    candidates = root / 'demo-candidates-20261126'
    (candidates / 'eval').mkdir(parents=True)
    (candidates / 'eval' / 'results.json').write_text(json.dumps({'sentences': [{
        'sentence_id': 'S000001', 'reference': '你好。',
        'rows': [
            {'sample_id': 'S000001_P0000_T00', 'signer': '0', 'span': 10, 'status': 'ok',
             'text': '你好.', 'exact': True, 'relaxed': True},
            {'sample_id': 'S000001_P0002_T00', 'signer': '2', 'span': 12, 'status': 'ok',
             'text': '你好吗?', 'exact': False, 'relaxed': False}],
        'all_exact': False, 'all_relaxed': False}]}, ensure_ascii=False), encoding='utf-8')
    (candidates / 'manifest.json').write_text(json.dumps({'samples': [{
        'sentence_id': 'S000001',
        'versions': [{'sample_id': 'S000001_P0000_T00', 'signer': '0', 'frames': 10, 'fps': 30.0},
                     {'sample_id': 'S000001_P0002_T00', 'signer': '2', 'frames': 12, 'fps': 30.0}]}]},
        ensure_ascii=False), encoding='utf-8')
    mp4_file(candidates / 'inputs' / 'S000001_P0000_T00.mp4')

    train = root / 'train-accuracy-linux-20261123'
    (train / 'eval').mkdir(parents=True)
    (train / 'eval' / 'records.json').write_text(json.dumps([{
        'sample_id': 'S000003_P0004_T00', 'signer_id': '4', 'frames': 34, 'duration_s': 1.13,
        'gt_gloss': '谢谢', 'ref_sentence_upstream': '谢谢！',
        'clip': {'request_status': 'ok', 'text': '谢谢!', 'http_ms': 700.0},
        'raw': {'request_status': 'ok', 'text': '谢谢!', 'http_ms': 2100.0},
        'live': {'request_status': 'ok', 'text': '谢谢!', 'predicted_gloss': ['谢谢'],
                 'first_word_ms': 800.0},
        'clip_exact': True, 'raw_exact': True, 'realtime_exact': True, 'words_exact': True,
        'error': None}], ensure_ascii=False), encoding='utf-8')
    mp4_file(train / 'inputs' / 'S000003_P0004_T00.mp4')

    rejection = root / 'rejection-signal-linux-20261124'
    rejection.mkdir(parents=True)
    score_kind = 'length_penalized_beam_log_score_not_correctness_probability'
    (rejection / 'outputs.jsonl').write_text(
        json.dumps({'sample_id': 'S000003_P0004_T00', 'score_kind': score_kind,
                    'beam_score': -0.16}, ensure_ascii=False) + '\n' +
        json.dumps({'sample_id': 'other', 'score_kind': 'unknown', 'beam_score': -9.9}) + '\n',
        encoding='utf-8')

    avatar = root / 'avatar-accuracy-linux-20261123'
    (avatar / 'eval').mkdir(parents=True)
    (avatar / 'eval' / 'references.json').write_text(json.dumps([{
        'sample_id': 'cap-0001', 'ref_sentence_upstream': '通知', 'gt_gloss': None,
        'motion_review': 'demo_motion_only', 'language_review': 'unverified',
        'quality_warning': False}], ensure_ascii=False), encoding='utf-8')
    (avatar / 'eval' / 'records.json').write_text(json.dumps([{
        'sample_id': 'cap-0001', 'frames': 420, 'duration_s': 14.0,
        'intended_sentence_exact_upload': False, 'intended_sentence_exact_realtime': False,
        'upload': {'request_status': 'ok', 'text': '无关句。', 'http_ms': 4000.0},
        'live': {'request_status': 'ok', 'text': '', 'predicted_gloss': [],
                 'first_word_ms': 2300.0}}], ensure_ascii=False), encoding='utf-8')
    mp4_file(avatar / 'clips' / 'cap-0001.mp4')

    compare = root / 'avatar-human-compare-20261124'
    (compare / 'eval').mkdir(parents=True)
    motion_root = tmp_path / 'motions'
    motion_root.mkdir()
    motion_sha = (motion_root / '000.json')
    motion_sha.write_text(json.dumps({'motion': {'clip': {'id': 'train-native-S000011', 'fps': 30,
                                                          'frames': 33, 'poses': []},
                                                 'parents': [0] * 55, 'restJoints': []}},
                                    ensure_ascii=False), encoding='utf-8')
    motion_sha256 = hashlib.sha256(motion_sha.read_bytes()).hexdigest()
    human_sha = mp4_file(compare / 'human-clips' / '000.mp4')
    avatar_sha = mp4_file(compare / 'avatar-clips' / '000.mp4')
    (compare / 'manifest.json').write_text(json.dumps({'samples': [{
        'index': 0, 'sample_id': 'S000011_P0000_T00', 'signer_id': 'P0000', 'motion_frames': 33,
        'motion': str(motion_sha), 'motion_sha256': motion_sha256,
        'human_clip_sha256': human_sha, 'avatar_clip_sha256': avatar_sha}]},
        ensure_ascii=False), encoding='utf-8')
    (compare / 'eval' / 'recognition-records.json').write_text(json.dumps([
        {'index': 0, 'sample_id': 'S000011_P0000_T00', 'kind': 'avatar',
         'ref_sentence_upstream': '你是哪里人？', 'gt_gloss': '你 花 什么', 'gloss': [],
         'sentence': '', 'sentence_exact': False, 'windows_avatar_sentence': '无关。',
         'windows_sentence_exact': False, 'request_status': 'ok'},
        {'index': 0, 'sample_id': 'S000011_P0000_T00', 'kind': 'human',
         'ref_sentence_upstream': '你是哪里人？', 'gt_gloss': '你 花 什么',
         'gloss': ['你', '花', '什么'], 'sentence': '你是哪里人?', 'sentence_exact': True,
         'windows_human_sentence': '你是哪里人?', 'windows_sentence_exact': True,
         'request_status': 'ok'}], ensure_ascii=False), encoding='utf-8')

    app = FastAPI()
    mount_review_routes(app, artifacts_root=root,
                        marks_path=tmp_path / 'marks' / 'marks.json',
                        compare_motion_root=motion_root)
    return TestClient(app)


def test_datasets_listing(client):
    data = client.get('/v1/review/datasets').json()
    assert [row['key'] for row in data['datasets']] == ['candidates', 'train', 'avatar100', 'compare30']
    assert all(row['available'] for row in data['datasets'])
    counts = {row['key']: row['counts'] for row in data['datasets']}
    assert counts['candidates'] == {'groups': 1, 'items': 2}
    assert counts['train'] == {'groups': 1, 'items': 1}
    assert counts['compare30'] == {'groups': 1, 'items': 2}


def test_candidates_items_join_manifest(client):
    data = client.get('/v1/review/datasets/candidates/items').json()
    group = data['groups'][0]
    assert group['title'] == '你好。'
    assert [item['id'] for item in group['items']] == ['S000001_P0000_T00', 'S000001_P0002_T00']
    first = group['items'][0]
    assert first['meta']['frames'] == 10
    assert first['channels'][0]['exact'] is True
    assert first['videos'] == [{'role': 'human', 'url': '/v1/review/media/candidates/-/S000001_P0000_T00.mp4'}]


def test_train_items_join_beam_scores(client):
    item = client.get('/v1/review/datasets/train/items').json()['groups'][0]['items'][0]
    assert item['score']['beam'] == pytest.approx(-0.16)
    assert item['score']['kind'] == 'length_penalized_beam_log_score_not_correctness_probability'
    assert [channel['key'] for channel in item['channels']] == ['clip', 'raw', 'live']
    assert item['gloss_gt'] == '谢谢'
    assert item['channels'][2]['gloss'] == ['谢谢']


def test_avatar_items_expose_motion_and_review(client):
    item = client.get('/v1/review/datasets/avatar100/items').json()['groups'][0]['items'][0]
    assert item['motion_url'] == '/v1/animation/motions/cap-0001'
    assert item['meta']['motion_review'] == 'demo_motion_only'
    assert item['meta']['language_review'] == 'unverified'
    assert item['channels'][0]['exact'] is False


def test_compare_items_pair_sides(client):
    group = client.get('/v1/review/datasets/compare30/items').json()['groups'][0]
    human, avatar = group['items']
    assert human['id'] == '0-human' and avatar['id'] == '0-avatar'
    assert human['channels'][0]['exact'] is True and avatar['channels'][0]['exact'] is False
    assert human['motion_url'] is None
    assert avatar['motion_url'] == '/v1/review/motions/compare/0'
    assert human['videos'][0]['url'].endswith('/human/000.mp4')


def test_media_serving_and_guards(client):
    ok = client.get('/v1/review/media/candidates/-/S000001_P0000_T00.mp4')
    assert ok.status_code == 200
    assert ok.headers['content-type'].startswith('video/mp4')
    assert ok.content == MP4
    assert client.get('/v1/review/media/candidates/-/../secret.mp4').status_code in {403, 404}
    assert client.get('/v1/review/media/candidates/inputs/S000001_P0000_T00.mp4').status_code == 404
    assert client.get('/v1/review/media/train/-/S000003_P0004_T00.txt').status_code == 404
    assert client.get('/v1/review/media/compare30/-/000.mp4').status_code == 404
    assert client.get('/v1/review/media/compare30/human/000.mp4').status_code == 200


def test_compare_motion_sha_guard(client, tmp_path):
    ok = client.get('/v1/review/motions/compare/0').json()
    assert ok['motion']['clip']['id'] == 'train-native-S000011'
    assert len(ok['sha256']) == 64
    assert client.get('/v1/review/motions/compare/9').status_code == 404
    # 篡改动作文件后必须拒绝。
    motion = tmp_path / 'motions' / '000.json'
    motion.write_text('{"motion":{"clip":{"id":"tampered","fps":30,"frames":1,"poses":[]},"parents":[],"restJoints":[]}}',
                      encoding='utf-8')
    assert client.get('/v1/review/motions/compare/0').status_code == 404


def test_marks_round_trip_and_export(client):
    saved = client.put('/v1/review/marks', json={
        'dataset': 'train', 'item_id': 'S000003_P0004_T00', 'status': 'pass',
        'note': '正确', 'reviewer': '甲'}).json()
    assert saved['saved'] is True
    marks = client.get('/v1/review/marks').json()['marks']
    assert marks['train:S000003_P0004_T00']['status'] == 'pass'
    assert marks['train:S000003_P0004_T00']['note'] == '正确'
    items = client.get('/v1/review/datasets/train/items').json()['groups'][0]['items'][0]
    assert items['mark']['reviewer'] == '甲'
    export = client.get('/v1/review/marks/export.csv')
    assert export.status_code == 200
    assert 'dataset,item_id,status,note,reviewer,updated_at' in export.text
    assert 'train,S000003_P0004_T00,pass' in export.text
    cleared = client.put('/v1/review/marks', json={
        'dataset': 'train', 'item_id': 'S000003_P0004_T00', 'status': 'clear'}).json()
    assert cleared['cleared'] is True
    assert client.get('/v1/review/marks').json()['marks'] == {}


def test_mark_validation(client):
    assert client.put('/v1/review/marks', json={'dataset': 'nope', 'item_id': 'x',
                                                'status': 'pass'}).status_code == 422
    assert client.put('/v1/review/marks', json={'dataset': 'train', 'item_id': 'x y',
                                                'status': 'pass'}).status_code == 422
    assert client.put('/v1/review/marks', json={'dataset': 'train', 'item_id': 'x',
                                                'status': 'maybe'}).status_code == 422
    assert client.put('/v1/review/marks', json={'dataset': 'train', 'item_id': 'x',
                                                'status': 'pass', 'note': 'a\r\nb'}).status_code == 422


def test_missing_artifacts_reported(client, tmp_path):
    from fastapi import FastAPI
    empty = FastAPI()
    mount_review_routes(empty, artifacts_root=tmp_path / 'nothing',
                        marks_path=tmp_path / 'marks.json')
    empty_client = TestClient(empty)
    data = empty_client.get('/v1/review/datasets').json()
    assert all(not row['available'] for row in data['datasets'])
    assert empty_client.get('/v1/review/datasets/train/items').status_code == 404


def _write_script(path, body):
    path.write_text(body)
    path.chmod(0o755)
    return str(path)


def test_media_transcode_cache(tmp_path):
    """产物是 MPEG-4 Part 2；配置 ffmpeg 后按源 SHA 缓存 H.264 副本。"""
    import hashlib
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from slbridge.review_routes import mount_review_routes

    root = tmp_path / 'artifacts'
    train = root / 'train-accuracy-linux-20261123'
    (train / 'eval').mkdir(parents=True)
    (train / 'eval' / 'records.json').write_text(json.dumps([{
        'sample_id': 'S000003_P0004_T00', 'ref_sentence_upstream': '谢谢！',
        'clip': {}, 'raw': {}, 'live': {}, 'clip_exact': True, 'raw_exact': True,
        'realtime_exact': True, 'words_exact': True, 'error': None}]), encoding='utf-8')
    source = train / 'inputs' / 'S000003_P0004_T00.mp4'
    source.parent.mkdir(parents=True)
    source.write_bytes(MP4)
    cache = tmp_path / 'video-cache'
    marker = 'FAKEH264' + '0' * 56
    log_path = tmp_path / 'ffmpeg-calls.log'
    script_body = ('#!/bin/sh\n'
                   'for a in "$@"; do out="$a"; done\n'
                   f'printf %s {marker} > "$out"\n'
                   f'echo run >> {log_path}\n')
    script = _write_script(tmp_path / 'fake-ffmpeg', script_body)

    app = FastAPI()
    mount_review_routes(app, artifacts_root=root, marks_path=tmp_path / 'marks.json',
                        ffmpeg=script, video_cache_dir=cache)
    http = TestClient(app)
    first = http.get('/v1/review/media/train/-/S000003_P0004_T00.mp4')
    assert first.status_code == 200
    assert first.content.decode() == marker
    cached = list(cache.glob('*.mp4'))
    assert len(cached) == 1
    assert cached[0].stem == hashlib.sha256(MP4).hexdigest()
    # 第二次请求命中缓存，不再调用 ffmpeg。
    second = http.get('/v1/review/media/train/-/S000003_P0004_T00.mp4')
    assert second.status_code == 200 and second.content == first.content
    assert log_path.read_text().count('run') == 1


def test_media_transcode_failure_is_409(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from slbridge.review_routes import mount_review_routes

    root = tmp_path / 'artifacts'
    train = root / 'train-accuracy-linux-20261123'
    (train / 'eval').mkdir(parents=True)
    (train / 'eval' / 'records.json').write_text(json.dumps([{
        'sample_id': 'S000003_P0004_T00', 'ref_sentence_upstream': '谢谢！',
        'clip': {}, 'raw': {}, 'live': {}}]), encoding='utf-8')
    source = train / 'inputs' / 'S000003_P0004_T00.mp4'
    source.parent.mkdir(parents=True)
    source.write_bytes(MP4)
    script = _write_script(tmp_path / 'broken-ffmpeg', '#!/bin/sh\nexit 3\n')
    app = FastAPI()
    mount_review_routes(app, artifacts_root=root, marks_path=tmp_path / 'marks.json',
                        ffmpeg=script, video_cache_dir=tmp_path / 'cache')
    http = TestClient(app)
    assert http.get('/v1/review/media/train/-/S000003_P0004_T00.mp4').status_code == 409

class _FakeCorpus:
    _KNOWN = {'S000001_P0000_T00', 'S000003_P0004_T00'}

    def detail(self, sample_id):
        if sample_id in self._KNOWN:
            return {'playable': True}
        raise KeyError(sample_id)

    def motion(self, sample_id):
        self.detail(sample_id)
        return {'clip': {'id': f'soke-{sample_id}', 'fps': 30.0, 'frames': 2, 'poses': []},
                'parents': [0] * 55, 'restJoints': [], 'sha256': 'a' * 64}


def _corpus_client(tmp_path):
    root = tmp_path / 'artifacts'
    candidates = root / 'demo-candidates-20261126'
    (candidates / 'eval').mkdir(parents=True)
    (candidates / 'eval' / 'results.json').write_text(json.dumps({'sentences': [{
        'sentence_id': 'S000001', 'reference': '你好。',
        'rows': [{'sample_id': 'S000001_P0000_T00', 'signer': '0', 'span': 10, 'status': 'ok',
                  'text': '你好.', 'exact': True, 'relaxed': True},
                 {'sample_id': 'S000999_P0004_T00', 'signer': '4', 'span': 9, 'status': 'ok',
                  'text': '未知。', 'exact': False, 'relaxed': False}]}]}, ensure_ascii=False),
        encoding='utf-8')
    (candidates / 'manifest.json').write_text(json.dumps({'samples': []}), encoding='utf-8')
    train = root / 'train-accuracy-linux-20261123'
    (train / 'eval').mkdir(parents=True)
    (train / 'eval' / 'records.json').write_text(json.dumps([{
        'sample_id': 'S000003_P0004_T00', 'ref_sentence_upstream': '谢谢！',
        'clip': {}, 'raw': {}, 'live': {}, 'clip_exact': True, 'raw_exact': True,
        'realtime_exact': True, 'words_exact': True, 'error': None}]), encoding='utf-8')
    app = FastAPI()
    mount_review_routes(app, artifacts_root=root, marks_path=tmp_path / 'marks.json',
                        corpus=_FakeCorpus())
    return TestClient(app)


def test_corpus_motion_urls_and_endpoint(tmp_path):
    client = _corpus_client(tmp_path)
    train_item = client.get('/v1/review/datasets/train/items').json()['groups'][0]['items'][0]
    assert train_item['motion_url'] == '/v1/review/motions/corpus/S000003_P0004_T00'
    cand_items = client.get('/v1/review/datasets/candidates/items').json()['groups'][0]['items']
    assert cand_items[0]['motion_url'] == '/v1/review/motions/corpus/S000001_P0000_T00'
    assert cand_items[1]['motion_url'] is None
    body = client.get('/v1/review/motions/corpus/S000003_P0004_T00').json()
    assert body['sha256'] == 'a' * 64
    assert body['motion']['clip']['id'] == 'soke-S000003_P0004_T00'


def test_corpus_motion_unknown_and_disabled(tmp_path):
    client = _corpus_client(tmp_path)
    assert client.get('/v1/review/motions/corpus/S999999_P9999_T99').status_code == 404
    app = FastAPI()
    mount_review_routes(app, artifacts_root=tmp_path / 'none', marks_path=tmp_path / 'm.json')
    assert TestClient(app).get('/v1/review/motions/corpus/S000003_P0004_T00').status_code == 404

class _MetricsCorpus:
    def __init__(self, metrics):
        self._metrics = metrics

    def detail(self, sample_id):
        return {'playable': True, 'metrics': self._metrics}


def test_motion_quality_grading_and_group_best(tmp_path):
    from slbridge.review_routes import _corpus_entry, _best_quality

    good = _MetricsCorpus({'hand_max_step_degrees': 50, 'mapped_step_events_over60': 2})
    fair = _MetricsCorpus({'hand_max_step_degrees': 90, 'mapped_step_events_over60': 10})
    poor = _MetricsCorpus({'hand_max_step_degrees': 120, 'mapped_step_events_over60': 40})

    assert _corpus_entry(good, 'S000001_P0000_T00')[1]['grade'] == 'good'
    assert _corpus_entry(fair, 'S000001_P0000_T00')[1]['grade'] == 'fair'
    poor_quality = _corpus_entry(poor, 'S000001_P0000_T00')[1]
    assert poor_quality['grade'] == 'poor'
    assert poor_quality['hand_max_step_degrees'] == 120
    assert poor_quality['events_over60'] == 40
    assert _best_quality([{'motion_quality': poor_quality},
                          {'motion_quality': _corpus_entry(good, 'S000001_P0000_T00')[1]}])['grade'] == 'good'
    assert _corpus_entry(None, 'S000001_P0000_T00') == (None, None)
