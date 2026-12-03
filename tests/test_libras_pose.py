import numpy as np
import pytest

from slbridge.libras_pose import pose_descriptor


def sample():
    values = np.zeros((12, 75, 3), dtype=np.float32)
    mask = np.zeros_like(values, dtype=bool)
    mask[:, [0, 11, 12, 13, 14, 15, 16], :] = True
    for frame in range(3, 9):
        values[frame, 33:54, 0] = np.linspace(0.1, 0.5, 21)
        values[frame, 33:54, 1] = frame * 0.1
        mask[frame, 33:54, :] = True
    return values.reshape(12, 225), mask.reshape(12, 225)


def test_active_descriptor_ignores_idle_padding_and_missing_coordinates():
    values, mask = sample()
    changed = values.copy()
    changed[~mask] = 123.0
    padded = np.pad(changed, ((4, 2), (0, 0)))
    padded_mask = np.pad(mask, ((4, 2), (0, 0)))
    expected = pose_descriptor(values, mask, active=True)
    np.testing.assert_array_equal(pose_descriptor(padded, padded_mask, active=True), expected)
    assert np.isfinite(expected).all()
    assert np.any(expected)
    assert not np.array_equal(pose_descriptor(padded, padded_mask, active=False), expected)


def test_pose_descriptor_retains_temporal_direction_and_handles_no_hands():
    values, mask = sample()
    forward = pose_descriptor(values, mask, active=True)
    backward = pose_descriptor(values[::-1], mask[::-1], active=True)
    assert not np.array_equal(forward, backward)
    no_hands = np.zeros_like(mask)
    assert not pose_descriptor(values, no_hands, active=True).any()
    with pytest.raises(ValueError, match="225"):
        pose_descriptor(values[:, :-1], mask[:, :-1], active=True)
