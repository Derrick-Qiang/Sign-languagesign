import numpy as np
import pytest

from slbridge.slrt.framing import cover_square


def test_cover_square_center_crops_widescreen_without_stretching():
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    frame[:, 710:730] = 255
    output = cover_square(frame, size=512)
    assert output.shape == (512, 512, 3)
    column_means = output[..., 0].mean(axis=0)
    positions = np.arange(column_means.size)
    center = float((column_means * positions).sum() / column_means.sum())
    cover_position = round((720 - 420) * 512 / 1080)
    stretch_position = round(720 * 512 / 1920)
    assert abs(center - cover_position) <= 2
    assert abs(center - stretch_position) > 20


def test_cover_square_portrait_crops_top_and_bottom():
    frame = np.zeros((700, 500, 3), dtype=np.uint8)
    frame[:20] = 255
    frame[-20:] = 255
    output = cover_square(frame, size=500)
    assert output.shape == (500, 500, 3)
    assert int(output[0].max()) == 0
    assert int(output[-1].max()) == 0


def test_cover_square_keeps_square_input_pixels():
    frame = np.random.default_rng(0).integers(0, 255, (64, 64, 3), dtype=np.uint8)
    output = cover_square(frame, size=64)
    assert np.array_equal(output, frame)


def test_cover_square_rejects_non_bgr_input():
    with pytest.raises(ValueError):
        cover_square(np.zeros((10, 10), dtype=np.uint8))
    with pytest.raises(ValueError):
        cover_square(np.zeros((10, 10, 3), dtype=np.float32))


def test_cover_square_rejects_non_positive_size():
    with pytest.raises(ValueError):
        cover_square(np.zeros((10, 10, 3), dtype=np.uint8), size=0)