"""Bounded pose-only utterance buffer with conservative pause boundaries."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class PoseSample:
    index: int
    timestamp: float
    keypoints: np.ndarray


@dataclass(frozen=True)
class PoseSegment:
    reason: str
    samples: tuple[PoseSample, ...]


class UtteranceBuffer:
    @property
    def active(self):
        return self._samples is not None and not self._blocked

    @property
    def resyncing(self):
        """True while recovering from a truncated / overflowed utterance.

        RESYNC is a recoverable waiting state, not a permanent block. A valid
        pause or an external manual boundary returns the buffer to idle.
        Continuous motion alone must NOT start a new sentence, otherwise a
        single action could be split into two utterances.
        """
        return self._blocked

    @property
    def state(self):
        if self._blocked:
            return 'resyncing'
        if self._samples is not None:
            return 'active'
        return 'idle'

    @property
    def resync_reason(self):
        return self._resync_reason

    @property
    def segment_start_frame(self):
        return self._samples[0].index if self._samples else None

    def __init__(self, *, fps=30, pause_seconds=.8, max_frames=256, max_seconds=8,
                 motion_threshold=.018, require_words=True):
        if (not math.isfinite(fps) or not 10 <= fps <= 60 or not .4 <= pause_seconds <= 2
                or type(max_frames) is not int or not 16 <= max_frames <= 1024 or not 1 <= max_seconds <= 20
                or type(require_words) is not bool):
            raise ValueError('Invalid utterance buffer limits')
        self.fps, self.pause_seconds = fps, pause_seconds
        self.require_words = require_words
        self.max_frames, self.max_seconds = max_frames, max_seconds
        self.motion_threshold = motion_threshold
        self.min_frames = max(4, int(fps*.25))
        self._pre = deque(maxlen=max(2, int(fps*.2)))
        self.reset()

    def reset(self):
        self._pre.clear()
        self._samples = None
        self._previous = None
        self._trail = deque(maxlen=max(4, int(self.fps * 0.5)))
        self._last_index = self._last_stamp = None
        self._last_motion = self._last_word = -math.inf
        self._moving_run = 0
        self.motion_start_frame = None
        self.motion_run = 0
        self._has_words = False
        self._resting = False
        self._blocked = False
        self._resync_reason = None
        self.overflowed = False

    def _enter_resync(self, reason):
        # Drop the truncated prefix so it can never be translated as a full
        # sentence; the buffer waits for a pause or a manual boundary instead.
        self.reset()
        self._blocked = True
        self.overflowed = True
        self._resync_reason = reason

    def observe(self, packet, keypoints, *, has_words, word_changed, blank):
        if not self.collect(packet, keypoints):
            return None
        return self.take_if_paused(has_words=has_words, word_changed=word_changed, blank=blank)

    def collect(self, packet, keypoints, *, resume_after_gap=False):
        """Record real poses and update activity before decoding this frame."""
        if self._last_index is not None and (packet.frame_index != self._last_index+1 or
                                             packet.timestamp-self._last_stamp > .5):
            if resume_after_gap:
                self._previous = None
                self._trail.clear()
            else:
                self.reset()
        points = np.asarray(keypoints, dtype=np.float32)
        if points.shape != (133,3) or not np.isfinite(points).all():
            self.reset()
            return False
        scale = max(float(np.linalg.norm(points[5,:2]-points[6,:2])), 64.)
        moving = False
        if self._previous is not None:
            valid = (points[91:,2]>.2) & (self._previous[91:,2]>.2)
            if valid.sum() >= 8:
                distance = np.linalg.norm(points[91:,:2]-self._previous[91:,:2], axis=-1)
                frame_motion = float(np.median(distance[valid]))/scale > self.motion_threshold
                center = np.median(points[91:,:2][valid], axis=0)
                net = (float(np.linalg.norm(center-self._trail[0]))/scale
                       if len(self._trail) == self._trail.maxlen else 0.)
                self._trail.append(center)
                moving = frame_motion or net > 2*self.motion_threshold
                # A stationary second hand can hide movement in the pooled median.
                if not moving:
                    for hand in (slice(0, 21), slice(21, 42)):
                        visible = valid[hand]
                        if visible.sum() >= 8 and np.median(distance[hand][visible])/scale > self.motion_threshold:
                            moving = True
                            break
            else:
                self._trail.clear()
        self._previous = points.copy()
        self._last_index, self._last_stamp = packet.frame_index, packet.timestamp
        if moving:
            if packet.timestamp - self._last_motion >= .2:
                self.motion_run += 1
            self._last_motion = packet.timestamp
        if self._blocked:
            # RESYNC: keep waiting through continuous motion; only a real pause
            # (or an external manual boundary) may return us to idle.
            if not moving and packet.timestamp-self._last_motion >= self.pause_seconds:
                self.reset()
            return False
        points = points.copy(); points.setflags(write=False)
        sample = PoseSample(packet.frame_index, packet.timestamp, points)
        if self._samples is None:
            self._pre.append(sample)
            if moving and self._moving_run == 0:
                self.motion_start_frame = packet.frame_index
            self._moving_run = self._moving_run+1 if moving else 0
            if self._moving_run >= 2:
                self._samples = list(self._pre)
        else:
            self._samples.append(sample)
        if self._samples is None:
            return False
        duration = packet.timestamp-self._samples[0].timestamp
        if len(self._samples) > self.max_frames or duration > self.max_seconds:
            self._enter_resync('utterance_limit')
            self._last_motion = packet.timestamp
            self._previous = points
            self._last_index, self._last_stamp = packet.frame_index, packet.timestamp
            return False
        hands = points[91:]; visible = hands[:,2]>.2
        self._resting = (visible.sum() >= 8 and float(points[5:7,2].min())>.2 and
                         float(np.median(hands[visible,1])) > float(points[5:7,1].mean())+.8*scale)
        return True

    def take_if_paused(self, *, has_words, word_changed, blank, settled_blank_seconds=None):
        if word_changed:
            self._last_word = self._last_stamp
        self._has_words = has_words
        words_ready = self._has_words or not self.require_words
        if not (self.active and words_ready and len(self._samples) >= self.min_frames):
            return None
        word_quiet = self._last_stamp - self._last_word
        word_wait = self.pause_seconds if settled_blank_seconds is not None else .35
        if word_quiet < word_wait:
            return None
        if self._last_stamp - self._last_motion >= self.pause_seconds and (blank or self._resting):
            return self.take('pause')
        # Longer classified silence can close a word segment despite pose jitter.
        if has_words and settled_blank_seconds is not None and settled_blank_seconds >= 2 * self.pause_seconds:
            return self.take('word_pause')
        return None

    def pause_evidence(self):
        return dict(last_motion=self._last_motion if math.isfinite(self._last_motion) else None,
                    last_new_word=self._last_word if math.isfinite(self._last_word) else None,
                    resting=self._resting)

    def take(self, reason):
        samples = self._samples
        words_ready = self._has_words or not self.require_words
        valid = (not self._blocked and words_ready and samples is not None
                 and len(samples) >= self.min_frames)
        result = PoseSegment(reason, tuple(samples)) if valid else None
        # A manual boundary while resyncing clears the resync state (recovery
        # path) without emitting the truncated prefix as a sentence.
        self.reset()
        return result
