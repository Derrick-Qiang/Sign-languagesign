from dataclasses import replace
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from slbridge.slrt.assets import SLRTConfig
from slbridge.slrt.pose import RTMPoseExperimentalFrontend


def test_existing_protocol_stays_full_precision_and_detects_every_frame():
    c = SLRTConfig()
    assert c.precision == 'float32' and c.pose_detect_stride == 1
    changed = replace(c, precision='float16', pose_detect_stride=5)
    assert changed.to_dict()['pose_detect_stride'] == 5
    assert changed.to_dict()['precision'] == 'float16'


@pytest.mark.parametrize('value', [0, 31, True, 1.5])
def test_invalid_detection_interval_rejected(value):
    with pytest.raises(ValueError, match='pose_detect_stride'):
        SLRTConfig(pose_detect_stride=value)


def test_half_precision_never_silently_runs_as_cpu_or_unknown_precision():
    with pytest.raises(ValueError, match='precision'):
        SLRTConfig(precision='int8')
    with pytest.raises(ValueError, match='CUDA'):
        SLRTConfig(device='cpu', precision='float16')


def test_quality_loss_forgets_tracked_person_box():
    f = RTMPoseExperimentalFrontend.__new__(RTMPoseExperimentalFrontend)
    resets = []
    f.extractor = SimpleNamespace(extract=lambda image: (np.zeros((1, 133, 2)), np.zeros((1, 133))),
                                  reset_detection=lambda: resets.append(True))
    assert f.extract(np.zeros((512, 512, 3), np.uint8), frame_index=0, timestamp=0) is None
    assert resets == [True]


def test_frontend_uses_configured_detector_reuse(monkeypatch, tmp_path):
    import slbridge.slrt.pose as module
    import slbridge.uni_sign as uni
    captured = []

    class Extractor:
        def __init__(self, **kwargs):
            captured.append(kwargs)
            self.runtime_info = {}

    monkeypatch.setattr(module, 'require_file', lambda path, name: path)
    monkeypatch.setattr(module, 'sha256', lambda path: 'fixture-digest')
    monkeypatch.setattr(uni, 'RtmposeExtractor', Extractor)
    f = RTMPoseExperimentalFrontend(SLRTConfig(pose_detect_stride=5, rtmpose_cache_dir=str(tmp_path)))
    assert captured[0].get('detect_stride') == 5
    assert f.info['pose_detect_stride'] == 5


@pytest.mark.parametrize('detect_stride', [1, 5])
@pytest.mark.parametrize('next_box_count', [0, 1])
def test_standalone_slrt_rejects_multiple_boxes_before_pose_inference(monkeypatch, tmp_path,
                                                                      detect_stride, next_box_count):
    import slbridge.slrt.pose as module

    pose_box_counts = []
    detected_boxes = iter([np.zeros((2, 4)), np.zeros((next_box_count, 4))])

    def detect(_frame):
        return next(detected_boxes)

    def estimate_pose(_frame, *, bboxes):
        pose_box_counts.append(len(bboxes))
        # RTMLib uses a full-image fallback when given no boxes.
        count = max(1, len(bboxes))
        return np.zeros((count, 133, 2)), np.ones((count, 133))

    detect.session = estimate_pose.session = None

    class Wholebody:
        det_model = staticmethod(detect)
        pose_model = staticmethod(estimate_pose)

        def __init__(self, **_options):
            pass

        def __call__(self, frame):
            return self.pose_model(frame, bboxes=self.det_model(frame))

    monkeypatch.setitem(sys.modules, 'rtmlib', SimpleNamespace(Wholebody=Wholebody))
    monkeypatch.setattr(module, 'require_file', lambda path, name: path)
    monkeypatch.setattr(module, 'sha256', lambda path: 'fixture-digest')
    config = SLRTConfig(pose_detect_stride=detect_stride, rtmpose_cache_dir=str(tmp_path))
    frontend = RTMPoseExperimentalFrontend(config)
    frame = np.zeros((512, 512, 3), np.uint8)

    assert frontend.extract(frame, frame_index=0, timestamp=0) is None
    assert not pose_box_counts
    assert frontend.extractor._last_boxes is None
    assert frontend.extract(frame, frame_index=1, timestamp=0.1).shape == (133, 3)
    assert pose_box_counts == [next_box_count]


@pytest.mark.parametrize('secondary', ['false_box', 'occluded_person', 'second_person'])
def test_realtime_checks_for_a_second_human_before_discarding_the_pose(monkeypatch, tmp_path,
                                                                    secondary):
    from slbridge.realtime.service import RealtimeConfig, RealtimeService
    import slbridge.slrt.pose as module

    false_box = [0, 180, 50, 320]
    signer_box = [30, 10, 310, 315]
    boxes = np.array([false_box, signer_box], dtype=np.float32)
    points = np.zeros((2, 133, 2), dtype=np.float32)
    scores = np.ones((2, 133), dtype=np.float32)
    # The false box has shoulder-like activations spread over only 3 pixels.
    points[0, [5, 6]] = [[8, 251], [11, 251]]
    points[1, [0, 5, 6]] = [[152, 109], [241, 208], [84, 210]]
    if secondary != 'second_person':
        scores[0, :5] = .10
    if secondary == 'occluded_person':
        points[0, [5, 6]] = [[5, 251], [26, 251]]
    detections = []

    def detect(_frame):
        detections.append(True)
        return boxes

    def estimate_pose(_frame, *, bboxes):
        indices = [int(box[0] == signer_box[0]) for box in bboxes]
        return points[indices], scores[indices]

    detect.session = estimate_pose.session = None

    class Wholebody:
        det_model = staticmethod(detect)
        pose_model = staticmethod(estimate_pose)

        def __init__(self, **_options):
            pass

    monkeypatch.setitem(sys.modules, 'rtmlib', SimpleNamespace(Wholebody=Wholebody))
    monkeypatch.setattr(module, 'require_file', lambda path, name: path)
    monkeypatch.setattr(module, 'sha256', lambda path: 'fixture-digest')
    config = SLRTConfig(pose_backend='rtmpose-experimental', pose_detect_stride=5,
                        rtmpose_cache_dir=str(tmp_path))
    runtime = SimpleNamespace(info={}, predict=lambda *_args: None,
                              clear_frame_cache=lambda: None, close=lambda: None)
    service = RealtimeService(None, RealtimeConfig(slrt=config, sentence_translation=False),
                              runtime_factory=lambda _config: runtime)
    frame = np.zeros((512, 512, 3), np.uint8)

    try:
        service.warmup()
        detections.clear()
        with service._pose_session() as (extractor, _translator):
            frontend = RTMPoseExperimentalFrontend.from_shared(config, extractor)
            first = frontend.extract(frame, frame_index=0, timestamp=0)
            if secondary == 'false_box':
                assert first is not None
                np.testing.assert_allclose(first[0], [243.2, 174.4, 1.0])
                second = frontend.extract(frame, frame_index=1, timestamp=.0625)
                np.testing.assert_array_equal(second, first)
                assert len(detections) == 1
            else:
                assert first is None
    finally:
        service.close()
