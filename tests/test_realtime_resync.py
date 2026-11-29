"""Realtime Runtime Stability Phase 1: recoverable RESYNC behaviour."""
from types import SimpleNamespace

import numpy as np

from slbridge import realtime_engine as m
from slbridge import realtime_segment as seg
from slbridge.realtime_protocol import DecodedFrame
from slbridge.runtime_contracts import CancellationToken
from slbridge.slrt.assets import SLRTConfig
from slbridge.sources import FramePacket
from tests.test_realtime_segment import pose


def buffer_feed(buffer, index, shift=0, high=False):
    packet = FramePacket(np.zeros((32, 32, 3), np.uint8), index / 10, index, 'test')
    return buffer.observe(packet, pose(shift, high), has_words=True,
                          word_changed=index == 4, blank=False)


class _Runtime:
    vocabulary = ('<blank>', '我')
    info = {'test_double': True}

    def predict(self, *args):
        return np.array([.01, .99], np.float32), dict(preprocess_ms=0, inference_ms=0, window_total_ms=0)


def _engine(frontend):
    events = []
    translations = []
    session = SimpleNamespace(session_id='t', source_epoch=1, cancelled=False,
                              cancellation=CancellationToken(),
                              emit=lambda kind, **data: events.append(dict(data, type=kind)))

    def translate(points, scores, **kwargs):
        translations.append((points.copy(), scores.copy()))
        return '译文', {}

    engine = m.RealtimeEngine(session, _Runtime(), frontend, SLRTConfig(stride=2, vote_size=1),
                              translator=translate, fps=10, pause_seconds=.8)
    return engine, events, translations


def _feed(engine, index):
    engine.feed(DecodedFrame(FramePacket(np.full((32, 32, 3), index, np.uint8),
                                         index / 10, index, 't'), index * 100))


class _StaticLow:
    info = {'fixture': True}

    def extract(self, image, **kwargs):
        return pose(0, high=False)

    def close(self):
        pass


class _ContinuousHigh:
    """Hands stay high (rest is False) so a pause boundary can never fire."""

    def __init__(self):
        self.info = {'fixture': True}
        self.i = 0

    def extract(self, image, **kwargs):
        self.i += 1
        return pose(self.i * 8, high=True)

    def close(self):
        pass


class _RampThenHoldLow:
    """Move low briefly to start a segment, then hold low so a pause can fire."""

    def __init__(self):
        self.info = {'fixture': True}
        self.i = 0

    def extract(self, image, **kwargs):
        self.i += 1
        return pose(self.i * 10, high=False) if self.i <= 8 else pose(80, high=False)

    def close(self):
        pass


def test_overflow_enters_an_explicit_resync_state():
    buffer = seg.UtteranceBuffer(fps=10, max_frames=16, max_seconds=20)
    for index in range(30):
        assert buffer_feed(buffer, index, shift=index * 10, high=True) is None
    assert buffer.overflowed and buffer.resyncing
    assert buffer.state == 'resyncing' and buffer.resync_reason == 'utterance_limit'
    assert buffer.take('manual') is None
    assert buffer.state == 'idle' and not buffer.overflowed and not buffer.resyncing


def test_resync_continuous_motion_does_not_start_a_new_sentence():
    buffer = seg.UtteranceBuffer(fps=10, pause_seconds=.8, max_frames=16, max_seconds=20)
    for index in range(30):
        buffer_feed(buffer, index, shift=index * 10, high=True)
    assert buffer.state == 'resyncing'
    for index in range(30, 60):
        buffer_feed(buffer, index, shift=index * 10, high=True)
    assert buffer.state == 'resyncing' and buffer._samples is None
    assert buffer.take('manual') is None


def test_resync_returns_to_idle_after_a_valid_pause_without_emitting_truncation():
    buffer = seg.UtteranceBuffer(fps=10, pause_seconds=.8, max_frames=16, max_seconds=20)
    for index in range(30):
        buffer_feed(buffer, index, shift=index * 10, high=True)
    assert buffer.state == 'resyncing'
    for index in range(30, 48):
        buffer_feed(buffer, index, shift=0, high=True)
    assert buffer.state == 'idle'


def test_decoded_words_before_any_motion_are_counted_as_gated_not_emitted():
    engine, events, translations = _engine(_StaticLow())
    for index in range(30):
        _feed(engine, index)
    performance = engine.performance()
    assert performance['word_events'] > 0
    assert performance['words_gated_inactive'] > 0
    assert performance['words_emitted'] == 0
    assert performance['tracker_state'] == 'idle'
    assert not any(event['type'] == 'word' for event in events)
    assert not translations
    engine.close()


def test_overflow_resync_never_commits_a_truncated_sentence_and_recovers():
    frontend = _ContinuousHigh()
    engine, events, translations = _engine(frontend)
    engine.tracker.max_frames = 16
    engine.tracker.max_seconds = 20
    for index in range(30):
        _feed(engine, index)
    assert engine.tracker.state == 'resyncing'
    assert engine.tracker.resync_reason == 'utterance_limit'
    assert not translations
    assert any(event['type'] == 'utterance_reset' and event.get('reason') == 'utterance_limit'
               for event in events)
    engine.boundary()
    assert engine.tracker.state == 'idle'
    assert not translations
    committed_before = len([e for e in events if e['type'] == 'sentence' and e['status'] == 'committed'])
    engine.tracker.max_frames = 256
    engine.stream.frontend = _RampThenHoldLow()
    for index in range(30, 62):
        _feed(engine, index)
    engine.boundary()
    committed_after = [e for e in events if e['type'] == 'sentence' and e['status'] == 'committed']
    assert len(committed_after) > committed_before
    assert len(translations) >= 1
    engine.close()
