"""Prepare a display pose only where the source left hand was outside the image."""

import re

import numpy as np

from slbridge.animation.gesture import _quaternions, _rotvec


LEFT_REST_JOINTS = (16, 18, 20, *range(25, 40))
FADE_FRAMES = 8


def _blend_run(source, neutral, weight):
    # Keep a single interpolation arc through the window. Choosing the shortest
    # arc independently at each key can reverse the turn near 180 degrees.
    source = source.copy()
    for i in range(1, len(source)):
        source[i] *= np.where(np.sum(source[i - 1] * source[i], axis=-1, keepdims=True) < 0, -1, 1)
    target = neutral * np.where(np.sum(source[weight.argmax()] * neutral, axis=-1, keepdims=True) < 0, -1, 1)
    angle = np.arccos(np.clip(np.sum(source * target, axis=-1, keepdims=True), -1, 1))
    t = weight[:, None, None]
    curve = np.sin((1 - t) * angle) * source + np.sin(t * angle) * target
    linear = (1 - t) * source + t * target
    result = np.where(np.abs(np.sin(angle)) > 1e-8, curve, linear)
    length = np.linalg.norm(result, axis=-1, keepdims=True)
    return _rotvec(np.divide(result, length, out=source, where=length > 1e-12))


def build_left_rest_track(clip, windows, neutral_pose):
    """Return sparse SMPL-X source rotations for the renderer's left-side override."""
    frames = clip['frames']
    neutral = np.asarray(neutral_pose, dtype=float)
    if neutral.shape != (len(LEFT_REST_JOINTS), 3) or not np.isfinite(neutral).all():
        raise ValueError('Invalid left-hand visibility rest pose')

    affected = np.zeros(frames, dtype=bool)
    strength = np.ones(frames)
    fade_frames = np.full(frames, FADE_FRAMES)
    items = clip['composition']['items']
    for span in windows:
        start, stop = span['output_frames']
        raw_start, raw_stop = span['raw_frames']
        limit = span.get('strength', 1)
        fade = span.get('fade_frames', FADE_FRAMES)
        if (any(type(v) is not int for v in (start, stop, raw_start, raw_stop)) or
                not 0 <= start < stop <= frames or not 0 <= raw_start < raw_stop or
                stop - start != raw_stop - raw_start or affected[start:stop].any() or
                type(limit) not in (int, float) or not 0 < limit <= 1 or
                type(fade) is not int or fade < 1 or
                not re.fullmatch(r'[0-9a-f]{64}', span['video_sha256']) or
                not any(item['source']['video_file'] == span['video_file'] and
                        item['output_frame_range'][0] <= start < stop <= item['output_frame_range'][1]
                        for item in items)):
            raise ValueError('Unbound or overlapping left-hand visibility window')
        affected[start:stop] = True
        strength[start:stop] = limit
        fade_frames[start:stop] = fade

    if not affected.any():
        raise ValueError('Empty left-hand visibility track')
    full_arm = bool(affected.all())

    # Fade toward any unreviewed key. At the lesson endpoints there is no
    # neighboring gesture into which we need to interpolate.
    hidden = np.flatnonzero(affected)
    visible = np.flatnonzero(~affected)
    weight = np.ones(len(hidden))
    for frame in visible:
        weight = np.minimum(weight, np.abs(hidden - frame) / fade_frames[hidden])
    weight = weight ** 2 * (3 - 2 * weight) * strength[hidden]

    source = np.asarray(clip['poses'], dtype=float)[np.ix_(hidden, LEFT_REST_JOINTS)]
    quaternions = _quaternions(source)
    target = _quaternions(neutral)
    runs = np.split(np.arange(len(hidden)), np.flatnonzero(np.diff(hidden) != 1) + 1)
    blended = np.concatenate([_blend_run(quaternions[run], target, weight[run]) for run in runs])
    if not full_arm:
        # Keep the arm path where the take starts or ends outside a reviewed
        # window. Full arm replacement there can move the wrist by a body width.
        blended[:, :2] = source[:, :2]
    output = [None] * frames
    for frame, strength, row in zip(hidden, weight, blended.round(7).tolist()):
        output[frame] = {'weight': round(float(strength), 7), 'full_arm': full_arm, 'pose': row}
    return output
