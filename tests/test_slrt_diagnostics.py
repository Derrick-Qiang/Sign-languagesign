"""Diagnostic mode must not change default inference results."""
from dataclasses import replace

import numpy as np
import pytest

from slbridge.slrt.assets import SLRTConfig
from slbridge.slrt.diagnostics import WindowDiagnostics, pose_region_flags
from slbridge.slrt.stream import SLRTStream
from slbridge.sources import FramePacket


class Runtime:
    vocabulary = ('<blank>', 'A', 'B')
    info = {'test_double': True}

    def __init__(self, probability=None):
        self.windows = []
        self.probability = np.array([.05, .9, .05], np.float32) if probability is None else probability

    def predict(self, rgb, kp):
        self.windows.append(rgb[:, 0, 0, 0].tolist())
        return self.probability.copy(), dict(preprocess_ms=1., inference_ms=1., window_total_ms=2.)


class HeadedRuntime(Runtime):
    def predict_diagnostics(self, rgb, kp):
        probability = self.probability.copy()
        heads = (probability, probability, probability)
        return probability, heads, dict(preprocess_ms=1., inference_ms=1., window_total_ms=2.)


class Pose:
    info = {'test_double': True}
    closed = False

    def extract(self, *args, **kwargs):
        return np.zeros((133, 3), np.float32)

    def close(self):
        self.closed = True


def packet(i, fps=30., source='test'):
    return FramePacket(np.full((16, 16, 3), i % 255, np.uint8), i / fps, i, source)


def run_stream(runtime, *, diagnostics=None, frames=40, vote_size=1, stride=4):
    windows = []
    stream = SLRTStream(runtime, Pose(), SLRTConfig(vote_size=vote_size, stride=stride),
                        window_sink=windows.append, diagnostics=diagnostics)
    for i in range(frames):
        stream.feed(packet(i))
    stream.flush()
    return stream, windows


def test_default_and_diagnostic_modes_publish_identical_scores_and_gloss():
    default_stream, default_windows = run_stream(Runtime())
    diagnostic = WindowDiagnostics(('<blank>', 'A', 'B'))
    diagnostic_stream, diagnostic_windows = run_stream(Runtime(), diagnostics=diagnostic)
    assert [w['top_id'] for w in default_windows] == [w['top_id'] for w in diagnostic_windows]
    assert [w['top_probability'] for w in default_windows] == [w['top_probability'] for w in diagnostic_windows]
    assert default_stream.result()['gloss_sequence'] == diagnostic_stream.result()['gloss_sequence']
    assert 'raw_top_id' not in default_windows[0]
    assert diagnostic_windows[0]['raw_top_id'] == diagnostic_windows[0]['top_id']
    assert diagnostic.windows == diagnostic_stream.windows_processed == len(diagnostic_windows)


def test_diagnostic_mode_records_heads_and_raw_scores_without_changing_decode():
    probability = np.array([.2, .7, .1], np.float32)
    default_stream, default_windows = run_stream(Runtime(probability))
    diagnostic = WindowDiagnostics(('<blank>', 'A', 'B'))
    diagnostic_stream, diagnostic_windows = run_stream(HeadedRuntime(probability), diagnostics=diagnostic)
    assert [w['top_id'] for w in default_windows] == [w['top_id'] for w in diagnostic_windows]
    assert diagnostic_windows[0]['head_top_ids'] == [1, 1, 1]
    assert diagnostic_windows[0]['score_type'] == 'uncalibrated_mean_ensemble_probability'
    assert diagnostic_windows[0]['class_constraint']['applied'] is False

    assert diagnostic._has_heads is True


def test_constraint_diagnostics_keep_raw_and_constrained_scores_separate(tmp_path):
    config = replace(SLRTConfig(vote_size=1, stride=4), open_class_weight=.5)
    runtime = Runtime()
    diagnostics = WindowDiagnostics(runtime.vocabulary)
    windows = []
    stream = SLRTStream(runtime, Pose(), config, window_sink=windows.append, diagnostics=diagnostics)
    for i in range(20):
        stream.feed(packet(i))
    stream.flush()
    assert windows[0]['class_constraint']['applied'] is True
    saved = diagnostics.save(tmp_path / 'scores.npz')
    assert saved['windows'] == len(windows)
    with np.load(tmp_path / 'scores.npz', allow_pickle=False) as data:
        assert data['ensemble'].shape == (len(windows), 3)
        assert data['constrained'].shape == (len(windows), 3)
        assert data['score_type'].item() == 'uncalibrated_mean_ensemble_probability'
        assert data['vocabulary_json'].item() == '["<blank>", "A", "B"]'
        assert np.array_equal(data['ensemble'][0], runtime.probability)


def test_pose_region_flags_split_visible_points_by_group():
    points = np.zeros((133, 3), np.float64)
    points[0] = (10., 10., .9)
    points[91:133] = (256., 256., .9)
    points[23:91] = (256., 256., .9)
    flags = pose_region_flags(points)
    assert flags['rgb_effective_region_512'] == [40.0, 472.0]
    assert flags['bodies_outside'] == 1
    assert flags['hands_outside'] == 0
    assert flags['face_outside'] == 0
    points[91:133, 0] = 500.
    flags = pose_region_flags(points)
    assert flags['hands_outside'] == 42
    assert flags['fingertips_outside'] == 10


def test_network_heads_reproduce_ensemble_bit_exactly():
    torch = pytest.importorskip('torch')
    from slbridge.slrt.network import SLRTNetwork

    torch.manual_seed(0)
    model = SLRTNetwork(classes=5).eval()
    rgb = torch.rand(1, 3, 16, 224, 224)
    heatmaps = torch.rand(1, 63, 16, 112, 112)
    with torch.inference_mode():
        ensemble = model(rgb, heatmaps)
        ensemble_diagnostic, heads = model.forward_diagnostics(rgb, heatmaps)
    assert torch.equal(ensemble, ensemble_diagnostic)
    assert torch.equal(torch.stack(heads).mean(0), ensemble)
    assert len(heads) == 3