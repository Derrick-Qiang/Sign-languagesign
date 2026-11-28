"""Optional full-distribution capture for offline SLRT analysis.

The default inference path never constructs this object; production scores and
Gloss output are unchanged whether diagnostics are enabled or not.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np


class WindowDiagnostics:
    """Accumulate per-window ensemble/head scores plus anchor metadata."""

    def __init__(self, vocabulary):
        self.vocabulary = tuple(vocabulary)
        self._window_index = []
        self._anchor_frame = []
        self._anchor_time = []
        self._ensemble = []
        self._constrained = []
        self._heads = []
        self._has_heads = None

    @property
    def windows(self):
        return len(self._ensemble)

    def record(self, *, window_index, anchor_frame, anchor_time, ensemble, constrained, heads=None):
        classes = len(self.vocabulary)
        raw = np.asarray(ensemble, dtype=np.float32)
        used = np.asarray(constrained, dtype=np.float32)
        if raw.shape != (classes,) or used.shape != (classes,):
            raise ValueError('Diagnostic scores must match the vocabulary size')
        if not np.isfinite(raw).all() or not np.isfinite(used).all():
            raise ValueError('Diagnostic scores must be finite')
        if heads is not None:
            head_scores = np.asarray(heads, dtype=np.float32)
            if head_scores.shape != (3, classes):
                raise ValueError('Diagnostic head scores must be 3 x classes')
            if self._has_heads is False:
                raise ValueError('Cannot mix windows with and without head scores')
            self._has_heads = True
            self._heads.append(head_scores)
        elif self._has_heads is True:
            raise ValueError('Cannot mix windows with and without head scores')
        else:
            self._has_heads = False
        self._window_index.append(int(window_index))
        self._anchor_frame.append(int(anchor_frame))
        self._anchor_time.append(float(anchor_time))
        self._ensemble.append(raw)
        self._constrained.append(used)

    def summary(self):
        classes = len(self.vocabulary)
        if not self._ensemble:
            return dict(windows=0, classes=classes, heads=None, raw_blank_windows=None,
                        mean_raw_top_probability=None)
        ensemble = np.stack(self._ensemble)
        return dict(windows=len(self._ensemble), classes=classes, heads=self._has_heads,
                    raw_blank_windows=int((ensemble.argmax(1) == 0).sum()),
                    mean_raw_top_probability=float(ensemble.max(1).mean()))

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        classes = len(self.vocabulary)
        empty = np.empty((0, classes), dtype=np.float32)
        payload = dict(
            schema_version=np.asarray(1, dtype=np.int64),
            score_type=np.asarray('uncalibrated_mean_ensemble_probability'),
            vocabulary_json=np.asarray(json.dumps(list(self.vocabulary), ensure_ascii=False)),
            window_index=np.asarray(self._window_index, dtype=np.int64),
            anchor_frame=np.asarray(self._anchor_frame, dtype=np.int64),
            anchor_time=np.asarray(self._anchor_time, dtype=np.float64),
            ensemble=np.stack(self._ensemble) if self._ensemble else empty,
            constrained=np.stack(self._constrained) if self._constrained else empty,
            summary_json=np.asarray(json.dumps(self.summary(), ensure_ascii=False)),
        )
        if self._has_heads:
            payload['heads'] = np.stack(self._heads)
        tmp = path.with_suffix(path.suffix + '.tmp')
        with tmp.open('wb') as handle:
            np.savez_compressed(handle, **payload)
        tmp.replace(path)
        return dict(path=str(path), **self.summary())


def pose_region_flags(keypoints, *, minimum_confidence=.2):
    """Count visible points that fall outside the model's effective region.

    ``keypoints`` are raw COCO-WholeBody133 x/y/confidence values in the
    512-pixel reference frame, exactly as the SLRT frontends return them.
    """
    from .preprocess import HEATMAP_EFFECTIVE_MARGIN_512, REFERENCE_SIZE, RGB_EFFECTIVE_MARGIN_512

    points = np.asarray(keypoints, dtype=np.float64)
    if points.shape != (133, 3):
        raise ValueError('pose_region_flags requires 133 x 3 keypoints')
    if not np.isfinite(points).all():
        raise ValueError('Keypoints must be finite')
    low = RGB_EFFECTIVE_MARGIN_512
    high = REFERENCE_SIZE - RGB_EFFECTIVE_MARGIN_512
    thin = (points[:, 2] >= minimum_confidence)
    outside = thin & ((points[:, 0] < low) | (points[:, 0] > high) |
                      (points[:, 1] < low) | (points[:, 1] > high))
    hands = np.arange(91, 133)
    face = np.arange(23, 91)
    body = np.arange(0, 23)
    fingertips = np.array([91 + 4, 91 + 8, 91 + 12, 91 + 16, 91 + 20,
                           112 + 4, 112 + 8, 112 + 12, 112 + 16, 112 + 20])
    visible_fingertips = thin[fingertips]
    return dict(
        reference_size=REFERENCE_SIZE,
        rgb_effective_margin_512=float(low),
        heatmap_effective_margin_512=float(HEATMAP_EFFECTIVE_MARGIN_512),
        rgb_effective_region_512=[float(low), float(REFERENCE_SIZE - RGB_EFFECTIVE_MARGIN_512)],
        bodies_visible=int(thin[body].sum()),
        bodies_outside=int(outside[body].sum()),
        hands_visible=int(thin[hands].sum()),
        hands_outside=int(outside[hands].sum()),
        face_visible=int(thin[face].sum()),
        face_outside=int(outside[face].sum()),
        fingertips_visible=int(visible_fingertips.sum()),
        fingertips_outside=int(outside[fingertips].sum()),
        outside_fraction=float(outside.sum() / max(1, int(thin.sum()))),
    )