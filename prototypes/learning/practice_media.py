"""Bound and decode a short video from the practice recorder or file picker."""

from contextlib import asynccontextmanager
import math
from pathlib import Path
from tempfile import TemporaryDirectory


MAX_VIDEO_BYTES = 32 * 1024 * 1024
MAX_VIDEO_SECONDS = 15
MAX_DECODED_FRAMES = 1800
MAX_SOURCE_SIDE = 4096
VIDEO_SUFFIXES = {
    'video/mp4': '.mp4',
    'video/webm': '.webm',
    'video/quicktime': '.mov',
    'video/x-matroska': '.mkv',
    'video/x-msvideo': '.avi',
}


class PracticeVideoError(ValueError):
    """The uploaded clip could not be decoded within practice limits."""


@asynccontextmanager
async def practice_video(request):
    from fastapi import HTTPException

    content_type = request.headers.get('content-type', '').partition(';')[0].strip().lower()
    suffix = VIDEO_SUFFIXES.get(content_type)
    if suffix is None:
        raise HTTPException(415, 'unsupported_video_type')
    with TemporaryDirectory(prefix='signbridge-practice-') as directory:
        path = Path(directory) / f'clip{suffix}'
        size = 0
        with path.open('wb') as video:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_VIDEO_BYTES:
                    raise HTTPException(413, 'video_too_large')
                video.write(chunk)
        if not size:
            raise HTTPException(422, 'empty_video')
        yield path


def _video_times(path):
    import cv2
    import numpy as np

    capture = cv2.VideoCapture(str(path))
    timestamps = []
    try:
        if not capture.isOpened():
            raise PracticeVideoError('invalid_video')
        if max(capture.get(cv2.CAP_PROP_FRAME_WIDTH), capture.get(cv2.CAP_PROP_FRAME_HEIGHT)) > MAX_SOURCE_SIDE:
            raise PracticeVideoError('video_dimensions_too_large')
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        while capture.grab():
            timestamp = float(capture.get(cv2.CAP_PROP_POS_MSEC)) / 1000
            timestamps.append(timestamp)
            if len(timestamps) > MAX_DECODED_FRAMES or timestamp - timestamps[0] > MAX_VIDEO_SECONDS:
                raise PracticeVideoError('video_too_long')
    except cv2.error as error:
        raise PracticeVideoError('invalid_video') from error
    finally:
        capture.release()
    if len(timestamps) < 2:
        raise PracticeVideoError('insufficient_video_frames')
    times = np.asarray(timestamps, dtype=np.float64)
    if np.isfinite(times).all() and times[0] >= 0 and (np.diff(times) > 0).all():
        times -= times[0]
    elif math.isfinite(fps) and 1 <= fps <= 120:
        times = np.arange(len(times), dtype=np.float64) / fps
    else:
        raise PracticeVideoError('invalid_video_timestamps')
    if times[-1] > MAX_VIDEO_SECONDS:
        raise PracticeVideoError('video_too_long')
    return times


def decode_practice_video(path, *, sample_count=None, sample_fps=None, max_width=640, max_height=None):
    """Return sampled BGR frames, video-relative seconds and decoded frame count.

    MediaRecorder WebM can report an estimated frame count or FPS. Select from
    actual decoded frames and prefer presentation timestamps for replay alignment.
    A second pass retains only selected images in memory.
    """
    import cv2
    import numpy as np

    times = _video_times(path)
    if sample_count is not None:
        selected = np.rint(np.linspace(0, len(times) - 1, min(sample_count, len(times)))).astype(int)
    elif sample_fps is not None:
        grid = np.arange(0, times[-1] + 1e-9, 1 / sample_fps)
        selected = np.unique(np.searchsorted(times, grid).clip(max=len(times) - 1))
        if len(selected) < 2:
            selected = np.asarray([0, len(times) - 1])
    else:
        selected = np.arange(len(times))
    requested = set(selected.tolist())
    capture = cv2.VideoCapture(str(path))
    frames = []
    try:
        for index in range(int(selected[-1]) + 1):
            if not capture.grab():
                raise PracticeVideoError('incomplete_video')
            if index not in requested:
                continue
            ok, image = capture.retrieve()
            if not ok or image is None or image.ndim != 3 or image.shape[2] != 3:
                raise PracticeVideoError('invalid_video_frame')
            height, width = image.shape[:2]
            if max(width, height) > MAX_SOURCE_SIDE:
                raise PracticeVideoError('video_dimensions_too_large')
            scale = min(1, max_width / width, max_height / height if max_height is not None else 1)
            if scale < 1:
                size = max(1, round(width * scale)), max(1, round(height * scale))
                image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
            if frames and frames[0].shape != image.shape:
                raise PracticeVideoError('inconsistent_video_dimensions')
            frames.append(image)
    except cv2.error as error:
        raise PracticeVideoError('invalid_video_frame') from error
    finally:
        capture.release()
    return frames, times[selected], len(times)
