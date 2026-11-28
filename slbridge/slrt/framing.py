"""Diagnostic framing transforms; not part of the production inference path."""
from __future__ import annotations

import numpy as np


def cover_square(frame, *, size=512):
    """Center-crop to a square, then resize, preserving aspect ratio.

    The production ``canonical_frame`` stretches any input directly to
    320x320, which compresses 16:9 sources horizontally.  This helper mirrors
    the browser cover crop used by the live path so the two geometries can be
    compared with a single changed variable.
    """
    x = np.asarray(frame)
    if x.dtype != np.uint8 or x.ndim != 3 or x.shape[2] != 3 or min(x.shape[:2]) < 1:
        raise ValueError('cover_square requires a nonempty uint8 BGR image')
    if type(size) is not int or size < 1:
        raise ValueError('size must be a positive integer')
    height, width = x.shape[:2]
    side = min(height, width)
    top = (height - side) // 2
    left = (width - side) // 2
    crop = x[top:top + side, left:left + side]
    if side != size:
        from PIL import Image
        rgb = Image.fromarray(crop[..., ::-1]).resize((size, size), Image.Resampling.BILINEAR)
        crop = np.asarray(rgb)[..., ::-1]
    return np.ascontiguousarray(crop)