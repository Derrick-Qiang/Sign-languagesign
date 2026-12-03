"""Analyse the recorded lesson clip with the warmed CSL realtime engine."""

import asyncio
import logging
from threading import Event
import time

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from prototypes.learning.practice_media import (
    MAX_VIDEO_SECONDS, PracticeVideoError, decode_practice_video, practice_video,
)
from slbridge.capture.sources import FramePacket
from slbridge.realtime.protocol import DecodedFrame
from slbridge.recognition.runtime import RuntimeBusy
from slbridge.slrt.preprocess import REFERENCE_SIZE, select_keypoints


SAMPLE_FPS = 12
ANALYSIS_TIMEOUT = 70
LOGGER = logging.getLogger(__name__)


class ClipCancelled(Exception):
    pass


def analyze_csl_clip(service, frames, times, *, cancelled=None):
    import cv2
    import numpy as np

    if cancelled is not None and cancelled.is_set():
        raise ClipCancelled
    source_height, source_width = frames[0].shape[:2]
    scale = REFERENCE_SIZE / max(source_height, source_width)
    width, height = max(1, round(source_width * scale)), max(1, round(source_height * scale))
    left, top = (REFERENCE_SIZE - width) // 2, (REFERENCE_SIZE - height) // 2
    pose_frames = []

    def save_pose(packet, keypoints):
        points = None
        if keypoints is not None:
            selected = select_keypoints(keypoints[None])[0].astype(np.float64)
            selected[:, 0] = (selected[:, 0] - left) / width
            selected[:, 1] = (selected[:, 1] - top) / height
            points = selected.round(6).tolist()
        pose_frames.append({'time': round(packet.timestamp, 6), 'points': points})

    words = []
    model_id = None
    summary = None
    finished = False
    interrupted = False

    def collect_events():
        nonlocal model_id, summary, finished, interrupted
        if cancelled is not None and cancelled.is_set():
            raise ClipCancelled
        for event in session.poll():
            kind = event['type']
            if kind == 'ready':
                model_id = event['capabilities']['slrt_model_id']
            elif kind == 'word_segment':
                interrupted = interrupted or event.get('interrupted') is True
                for word in event['word_evidence']:
                    start, end = word['time_range']
                    words.append(dict(text=word['gloss'], start=start, end=end, score=word['score'],
                                      candidates=[dict(text=row['gloss'], score=row['probability'])
                                                  for row in word['candidates']]))
            elif kind == 'summary':
                summary = event
            elif kind == 'finished':
                finished = True
            elif kind in ('error', 'stopped'):
                detail = event.get('error_type') or event.get('code') or event.get('reason')
                raise RuntimeError(f'CSL clip session ended ({detail})')
        if time.monotonic() >= deadline and not finished:
            raise TimeoutError('CSL clip analysis timed out')

    session = service.create_practice_session(fps=SAMPLE_FPS, max_seconds=MAX_VIDEO_SECONDS, pose_sink=save_pose)
    deadline = time.monotonic() + ANALYSIS_TIMEOUT
    try:
        session.start()
        for index, (image, stamp) in enumerate(zip(frames, times, strict=True)):
            # At most one queued input keeps every selected frame in source order.
            # Realtime's lossy policy is reserved for live capture.
            while session.pending_frames and session.is_running:
                collect_events()
                session.join(.005)
            collect_events()
            square = np.zeros((REFERENCE_SIZE, REFERENCE_SIZE, 3), dtype=np.uint8)
            square[top:top + height, left:left + width] = cv2.resize(image, (width, height))
            stamp = float(stamp)
            packet = FramePacket(square, stamp, index, session.session_id)
            if not session.submit(DecodedFrame(packet, stamp * 1000)):
                raise RuntimeError('CSL clip session stopped accepting frames')
        session.finish()
        while not session.join(.01):
            collect_events()
        collect_events()
        if not finished or summary is None or len(pose_frames) != len(frames):
            raise RuntimeError('CSL clip analysis did not process every selected frame')
    finally:
        if session.is_running:
            session.cancel('practice_ended')

    return dict(status='recognized' if words else 'no_candidate', model_id=model_id, words=words,
                interrupted=interrupted,
                score_type='uncalibrated_mean_ensemble_probability',
                frames_analyzed=summary['frames_processed'], windows_analyzed=summary['windows_processed'],
                pose=dict(layout='coco-wholebody-slrt-63', frames=pose_frames))


def make_csl_practice_router(service_getter):
    router = APIRouter()
    clip_lock = asyncio.Lock()

    @router.post('/local/practice/csl')
    async def recognize_clip(request: Request):
        service = service_getter()
        status = service.status() if service is not None else {}
        if not status.get('ready'):
            raise HTTPException(503, 'CSL recognition is unavailable')
        if clip_lock.locked() or status.get('busy'):
            raise HTTPException(409, 'CSL recognition is busy')
        async with clip_lock:
            async with practice_video(request) as path:
                cancelled = Event()

                async def watch_disconnect():
                    while (await request.receive())['type'] != 'http.disconnect':
                        pass
                    cancelled.set()

                watcher = asyncio.create_task(watch_disconnect())
                try:
                    frames, times, _ = await run_in_threadpool(
                        decode_practice_video, path, sample_fps=SAMPLE_FPS,
                        max_width=REFERENCE_SIZE, max_height=REFERENCE_SIZE)
                    return await run_in_threadpool(analyze_csl_clip, service, frames, times, cancelled=cancelled)
                except ClipCancelled:
                    raise HTTPException(499, 'Practice video request was cancelled')
                except PracticeVideoError as error:
                    raise HTTPException(422, str(error)) from error
                except RuntimeBusy as error:
                    raise HTTPException(409, 'CSL recognition is busy') from error
                except TimeoutError as error:
                    raise HTTPException(504, 'CSL recognition timed out') from error
                except RuntimeError as error:
                    LOGGER.exception('Local CSL clip analysis failed')
                    raise HTTPException(503, 'CSL recognition could not finish') from error
                finally:
                    cancelled.set()
                    watcher.cancel()
                    await asyncio.gather(watcher, return_exceptions=True)

    return router
