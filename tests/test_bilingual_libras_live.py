from pathlib import Path
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from prototypes.learning.libras_live import make_libras_live_router
from prototypes.learning.paths import DEFAULT_PROJECT_ROOT, LearningPaths


PREVIEW = Path(__file__).resolve().parents[1] / "docs/product-prototype/SignBridge_Bilingual_Preview"


def test_requested_candidate_with_missing_artifacts_is_unavailable(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNBRIDGE_PREVIEW_LIBRAS_CANDIDATE", str(tmp_path))
    app = FastAPI()
    app.include_router(make_libras_live_router(PREVIEW))

    with TestClient(app) as client:
        response = client.get("/local/libras-live")

    assert response.status_code == 200
    assert response.json() == {
        "status": "unavailable",
        "model_id": "libras-pose-ridge-candidate-20261202",
        "reason": "candidate_worker_unavailable",
        "available": False,
        "labels": [],
        "label_count": 0,
    }


def test_libras_practice_rejects_missing_or_non_video_content():
    app = FastAPI()
    app.include_router(make_libras_live_router(paths=LearningPaths(DEFAULT_PROJECT_ROOT)))
    with TestClient(app) as client:
        assert client.post('/local/practice/libras', content=b'data').status_code == 415
        assert client.post('/local/practice/libras', headers={'content-type': 'video/webm'}).status_code == 422


@pytest.mark.parametrize('slrt_status,primary,pose_layout', [
    ('recognized', 'libras-slrt-eqt44-20261203', 'coco-wholebody-slrt-63'),
    ('no_candidate', 'libras-slrt-eqt44-20261203', 'coco-wholebody-slrt-63'),
    ('unavailable', 'libras-rf-pilot-20261009', 'mediapipe-holistic-75'),
])
def test_preview_compares_both_models_on_one_clip_and_ties_landmarks_to_primary(
        tmp_path, monkeypatch, slrt_status, primary, pose_layout):
    from prototypes.learning import libras_live

    paths = LearningPaths(tmp_path)
    paths.libras_slrt_bundle.mkdir(parents=True)
    sent = []

    async def rf(_self, payload, **_kwargs):
        request = json.loads(payload)
        sent.append(('rf', Path(request['video']).read_bytes()))
        return {'status': 'unsupported' if request['landmarks_only'] else 'recognized',
                'model_id': 'libras-rf-pilot-20261009', 'words': [{'text': 'Menos', 'label_id': 110}],
                'pose': {'layout': 'mediapipe-holistic-75', 'frames': []}}

    class Slrt:
        def __init__(self, adapter_paths):
            assert adapter_paths == paths

        def predict_video(self, path):
            sent.append(('slrt', Path(path).read_bytes()))
            return {'status': slrt_status, 'model_id': 'libras-slrt-eqt44-20261203',
                    'words': [{'text': 'Energia', 'label_id': 'item:92'}] if slrt_status == 'recognized' else [],
                    'pose': {'layout': 'coco-wholebody-slrt-63', 'frames': []}}

    monkeypatch.delenv('SIGNBRIDGE_PREVIEW_LIBRAS_CANDIDATE', raising=False)
    monkeypatch.setattr(libras_live._Classifier, 'classify', rf)
    app = FastAPI()
    app.include_router(make_libras_live_router(paths=paths, enable_slrt=True, slrt_factory=Slrt))
    content = {'content': b'same practice clip', 'headers': {'content-type': 'video/mp4'}}
    with TestClient(app) as client:
        response = client.post('/local/practice/libras', **content)
        assert response.status_code == 200
        result = response.json()
        assert result['model_id'] == primary
        assert result['pose']['layout'] == pose_layout
        assert result['model_comparison']['slrt']['status'] == slrt_status
        assert result['model_comparison']['random_forest']['words'][0]['label_id'] == 110
        assert 'pose' not in result['model_comparison']['slrt']
        assert sorted(sent) == [('rf', b'same practice clip'), ('slrt', b'same practice clip')]

        demo = client.post('/local/practice/libras?landmarks_only=1', **content).json()
        assert demo['status'] == 'unsupported'
        assert 'model_comparison' not in demo
        assert sent[-1] == ('rf', b'same practice clip')


def test_libras_practice_returns_model_keypoints_and_skips_unsupported_classification(monkeypatch):
    monkeypatch.delenv('SIGNBRIDGE_PREVIEW_LIBRAS_CANDIDATE', raising=False)
    paths = LearningPaths(DEFAULT_PROJECT_ROOT)
    video = paths.libras_course_dir / '验证临时/视频/111_Mais/5_IMG_4288.mp4'
    if not (paths.libras_python.is_file() and paths.libras_bundle.is_dir() and video.is_file()):
        pytest.skip('Local Libras recognition assets required')
    app = FastAPI()
    app.include_router(make_libras_live_router(paths=paths))
    with TestClient(app) as client:
        options = {'content': video.read_bytes(), 'headers': {'content-type': 'video/mp4'}}
        response = client.post('/local/practice/libras', **options)
        assert response.status_code == 200
        result = response.json()
        assert result['status'] == 'recognized'
        assert result['words'][0]['text'] == 'Mais'
        assert result['model_id'] == 'libras-rf-pilot-20261009'
        assert result['pose']['layout'] == 'mediapipe-holistic-75'
        frames = result['pose']['frames']
        assert len(frames) == 30
        assert frames[0]['time'] == 0
        assert frames[-1]['time'] > 2
        assert all(len(frame['points']) == 75 for frame in frames)
        assert any(point is not None for frame in frames for point in frame['points'][33:])

        response = client.post('/local/practice/libras?landmarks_only=1', **options)
        assert response.status_code == 200
        result = response.json()
        assert result['status'] == 'unsupported'
        assert result['words'] == []
        assert result['pose']['frames'] == frames
