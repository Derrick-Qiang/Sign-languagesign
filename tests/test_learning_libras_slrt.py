from types import SimpleNamespace

import numpy as np
import pytest
import torch

from prototypes.learning import libras_slrt
from prototypes.learning.practice_media import PracticeVideoError
from slbridge.slrt.assets import SLRTResourceError


def test_uses_frame_index_bin_centers_and_requires_all_16_bins():
    assert libras_slrt._sample_indices(16).tolist() == list(range(16))
    assert libras_slrt._sample_indices(33).tolist() == list(range(1, 33, 2))
    with pytest.raises(PracticeVideoError, match='insufficient_video_frames'):
        libras_slrt._sample_indices(15)


def test_reprojects_archive_pose_geometry_and_keeps_missing_frames():
    points = np.zeros((2, 133, 3), dtype=np.float32)
    points[0, 91, :] = [128, 384, .5]
    points[0, 92, :] = [-2, 384, .5]
    points[0, 71, :] = [384, 128, .75]
    pose = libras_slrt._pose_review(points, np.array([.12, .35]))
    assert pose['layout'] == 'coco-wholebody-slrt-63'
    assert pose['sampling'] == 'uniform-clip'
    first, missing = pose['frames']
    assert first['time'] == .12
    assert len(first['points']) == 63
    assert first['points'][0] == [.25, .75, .5]
    assert first['points'][1] is None
    assert first['points'][42] == [.75, .25, .75]
    assert missing == {'time': .35, 'points': [None] * 63}


def test_uses_only_single_person_with_archive_foreground_confidence():
    frame = np.zeros((320, 320, 3), np.uint8)
    xy = np.full((1, 133, 2), 80, np.float32)
    scores = np.full((1, 133), .5, np.float32)
    weak_hands = scores.copy()
    weak_hands[:, 91:] = .05
    samples = iter([(xy, scores), (xy, weak_hands), (np.repeat(xy, 2, 0), scores)])
    pose = SimpleNamespace(extract=lambda _: next(samples), resets=0)

    def reset():
        pose.resets += 1

    pose.reset_detection = reset
    points, valid = libras_slrt._extract_pose(pose, [frame] * 3)
    assert valid.tolist() == [True, False, False]
    assert points[0, 91].tolist() == [128, 128, .5]
    assert points[1:].sum() == 0
    assert pose.resets == 3


def _head_package():
    labels = [f'item:{index}' for index in range(44)]
    return {
        'mode': 'dual', 'class_ids': labels, 'display_pt': {label: label for label in labels},
        'mean': torch.ones(2048), 'scale': torch.full((2048,), 2.),
        'weight': torch.zeros(44, 2048), 'bias': torch.arange(44, dtype=torch.float32),
    }


def test_validates_dual_head_and_ranks_native_label_ids():
    package = _head_package()
    package['weight'][0, 0] = 50
    head = libras_slrt._validate_head(package)
    candidates = libras_slrt._rank_candidates(head, torch.full((1, 2048), 3.))
    assert candidates[0] == {
        'label_id': 'item:0', 'reference_id': 0, 'text': 'item:0',
        'score': pytest.approx(.9986, abs=.001),
    }
    assert [candidate['label_id'] for candidate in candidates[1:]] == ['item:43', 'item:42', 'item:41', 'item:40']
    package['scale'][0] = 0
    with pytest.raises(SLRTResourceError, match='scale'):
        libras_slrt._validate_head(package)


def test_zero_usable_pose_skips_rgb_backbone(monkeypatch, tmp_path):
    from threading import Lock

    video = tmp_path / 'clip.webm'
    frames = np.zeros((16, 320, 320, 3), np.uint8)
    monkeypatch.setattr(libras_slrt, '_decode_video', lambda path: (frames, np.arange(16) / 10, 24))
    model = libras_slrt.LibrasSlrt.__new__(libras_slrt.LibrasSlrt)
    model._lock = Lock()
    model._pose = SimpleNamespace(reset_detection=lambda: None, extract=lambda _: (np.empty((0, 133, 2)), []))
    model._backbone = lambda *_: pytest.fail('Backbone must not run without any usable pose')
    result = model.predict_video(video)
    assert result['model_id'] == libras_slrt.MODEL_ID
    assert result['status'] == 'no_candidate'
    assert result['words'] == result['candidates'] == []
    assert result['frames_analyzed'] == 16
    assert result['quality'] == {'source_frames': 24, 'missing_pose_frames': 16}
    assert result['pose']['frames'][-1] == {'time': 1.5, 'points': [None] * 63}


def test_masks_missing_pose_and_pools_rgb_then_pose_features(monkeypatch, tmp_path):
    from threading import Lock

    frames = np.zeros((16, 320, 320, 3), np.uint8)
    points = np.zeros((16, 133, 3), np.float32)
    valid = np.arange(16) % 2 == 0
    inputs = torch.zeros((1, 1, 16, 1, 1))
    monkeypatch.setattr(libras_slrt, '_decode_video', lambda path: (frames, np.arange(16) / 10, 24))
    monkeypatch.setattr(libras_slrt, '_extract_pose', lambda pose, frames: (points, valid))
    monkeypatch.setattr(libras_slrt, 'prepare_inputs', lambda frames, points, device: (None, inputs.clone()))
    model = libras_slrt.LibrasSlrt.__new__(libras_slrt.LibrasSlrt)
    model._lock = Lock()
    model._pose = object()
    model._head = libras_slrt._validate_head(_head_package())

    def backbone(rgb, maps):
        assert maps.flatten().tolist() == [0., -1.] * 8
        return torch.stack((torch.ones(1024), torch.full((1024,), 3.)))[None], torch.full((1, 2, 1024), 5.)

    def rank(head, features):
        assert features.shape == (1, 2048)
        assert features[0, :1024].eq(2.).all()
        assert features[0, 1024:].eq(5.).all()
        return [{'label_id': 'item:7', 'reference_id': 7, 'text': 'Quero', 'score': .5}]

    model._backbone = backbone
    monkeypatch.setattr(libras_slrt, '_rank_candidates', rank)
    result = model.predict_video(tmp_path / 'clip.mp4')
    assert result['status'] == 'recognized'
    assert result['words'] == result['candidates']
    assert result['quality']['missing_pose_frames'] == 8
