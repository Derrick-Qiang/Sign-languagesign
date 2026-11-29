"""Incremental majority vote and run compression, with bounded working state."""
from __future__ import annotations

from collections import deque
import math
import numpy as np


_SHORT_BLANK_SECONDS = .200001


class IncrementalGlossDecoder:
    """Center vote requires future *arrived* windows; only EOS repeats the edge.

    final means the raw run has ended, never human semantic confirmation.
    Scores are the mean ensemble probability of the voted class, uncalibrated.
    """
    def __init__(self, vocabulary, *, vote_size=7, soft_blank_threshold=None, top_k=3):
        if not vocabulary or vocabulary[0] != '<blank>':
            raise ValueError('Decoder requires blank at index 0')
        if type(vote_size) is not int or vote_size < 1 or vote_size % 2 == 0:
            raise ValueError('vote_size must be positive and odd')
        if soft_blank_threshold is not None and (type(soft_blank_threshold) not in (int,float)
                or not math.isfinite(soft_blank_threshold) or not 0 < soft_blank_threshold <= 1):
            raise ValueError('soft_blank_threshold must be in (0,1] or None')
        if type(top_k) is not int or not 1 <= top_k <= 10:
            raise ValueError('top_k must be an integer in [1,10]')
        self.vocabulary = tuple(vocabulary)
        self.vote_size = vote_size
        self.soft_blank_threshold = None if soft_blank_threshold is None else float(soft_blank_threshold)
        self.top_k = top_k
        self.reset()

    def reset(self):
        self._pending = deque()
        self._left = deque(maxlen=self.vote_size // 2)
        self._first = self._last = self._active = None
        self._held_blank = False
        self._next_id = 0
        self._flushed = False

    def discard_pending_context(self):
        """Start voting again without splitting an already-decoded word run."""
        self._pending.clear()
        self._left.clear()
        self._first = None
        self._held_blank = False

    def push(self, probabilities, *, anchor_time, available_time, evidence_range, motion_run=None):
        if self._flushed:
            raise ValueError('reset decoder before feeding after EOS')
        p = np.asarray(probabilities, dtype=np.float32)
        if (p.shape != (len(self.vocabulary),) or not np.isfinite(p).all() or
                (p < 0).any() or (p > 1).any() or not np.isclose(p.sum(), 1, atol=1e-4)):
            raise ValueError('Expected actual normalized class probabilities')
        if not all(math.isfinite(t) for t in (anchor_time, available_time, *evidence_range)) or available_time < anchor_time:
            raise ValueError('Prediction timestamps must be finite and ordered')
        if self._last is not None and anchor_time <= self._last['time']:
            raise ValueError('Prediction anchors must strictly increase')
        item = dict(prob=p.copy(), token=int(p.argmax()), time=float(anchor_time),
                    available=float(available_time), evidence=tuple(evidence_range), motion_run=motion_run)
        self._first = self._first or item
        self._last = item
        self._pending.append(item)
        return self._drain(eos=False)

    def _drain(self, *, eos):
        events = []
        half = self.vote_size // 2
        while self._pending and (eos or len(self._pending) > half):
            center = self._pending[0]
            left = list(self._left)
            left = [self._first] * (half - len(left)) + left
            right = list(self._pending)[:half+1]
            right += [self._last] * (half + 1 - len(right))
            window = left + right
            mean_prob = np.mean([r['prob'] for r in window], axis=0)
            counts = np.bincount([r['token'] for r in window], minlength=len(self.vocabulary))
            k = int(counts.argmax()) if counts.max() > self.vote_size // 2 else 0
            soft_blank = False
            if k == 0 and self.soft_blank_threshold is not None:
                ranked = np.argsort(-mean_prob)
                candidate = next((int(i) for i in ranked if int(i) != 0), 0)
                if candidate and float(mean_prob[candidate]) >= self.soft_blank_threshold:
                    k, soft_blank = candidate, True
            p = float(np.mean([r['prob'][k] for r in window]))
            available = max(r['available'] for r in window)
            self._left.append(self._pending.popleft())
            active = self._active
            if (active is not None and k == 0 and not self._held_blank
                    and counts[0] < self.vote_size and center['motion_run'] is not None
                    and center['motion_run'] == active['motion_run']
                    and center['time'] - active['time_range'][1] <= _SHORT_BLANK_SECONDS):
                self._held_blank = True
                continue
            starts_again = (self._held_blank and active is not None
                            and (center['motion_run'] != active['motion_run']
                                 or center['time'] - active['time_range'][1] > 2 * _SHORT_BLANK_SECONDS))
            self._held_blank = False
            if active is not None and (active['token_id'] != k or starts_again):
                events.append(self._event('final', available, 'run_ended'))
                self._active = None
            if k != 0:
                if self._active is None:
                    self._active = dict(event_id=self._next_id, token_id=k, gloss=self.vocabulary[k],
                                        time_range=[center['time'], center['time']],
                                        evidence_time_range=[min(r['evidence'][0] for r in window),max(r['evidence'][1] for r in window)],
                                        score_sum=0., count=0, soft_blank=False, class_scores=np.zeros_like(mean_prob))
                    self._next_id += 1
                self._active['time_range'][1] = center['time']
                self._active['evidence_time_range'][0] = min(self._active['evidence_time_range'][0],min(r['evidence'][0] for r in window))
                self._active['evidence_time_range'][1] = max(self._active['evidence_time_range'][1], max(r['evidence'][1] for r in window))
                self._active['score_sum'] += p
                self._active['class_scores'] += mean_prob
                self._active['count'] += 1
                self._active['motion_run'] = center['motion_run']
                self._active['soft_blank'] = self._active['soft_blank'] or soft_blank
                events.append(self._event('partial', available, 'soft_blank' if soft_blank else 'vote',
                                          candidates=self._candidates(mean_prob), soft_blank=soft_blank))
        return events

    def _candidates(self, mean_prob):
        result = []
        for raw in np.argsort(-mean_prob):
            index = int(raw)
            if index == 0:
                continue
            result.append(dict(gloss=self.vocabulary[index], probability=float(mean_prob[index])))
            if len(result) >= self.top_k:
                break
        return result

    def _event(self, status, available, reason, *, candidates=None, soft_blank=False):
        a = self._active
        if status == 'final':
            candidates = self._candidates(a['class_scores'] / a['count'])
        return {k: a[k].copy() if isinstance(a[k], list) else a[k] for k in ('event_id','token_id','gloss','time_range','evidence_time_range')} | {
            'status': status, 'available_time': available, 'score': a['score_sum'] / a['count'],
            'score_type': 'uncalibrated_mean_ensemble_probability', 'candidates': candidates or [],
            'soft_blank': soft_blank or bool(a.get('soft_blank')),
            'boundary_source': 'sliding_window_anchor_estimate', 'reason': reason,
        }

    def flush(self):
        if self._flushed:
            return []
        events = self._drain(eos=True)
        if self._active is not None:
            events.append(self._event('final', self._last['available'], 'eos'))
            self._active = None
        self._flushed = True
        return events
