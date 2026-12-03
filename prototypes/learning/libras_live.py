"""Local rolling and practice clip adapters for the Libras classifiers."""

import argparse
import asyncio
import base64
from contextlib import asynccontextmanager, suppress
from io import BytesIO
import json
import logging
import os
from pathlib import Path
import sys
from time import perf_counter

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from prototypes.learning.paths import DEFAULT_PROJECT_ROOT, LearningPaths
from prototypes.learning.practice_media import PracticeVideoError, decode_practice_video, practice_video

MODEL_ID = 'libras-rf-pilot-20261009'
CANDIDATE_ID = 'libras-pose-ridge-candidate-20261202'
SLRT_MODEL_ID = 'libras-slrt-eqt44-20261203'
CANDIDATE_ENV = 'SIGNBRIDGE_PREVIEW_LIBRAS_CANDIDATE'
MAX_PAYLOAD = 3 * 1024 * 1024
MAX_FRAME = 144 * 1024
STARTUP_TIMEOUT = 15
WINDOW_TIMEOUT = 8
PRACTICE_TIMEOUT = 30
LOGGER = logging.getLogger(__name__)


def _result(status, *, model_id=MODEL_ID, **data):
    return {'status': status, 'model_id': model_id, **data}


class _Classifier:
    def __init__(self, paths):
        self.repo = paths.project_root
        self.bundle = paths.libras_bundle
        self.python = paths.libras_python
        candidate = os.environ.get(CANDIDATE_ENV)
        self.candidate = Path(candidate).absolute() if candidate else None
        self.model_id = CANDIDATE_ID if self.candidate is not None else MODEL_ID
        self.lock = asyncio.Lock()
        self.child = None
        self.labels = []

    def result(self, status, **data):
        return _result(status, model_id=self.model_id, **data)

    async def close(self):
        child, self.child = self.child, None
        self.labels = []
        if child is not None and child.returncode is None:
            with suppress(ProcessLookupError):
                child.terminate()
            try:
                await asyncio.wait_for(child.wait(), timeout=2)
            except TimeoutError:
                with suppress(ProcessLookupError):
                    child.kill()
                await child.wait()

    async def _start(self):
        if self.child is not None and self.child.returncode is None:
            return
        args = [str(self.python), str(Path(__file__).resolve()), '--worker', str(self.bundle),
                '--project-root', str(self.repo)]
        if self.candidate is not None:
            args.extend(['--candidate', str(self.candidate)])
        self.child = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            limit=256 * 1024,
        )
        ready = json.loads(await self.child.stdout.readline())
        if ready.get('status') != 'ready' or ready.get('model_id') != self.model_id:
            raise ValueError('Unexpected Libras worker')
        self.labels = ready['labels']

    async def _exchange(self, payload):
        child = self.child
        child.stdin.write(payload + b'\n')
        await child.stdin.drain()
        return json.loads(await child.stdout.readline())

    async def classify(self, payload, *, timeout=WINDOW_TIMEOUT):
        if self.lock.locked():
            return self.result('busy')
        async with self.lock:
            try:
                await asyncio.wait_for(self._start(), timeout=STARTUP_TIMEOUT)
                if payload is not None:
                    return await asyncio.wait_for(self._exchange(payload), timeout=timeout)
                return self.result('ready', labels=self.labels)
            except (OSError, ValueError, TimeoutError):
                await self.close()
                reason = 'candidate_worker_unavailable' if self.candidate is not None else 'local_worker_unavailable'
                return self.result('unavailable', reason=reason)
            except asyncio.CancelledError:
                await self.close()
                raise


def _comparison_entry(result):
    return {key: result[key] for key in ('status', 'model_id', 'words', 'candidates', 'score_type', 'reason',
                                         'timings_ms', 'elapsed_ms') if key in result}


def make_libras_live_router(root=None, *, paths=None, enable_slrt=False, slrt_factory=None):
    """Mount Libras endpoints using explicit paths or the legacy preview directory."""
    from fastapi import APIRouter, Request
    from fastapi.responses import JSONResponse
    from starlette.concurrency import run_in_threadpool

    if paths is None:
        # The legacy argument names docs/product-prototype/SignBridge_Bilingual_Preview.
        repo = Path(root).absolute().parents[2] if root is not None else DEFAULT_PROJECT_ROOT
        paths = LearningPaths(project_root=repo)
    classifier = _Classifier(paths)
    compare_slrt = enable_slrt and classifier.candidate is None and paths.libras_slrt_bundle.is_dir()
    slrt_lock = asyncio.Lock()
    slrt = None

    def predict_slrt(path):
        nonlocal slrt
        if slrt is None:
            if slrt_factory is None:
                from prototypes.learning.libras_slrt import LibrasSlrt
                slrt = LibrasSlrt(paths)
            else:
                slrt = slrt_factory(paths)
        return slrt.predict_video(path)

    async def classify_slrt(path):
        if slrt_lock.locked():
            return _result('busy', model_id=SLRT_MODEL_ID)
        async with slrt_lock:
            started = perf_counter()
            try:
                result = await run_in_threadpool(predict_slrt, path)
            except PracticeVideoError as error:
                result = _result('invalid', model_id=SLRT_MODEL_ID, reason=str(error))
            except Exception:
                LOGGER.exception('Local Libras SLRT clip recognition failed')
                result = _result('unavailable', model_id=SLRT_MODEL_ID, reason='local_slrt_unavailable')
            return {**result, 'elapsed_ms': round((perf_counter() - started) * 1000, 1)}

    async def classify_rf(payload):
        started = perf_counter()
        result = await classifier.classify(payload, timeout=PRACTICE_TIMEOUT)
        return {**result, 'elapsed_ms': round((perf_counter() - started) * 1000, 1)}

    @asynccontextmanager
    async def lifespan(_app):
        try:
            yield
        finally:
            await classifier.close()
            close_slrt = getattr(slrt, 'close', None)
            if close_slrt is not None:
                await run_in_threadpool(close_slrt)

    router = APIRouter(lifespan=lifespan)

    @router.get('/local/libras-live')
    async def status():
        result = await classifier.classify(None)
        return JSONResponse({**result, 'available': bool(classifier.labels),
                             'labels': classifier.labels, 'label_count': len(classifier.labels)},
                            headers={'Cache-Control': 'no-store'})

    @router.post('/local/libras-live/windows')
    async def window(request: Request):
        if request.headers.get('content-type', '').split(';')[0] != 'application/json':
            return JSONResponse(classifier.result('invalid', reason='expected_json'), status_code=415)
        chunks = bytearray()
        async for chunk in request.stream():
            if len(chunks) + len(chunk) > MAX_PAYLOAD:
                return JSONResponse(classifier.result('invalid', reason='window_too_large'), status_code=413)
            chunks.extend(chunk)
        try:
            value = json.loads(chunks)
            frames, fps = value['frames'], value['fps']
            if (not isinstance(frames, list) or not 16 <= len(frames) <= 48
                    or any(not isinstance(frame, str) or not 1 <= len(frame) <= MAX_FRAME or not frame.isascii()
                           for frame in frames)
                    or type(fps) not in (int, float) or not 5 <= fps <= 30):
                raise ValueError('Invalid window')
        except (KeyError, TypeError, ValueError):
            return JSONResponse(classifier.result('invalid', reason='invalid_window'), status_code=422)
        payload = json.dumps({'frames': frames, 'fps': fps}, separators=(',', ':')).encode()
        result = await classifier.classify(payload)
        return JSONResponse(result, status_code=422 if result['status'] == 'invalid' else 200,
                            headers={'Cache-Control': 'no-store'})

    @router.post('/local/practice/libras')
    async def practice(request: Request, landmarks_only: bool = False):
        async with practice_video(request) as path:
            payload = json.dumps({'video': str(path), 'landmarks_only': landmarks_only}).encode()
            if compare_slrt and not landmarks_only:
                alternate, baseline = await asyncio.gather(classify_slrt(path), classify_rf(payload))
                result = alternate if alternate['status'] in {'recognized', 'no_candidate'} else baseline
                result = {**result, 'model_comparison': {'slrt': _comparison_entry(alternate),
                                                         'random_forest': _comparison_entry(baseline)}}
            else:
                result = await classifier.classify(payload, timeout=PRACTICE_TIMEOUT)
        status = {'invalid': 422, 'busy': 503, 'unavailable': 503}.get(result['status'], 200)
        return JSONResponse(result, status_code=status, headers={'Cache-Control': 'no-store'})

    return router


def _decode_frames(frames):
    import cv2
    import numpy as np
    from PIL import Image

    images = []
    for encoded in frames:
        jpeg = base64.b64decode(encoded.removeprefix('data:image/jpeg;base64,'), validate=True)
        with Image.open(BytesIO(jpeg), formats=['JPEG']) as header:
            if min(header.size) < 16 or max(header.size) > 640:
                raise ValueError('Invalid frame dimensions')
        image = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
        if image is None or (images and images[0].shape != image.shape):
            raise ValueError('Invalid frame')
        images.append(image)
    return images


def _candidate_predictor(work, bundle):
    import numpy as np

    from experiments.libras_compare import KERNELS, POSE_FEATURES, load_candidate, score_samples
    from slbridge.features import prepare_array

    record, model = load_candidate(work, bundle)
    configuration = record['configuration']
    if configuration['kernel'] not in KERNELS or configuration['feature'] not in POSE_FEATURES:
        raise ValueError('Unexpected Libras candidate configuration')
    classes = record['class_order']
    spec = bundle.manifest.input_spec

    def score(sample):
        scores = score_samples(model, [sample], configuration)
        if scores.shape != (1, len(classes)) or not np.isfinite(scores).all():
            raise ValueError('Invalid Libras candidate scores')
        return scores[0]

    # Prove the frozen arrays can score the saved input shape before advertising readiness.
    sample = prepare_array(np.zeros((spec.target_frames, spec.width), dtype=np.float32), spec,
                           timestamps=np.arange(spec.target_frames, dtype=np.float64))
    score(sample)

    def predict(prepared):
        scores = score(prepared)
        index = scores.argmax()
        label = classes[index]
        return _result('recognized', model_id=CANDIDATE_ID, label_id=label,
                       text=bundle.labels[label]['pt-BR'], score=float(scores[index]),
                       score_type='uncalibrated_ridge_score')

    return predict


def _baseline_prediction(recognizer, prepared):
    result = recognizer.recognize_prepared(prepared)
    prediction = result.prediction
    if prediction is None:
        return _result('uncertain', reason=result.reason or 'model_rejected')
    return _result('recognized', label_id=prediction.label_id,
                   text=prediction.display_text['pt-BR'], score=prediction.score,
                   score_type=result.score_type)


def _pose_frame(time, landmarks, model_values):
    points = [None] * 75
    valid = model_values.reshape(75, 3)[:, 0] != -999
    for name, offset in (('pose', 0), ('left_hand', 33), ('right_hand', 54)):
        group = getattr(landmarks, f'{name}_landmarks', None)
        if group is None:
            continue
        for index, point in enumerate(group.landmark, offset):
            if valid[index]:
                # Holistic only exposes per-point visibility for the body.
                score = round(point.visibility, 4) if name == 'pose' else None
                points[index] = [round(point.x, 5), round(point.y, 5), score]
    return {'time': round(time, 5), 'points': points}


def _practice_prediction(value, spec, predict, model_id, source):
    from slbridge.features import InputRejected
    from slbridge.live import prepare_clip
    from slbridge.sources import CapturedClip, FramePacket

    config = spec.extractor['config']
    try:
        images, times, source_count = decode_practice_video(
            value['video'], sample_count=config['frames'], max_width=config['max_width'])
    except PracticeVideoError as error:
        return _result('invalid', model_id=model_id, reason=str(error))

    frames = tuple(FramePacket(image, float(time), i, source) for i, (image, time) in enumerate(zip(images, times)))
    pose_frames = []

    def observe(time, landmarks, model_values):
        pose_frames.append(_pose_frame(time, landmarks, model_values))

    try:
        prepared = prepare_clip(CapturedClip(frames, source), spec, on_landmarks=observe)
    except InputRejected as error:
        prediction = _result('uncertain', model_id=model_id, reason=error.reason)
        quality = error.quality
    else:
        quality = prepared.quality
        prediction = {} if value['landmarks_only'] else predict(prepared)

    if value['landmarks_only']:
        status, words = 'unsupported', []
    elif prediction['status'] == 'recognized':
        status = 'recognized'
        words = [{key: prediction[key] for key in ('label_id', 'text', 'score')}]
    else:
        status, words = 'no_candidate', []
    return _result(status, model_id=model_id, words=words,
                   reason=prediction.get('reason'), score_type=prediction.get('score_type'),
                   quality={**quality, 'source_frames': source_count},
                   pose={'layout': 'mediapipe-holistic-75', 'frames': pose_frames})


def _work(model, candidate=None, *, project_root):
    sys.path.insert(0, str(project_root))
    from slbridge.features import InputRejected
    from slbridge.inference import Recognizer
    from slbridge.live import prepare_clip
    from slbridge.sources import CapturedClip, FramePacket

    recognizer = Recognizer.load(model)
    try:
        if recognizer.bundle.manifest.run_id != MODEL_ID or recognizer.bundle.manifest.sign_language != 'libras':
            raise ValueError('Unexpected Libras model')
        if candidate is not None:
            model_id = CANDIDATE_ID
            predict = _candidate_predictor(candidate, recognizer.bundle)
        else:
            model_id = MODEL_ID
            recognizer.warmup()
            predict = lambda prepared: _baseline_prediction(recognizer, prepared)
        spec = recognizer.bundle.manifest.input_spec
        labels = [{'id': identifier, 'referenceId': int(identifier.split(':')[1]), 'text': texts['pt-BR']}
                  for identifier, texts in recognizer.bundle.labels.items()]
        print(json.dumps(_result('ready', model_id=model_id, labels=labels)), flush=True)
        source = 'local:libras-practice'
        for line in sys.stdin.buffer:
            value = json.loads(line)
            if 'video' in value:
                reply = _practice_prediction(value, spec, predict, model_id, source)
                print(json.dumps(reply), flush=True)
                continue
            try:
                images = _decode_frames(value['frames'])
            except (OSError, ValueError):
                print(json.dumps(_result('invalid', model_id=model_id, reason='invalid_jpeg')), flush=True)
                continue
            frames = tuple(FramePacket(image, i / value['fps'], i, source) for i, image in enumerate(images))
            try:
                prepared = prepare_clip(CapturedClip(frames, source), spec)
            except InputRejected as error:
                reply = _result('uncertain', model_id=model_id, reason=error.reason)
            else:
                reply = predict(prepared)
            print(json.dumps(reply), flush=True)
    finally:
        recognizer.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', type=Path, required=True, metavar='MODEL')
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--project-root', type=Path, default=DEFAULT_PROJECT_ROOT)
    args = parser.parse_args(argv)
    repo = args.project_root.resolve()
    candidate = args.candidate.absolute() if args.candidate is not None else None
    _work(args.worker.absolute(), candidate, project_root=repo)


if __name__ == '__main__':
    main()
