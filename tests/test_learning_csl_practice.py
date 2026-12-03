from contextlib import contextmanager

import numpy as np
import pytest

from slbridge.realtime.engine import RealtimeEngine
from slbridge.realtime.worker import LiveSession
from slbridge.slrt.assets import SLRTConfig
from tests.test_realtime_engine import GapRuntime, WindowRecordingRuntime
from tests.test_realtime_segment import pose


class FixtureService:
    def __init__(self, runtime=None, pose_at=None):
        self.runtime = runtime if runtime is not None else WindowRecordingRuntime()
        self.pose_at = pose_at or (lambda index: None if index == 0 else pose(max(0, min(index - 5, 12)) * 5))

    def create_practice_session(self, *, fps, max_seconds, pose_sink):
        pose_at = self.pose_at

        class Frontend:
            info = {}

            def extract(self, _, *, frame_index, timestamp):
                return pose_at(frame_index)

            def close(self):
                pass

        @contextmanager
        def factory(session):
            engine = RealtimeEngine(session, self.runtime, Frontend(), SLRTConfig(stride=2, vote_size=1),
                                    fps=fps, max_seconds=max_seconds, pose_sink=pose_sink,
                                    model_info={'slrt_model_id': 'fixture'})
            try:
                yield engine
            finally:
                engine.close()

        return LiveSession(source_epoch=0, engine_factory=factory, queue_size=2)


def test_recorded_csl_uses_gloss_results_and_native_points_in_video_coordinates():
    from prototypes.learning.csl_practice import analyze_csl_clip

    frames = [np.zeros((60, 120, 3), dtype=np.uint8) for _ in range(24)]
    times = np.arange(len(frames)) / 12
    result = analyze_csl_clip(FixtureService(), frames, times)

    assert result['status'] == 'recognized'
    assert result['interrupted'] is False
    assert result['model_id'] == 'fixture'
    assert result['words'][0]['text'] == '我'
    assert result['windows_analyzed'] > 0
    assert result['frames_analyzed'] == 24
    assert result['pose']['layout'] == 'coco-wholebody-slrt-63'
    samples = result['pose']['frames']
    assert samples[0] == {'time': 0, 'points': None}
    assert samples[1]['time'] == pytest.approx(times[1], abs=1e-6)
    assert len(samples[1]['points']) == 63
    assert samples[1]['points'][0] == pytest.approx([200 / 512, (350 - 128) / 256, 1])


def test_recorded_csl_preserves_rest_gating_and_reports_analysis_without_a_word():
    from prototypes.learning.csl_practice import analyze_csl_clip

    frames = [np.zeros((120, 60, 3), dtype=np.uint8) for _ in range(5)]
    service = FixtureService()
    result = analyze_csl_clip(service, frames, np.arange(len(frames)) / 12)

    assert result['status'] == 'no_candidate'
    assert result['interrupted'] is False
    assert result['words'] == []
    assert result['windows_analyzed'] == 0
    assert service.runtime.frames == []
    assert result['pose']['frames'][1]['points'][0] == pytest.approx([(200 - 128) / 256, 350 / 512, 1])


def test_recorded_csl_keeps_emitted_words_and_flags_their_interrupted_segment():
    from prototypes.learning.csl_practice import analyze_csl_clip

    frames = [np.full((32, 32, 3), i, dtype=np.uint8) for i in range(44)]
    times = np.arange(len(frames)) / 12
    times[20:] += .75
    service = FixtureService(runtime=GapRuntime(), pose_at=lambda index: pose((index % 2) * 6, high=True))
    result = analyze_csl_clip(service, frames, times)

    assert result['status'] == 'recognized'
    assert [word['text'] for word in result['words']] == ['前词', '后词']
    assert result['interrupted'] is True
    assert result['frames_analyzed'] == len(frames)
