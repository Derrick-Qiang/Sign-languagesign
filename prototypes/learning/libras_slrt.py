"""Local FP32 replay of the frozen Libras-EQT-UECE 44-class dual-stream head."""

from pathlib import Path
from threading import Lock
from time import perf_counter

import numpy as np

from slbridge.slrt.assets import CHECKPOINT_SHA256, SLRTConfig, SLRTResourceError, require_file
from slbridge.slrt.preprocess import CANONICAL_SIZE, REFERENCE_SIZE, canonical_frame, prepare_inputs, select_keypoints

from .practice_media import MAX_SOURCE_SIDE, PracticeVideoError, _video_times


MODEL_ID = 'libras-slrt-eqt44-20261203'
POSE_LAYOUT = 'coco-wholebody-slrt-63'
SCORE_TYPE = 'uncalibrated_softmax_probability'
FRAME_COUNT = 16
HEAD_PATH = 'artifacts/experiments/libras-slrt44-20261203/dual/head.pt'
HEAD_SHA256 = '7ccc49f9d203af951ca48885c06093a850d3b09acddc8db0903f8be682ee55c6'
POSE_DIGESTS = {
    'rtmw-dw-l-m_simcc-cocktail14_270e-256x192_20231122.onnx': '68db326c5c6f3273456f803eae0faf5440478369f2c3ee67258d2f36512e8d76',
    'yolox_tiny_8xb8-300e_humanart-6f3252f9.onnx': 'ceb11c07298f95c50d7c5abeb906d03340c85f23aa79e3e66966e7fb6c307250',
}


def _sample_indices(source_count):
    if source_count < FRAME_COUNT:
        raise PracticeVideoError('insufficient_video_frames')
    # Floor the centers of 16 equal bins over actual decoded frame indices.
    return ((2 * np.arange(FRAME_COUNT) + 1) * source_count) // (2 * FRAME_COUNT)


def _decode_video(path):
    import cv2

    # MediaRecorder WebM does not reliably provide CAP_PROP_FRAME_COUNT.
    times = _video_times(path)
    selected = _sample_indices(len(times))
    requested = set(selected.tolist())
    capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    frames = []
    source_shape = None
    try:
        for index in range(int(selected[-1]) + 1):
            if not capture.grab():
                raise PracticeVideoError('incomplete_video')
            if index not in requested:
                continue
            ok, image = capture.retrieve()
            if not ok or image is None or image.ndim != 3 or image.shape[2] != 3:
                raise PracticeVideoError('invalid_video_frame')
            if max(image.shape[:2]) > MAX_SOURCE_SIDE:
                raise PracticeVideoError('video_dimensions_too_large')
            if source_shape is not None and image.shape != source_shape:
                raise PracticeVideoError('inconsistent_video_dimensions')
            source_shape = image.shape
            frames.append(canonical_frame(image))
    except cv2.error as error:
        raise PracticeVideoError('invalid_video_frame') from error
    finally:
        capture.release()
    return np.stack(frames), times[selected], len(times)


def _extract_pose(pose, frames):
    points = np.zeros((len(frames), 133, 3), dtype=np.float32)
    valid = np.zeros(len(frames), dtype=bool)
    pose.reset_detection()
    for index, frame in enumerate(frames):
        xy, scores = pose.extract(frame)
        if len(xy) != 1:
            pose.reset_detection()
            continue
        score = np.asarray(scores[0], dtype=np.float32)
        xy = np.asarray(xy[0], dtype=np.float32)
        if (xy.shape != (133, 2) or score.shape != (133,)
                or not np.isfinite(xy).all() or not np.isfinite(score).all()
                or score[:11].mean() < .2 or score[91:].mean() < .1):
            pose.reset_detection()
            continue
        points[index, :, :2] = xy * (REFERENCE_SIZE / CANONICAL_SIZE)
        points[index, :, 2] = score.clip(0, 1)
        valid[index] = True
    return points, valid


def _pose_review(points, times):
    frames = []
    for time, frame in zip(times, select_keypoints(points)):
        projected = []
        for x, y, score in frame:
            # RTMPose uses the full stretched image before the feature crop.
            # Dividing by the input extent reverses that stretch on each axis.
            if score > 0 and 0 <= x <= REFERENCE_SIZE and 0 <= y <= REFERENCE_SIZE:
                projected.append([round(float(x) / REFERENCE_SIZE, 5),
                                  round(float(y) / REFERENCE_SIZE, 5), round(float(score), 4)])
            else:
                projected.append(None)
        frames.append({'time': float(time), 'points': projected})
    return {'layout': POSE_LAYOUT, 'sampling': 'uniform-clip', 'frames': frames}


def _validate_head(package):
    import torch

    if not isinstance(package, dict) or package.get('mode') != 'dual':
        raise SLRTResourceError('Expected the archived Libras dual-stream head')
    ids = package.get('class_ids')
    texts = package.get('display_pt')
    if (not isinstance(ids, list) or len(ids) != 44 or not isinstance(texts, dict)
            or any(not isinstance(label, str) or not label.startswith('item:')
                   or not label[5:].isascii() or not label[5:].isdigit()
                   or not isinstance(texts.get(label), str) or not texts[label].strip()
                   for label in ids)
            or len({int(label[5:]) for label in ids}) != 44):
        raise SLRTResourceError('Expected 44 unique archived Libras classes with Portuguese labels')
    for name, shape in {'mean': (2048,), 'scale': (2048,), 'weight': (44, 2048), 'bias': (44,)}.items():
        tensor = package.get(name)
        if (not isinstance(tensor, torch.Tensor) or tensor.shape != shape
                or tensor.dtype != torch.float32 or not torch.isfinite(tensor).all()):
            raise SLRTResourceError(f'Invalid tensor in Libras dual-stream head: {name}')
    if not (package['scale'] > 0).all():
        raise SLRTResourceError('Libras dual-stream head scale must be positive')
    return package


def _rank_candidates(head, features):
    import torch

    standardized = (features - head['mean']) / head['scale']
    logits = torch.nn.functional.linear(standardized, head['weight'], head['bias'])
    if not torch.isfinite(logits).all():
        raise SLRTResourceError('Non-finite Libras dual-stream logits')
    indices = torch.argsort(logits[0], descending=True, stable=True)[:5]
    scores = logits.softmax(dim=-1)[0, indices]
    candidates = []
    for score, index in zip(scores.tolist(), indices.tolist()):
        label = head['class_ids'][index]
        candidates.append({'label_id': label, 'reference_id': int(label[5:]),
                           'text': head['display_pt'][label], 'score': score})
    return candidates


class LibrasSlrt:
    """One local frozen CSL-Daily backbone and its isolated Libras clip head."""

    model_id = MODEL_ID

    def __init__(self, paths):
        import torch

        from slbridge.recognition.uni_sign import RtmposeExtractor
        from slbridge.slrt.network import SLRTNetwork

        config = SLRTConfig.from_file(paths.csl_live_manifest)
        head = require_file(paths.libras_slrt_bundle / HEAD_PATH, 'Libras EQT44 head', HEAD_SHA256)
        checkpoint = require_file(config.checkpoint_path, 'Frozen CSL-Daily SLRT checkpoint', CHECKPOINT_SHA256)
        cache = Path(config.rtmpose_cache_dir)
        for filename, digest in POSE_DIGESTS.items():
            require_file(cache / 'hub/checkpoints' / filename, 'Libras EQT44 RTMPose model', digest)

        self._head = _validate_head(torch.load(head, weights_only=True, map_location='cpu'))
        self.labels = [{'id': label, 'referenceId': int(label[5:]), 'text': self._head['display_pt'][label]}
                       for label in self._head['class_ids']]
        network = SLRTNetwork()
        network.load_state_dict(torch.load(checkpoint, weights_only=True, map_location='cpu')['model_state'], strict=True)
        self._backbone = network.recognition_network.visual_backbone_twostream.eval().float().requires_grad_(False)
        self._pose = RtmposeExtractor(mode='lightweight', backend='onnxruntime', device='cpu',
                                     cache_dir=cache, detect_stride=4)
        self._lock = Lock()

    def close(self):
        with self._lock:
            if self._pose is not None:
                self._pose.close()
                self._pose = self._backbone = None

    def predict_video(self, path):
        import torch

        started = perf_counter()
        frames, times, source_count = _decode_video(path)
        timings = {'decode': (perf_counter() - started) * 1000, 'pose': 0., 'backbone': 0., 'head': 0.}
        candidates = []
        with self._lock, torch.inference_mode():
            if self._pose is None:
                raise SLRTResourceError('Libras EQT44 runtime is closed')
            started = perf_counter()
            points, valid = _extract_pose(self._pose, frames)
            timings['pose'] = (perf_counter() - started) * 1000
            if valid.any():
                started = perf_counter()
                rgb, maps = prepare_inputs(frames, points, device='cpu')
                maps[:, :, torch.from_numpy(~valid)] = -1
                rgb_features, pose_features = self._backbone(rgb, maps)
                features = torch.cat([rgb_features, pose_features], dim=-1).float().mean(dim=1)
                timings['backbone'] = (perf_counter() - started) * 1000
                started = perf_counter()
                candidates = _rank_candidates(self._head, features)
                timings['head'] = (perf_counter() - started) * 1000

        return {'status': 'recognized' if candidates else 'no_candidate', 'model_id': MODEL_ID,
                'words': candidates[:1], 'candidates': candidates, 'score_type': SCORE_TYPE,
                'frames_analyzed': len(frames), 'pose': _pose_review(points, times), 'timings_ms': timings,
                'quality': {'source_frames': source_count, 'missing_pose_frames': int((~valid).sum())}}
