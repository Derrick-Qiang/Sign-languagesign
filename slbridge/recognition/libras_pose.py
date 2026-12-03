"""Mask-aware posture and motion features for isolated Libras clips."""

import numpy as np


_UPPER_BODY = (0, 11, 12, 13, 14, 15, 16, 23, 24)
_HAND_ROOTS = (33, 54)
_HAND_ANCHORS = (0, 4, 5, 8, 9, 12, 13, 16, 17, 20)
_TIME_STEPS = 12


def pose_descriptor(values: np.ndarray, mask: np.ndarray, *, active: bool) -> np.ndarray:
    """Summarize shoulder-relative movement and palm-relative hand shape.

    Inputs are the equally spaced planar landmarks and observation mask returned
    by the RGB landmark pipeline. The active span runs from the first to the last
    usable hand observation. Holes inside that span remain unobserved.
    """
    if values.ndim != 2 or values.shape[1] != 225 or mask.shape != values.shape or len(values) < 2:
        raise ValueError("Expected matching (frames, 225) values and mask")
    points = values.reshape(-1, 75, 3)[..., :2]
    observed = mask.reshape(-1, 75, 3)[..., :2].all(axis=-1) & np.isfinite(points).all(axis=-1)
    points = np.where(observed[..., None], points, 0.0)
    hands = [(observed[:, index] & (observed[:, index:index + 21].sum(axis=1) >= 12))
             for index in _HAND_ROOTS]
    active_frames = np.flatnonzero(hands[0] | hands[1])
    span = slice(active_frames[0], active_frames[-1] + 1) if active and len(active_frames) >= 2 else slice(None)

    positions = [points[:, _UPPER_BODY]]
    visibility = [observed[:, _UPPER_BODY]]
    for root, usable in zip(_HAND_ROOTS, hands):
        hand_indices = root + np.asarray(_HAND_ANCHORS)
        hand = points[:, hand_indices]
        wrist = hand[:, :1]
        present = observed[:, hand_indices] & usable[:, None]
        palm_size = np.linalg.norm(points[:, root + 9] - wrist[:, 0], axis=-1)
        valid_palm = observed[:, root + 9] & (palm_size >= 0.025)
        relative = (hand[:, 1:] - wrist) / np.maximum(palm_size[:, None, None], 0.025)
        positions.extend((hand, np.clip(relative, -4.0, 4.0)))
        visibility.extend((present, present[:, 1:] & valid_palm[:, None]))

    coordinates = np.concatenate(positions, axis=1)[span]
    visible = np.concatenate(visibility, axis=1)[span]
    indices = np.rint(np.linspace(0, len(coordinates) - 1, _TIME_STEPS)).astype(int)
    sampled = np.where(visible[indices, :, None], coordinates[indices], 0.0)
    consecutive = visible[indices[1:]] & visible[indices[:-1]]
    movement = np.where(consecutive[..., None], np.diff(sampled, axis=0), 0.0)
    count = np.maximum(visible.sum(axis=0), 1)[:, None]
    center = np.where(visible[..., None], coordinates, 0.0).sum(axis=0) / count
    spread = np.sqrt(np.where(visible[..., None], (coordinates - center) ** 2, 0.0).sum(axis=0) / count)
    return np.concatenate((sampled.ravel(), movement.ravel(), center.ravel(), spread.ravel(),
                           0.25 * visible[indices].ravel())).astype(np.float32)
