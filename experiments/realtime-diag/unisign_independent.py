"""Independent Uni-Sign sentence probe: pose resolution x action interval.

Cross-checks four conditions on the same fixed clip without using SLRT words:
  320-pose vs 512-pose  x  whole clip vs automatic utterance segments.
No reference text is passed to the model; it is only scored after inference.

    python experiments/realtime-diag/unisign_independent.py --video data/<clip>.mp4 \
        --output-dir experiments/realtime-diag/runs/<id> --reference-text "你 房子 人 多少"
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
for path in (str(ROOT), str(HERE), str(ROOT / 'scripts')):
    if path not in sys.path:
        sys.path.insert(0, path)

from common import build_manifest, sha256_file, utc_now, write_json  # noqa: E402

DEFAULT_BUNDLE = ROOT / 'models' / 'uni-sign' / 'model_bundle'
DEFAULT_CACHE = ROOT / 'models' / 'uni-sign' / 'rtmlib-cache'


def cover_square(image, size):
    import cv2
    height, width = image.shape[:2]
    side = min(width, height)
    x, y = (width - side) // 2, (height - side) // 2
    return cv2.resize(image[y:y + side, x:x + side], (size, size), interpolation=cv2.INTER_LINEAR)


def decode_video(video, *, limit):
    import cv2
    import numpy as np
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise RuntimeError(f'Cannot decode input video: {video}')
    declared = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = float(capture.get(cv2.CAP_PROP_FPS))
    frames = []
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            if len(frames) >= limit:
                raise ValueError(f'Diagnostic limited to {limit} frames')
            frames.append(frame)
    finally:
        capture.release()
    if not frames:
        raise ValueError('No decoded frames')
    if declared > 0 and declared != len(frames):
        raise ValueError(f'Incomplete video decode: {len(frames)}/{declared} frames')
    return np.stack(frames), fps, declared


def extract_points(extractor, frames, *, scale):
    import numpy as np
    points, scores, rejected = [], [], []
    for frame in frames:
        keypoints, confidence = extractor.extract(frame)
        if len(keypoints) != 1:
            extractor.reset_detection()
            rejected.append(True)
            points.append(np.zeros((133, 2), np.float32))
            scores.append(np.zeros(133, np.float32))
            continue
        rejected.append(False)
        points.append(np.asarray(keypoints[0], np.float32) * scale)
        scores.append(np.asarray(confidence[0], np.float32).clip(0, 1))
    return np.stack(points), np.stack(scores), np.asarray(rejected, dtype=bool)


def auto_segments(points, scores, *, fps, pause_seconds, max_seconds):
    from slbridge.realtime_segment import UtteranceBuffer
    from slbridge.sources import FramePacket
    import numpy as np
    buffer = UtteranceBuffer(fps=fps, pause_seconds=pause_seconds, max_seconds=max_seconds,
                             require_words=False)
    segments = []
    for index in range(len(points)):
        keypoints = np.concatenate([points[index], scores[index][:, None]], axis=-1).astype(np.float32)
        packet = FramePacket(np.zeros((2, 2, 3), np.uint8), index / fps, index, 'unisign-probe')
        segment = buffer.observe(packet, keypoints, has_words=False, word_changed=False, blank=True)
        if segment is not None:
            segments.append(segment)
    final = buffer.take('natural_eof')
    if final is not None:
        segments.append(final)
    return [(segment.samples[0].index, segment.samples[-1].index, segment.reason)
            for segment in segments]


def translate(backend, points, scores, *, width, height, protocol_id):
    from slbridge.runtime_contracts import InferenceRequest
    request = InferenceRequest(request_id=f'probe-{protocol_id}', sign_language='csl',
                               expected_task_type='text')
    started = time.perf_counter()
    text, details = backend.translate_pose_arrays(points, scores, width=width, height=height,
                                                  request=request)
    return text, details, (time.perf_counter() - started) * 1000


def score_reference(reference, text, keywords):
    from evaluate_unisign_cecsl import edit_similarity, normalize_text
    cleaned_reference, cleaned_text = normalize_text(reference), normalize_text(text)
    return dict(reference=reference, prediction=text,
                edit_similarity=edit_similarity(cleaned_reference, cleaned_text),
                keyword_hits={word: (word in cleaned_text) for word in keywords},
                semantic_error='requires_human_review')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--video', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--bundle', type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument('--source-dir', type=Path,
                        default=ROOT / 'models' / 'model-support' / 'uni_sign_source')
    parser.add_argument('--pose-cache', type=Path, default=DEFAULT_CACHE)
    parser.add_argument('--device', choices=('cuda', 'cpu'), default='cuda')
    parser.add_argument('--pose-device', choices=('cuda', 'cpu'), default='cuda')
    parser.add_argument('--modes', default='320,512')
    parser.add_argument('--intervals', default='full,auto')
    parser.add_argument('--reference-text', default=None)
    parser.add_argument('--expect-keywords', default=None)
    parser.add_argument('--pause-seconds', type=float, default=.8)
    parser.add_argument('--max-seconds', type=float, default=20.)
    parser.add_argument('--limit', type=int, default=600)
    parser.add_argument('--physical-gpu', default='0')
    args = parser.parse_args(argv)
    modes = [int(value) for value in args.modes.split(',') if value.strip()]
    intervals = [value.strip() for value in args.intervals.split(',') if value.strip()]
    if any(mode not in (320, 512) for mode in modes):
        parser.error('--modes accepts 320 and 512')
    if any(value not in ('full', 'auto') for value in intervals):
        parser.error('--intervals accepts full and auto')

    os.environ.setdefault('CUDA_VISIBLE_DEVICES', args.physical_gpu)
    os.environ.setdefault('HF_HUB_OFFLINE', '1')
    os.environ.setdefault('TRANSFORMERS_OFFLINE', '1')

    import torch
    import numpy as np
    from slbridge.runtime_options import RuntimeOptions
    from slbridge.slrt.preprocess import canonical_frame
    from slbridge.uni_sign import RtmposeExtractor, UniSignBackend, UniSignConfig

    video = args.video.resolve()
    if not video.is_file():
        raise SystemExit(f'Input video missing: {video}')
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)

    originals, fps, declared = decode_video(video, limit=args.limit)
    frames512 = np.stack([cover_square(frame, 512) for frame in originals])
    frames320 = np.stack([canonical_frame(frame) for frame in frames512])
    del originals

    config = UniSignConfig.from_bundle(args.bundle)
    if not (config.source_dir / 'models.py').is_file():
        source_dir = args.source_dir.resolve()
        if not (source_dir / 'models.py').is_file():
            raise SystemExit(f'Uni-Sign source/models.py missing; pass --source-dir ({source_dir})')
        config = replace(config, source_dir=source_dir)
    backend = UniSignBackend(config, RuntimeOptions(device=args.device))
    manifest = build_manifest(
        experiment_id='B-unisign-independent',
        input_protocol=(f'unisign-pose-only whole-clip vs auto-segment; pose inputs '
                        f'{modes}; detect_stride 1; no SLRT words; reference not in model'),
        config=config, runtime_info=None, frontend_info=None,
        extra=dict(video=str(video), video_sha256=sha256_file(video), decoded_frames=int(len(frames512)),
                   declared_frames=int(declared), fps=fps, pause_seconds=args.pause_seconds,
                   max_seconds=args.max_seconds, source_geometry='center-square-cover',
                   modes=modes, intervals=intervals,
                   reference_used_in_model=False,
                   evaluation_scope='Fixed-clip cross-check only; one clip is not a generalization claim.'))
    write_json(output / 'manifest.json', manifest)

    variants = []
    try:
        backend.load_model()
        manifest['runtime'] = getattr(backend, 'runtime_info', None)
        write_json(output / 'manifest.json', manifest)
        extractors = {}
        for mode in modes:
            extractor = RtmposeExtractor(mode='lightweight', backend='onnxruntime',
                                         device=args.pose_device, cache_dir=args.pose_cache,
                                         detect_stride=1)
            extractor.warmup_live()
            frames = frames512 if mode == 512 else frames320
            points, scores, rejected = extract_points(extractor, frames, scale=512 / mode)
            extractors[mode] = (extractor, points, scores, rejected)

        for mode in modes:
            extractor, points, scores, rejected = extractors[mode]
            conditions = [('full', [(0, len(points) - 1, 'full_clip')])]
            if 'auto' in intervals:
                conditions.append(('auto', auto_segments(points, scores, fps=fps,
                                                         pause_seconds=args.pause_seconds,
                                                         max_seconds=args.max_seconds)))
            for interval, segments in conditions:
                if interval == 'full' and 'full' not in intervals:
                    continue
                for segment_index, (start, end, reason) in enumerate(segments):
                    block_points = np.ascontiguousarray(points[start:end + 1])
                    block_scores = np.ascontiguousarray(scores[start:end + 1])
                    if np.asarray(rejected[start:end + 1]).any():
                        variants.append(dict(pose_input=mode, interval=interval,
                                             segment_index=segment_index, start_frame=start,
                                             end_frame=end, reason=reason, status='rejected',
                                             error='missing_single_signer_pose'))
                        continue
                    text, details, elapsed = translate(backend, block_points, block_scores,
                                                       width=512, height=512,
                                                       protocol_id=f'{mode}-{interval}-{segment_index}')
                    variants.append(dict(
                        pose_input=mode, interval=interval, segment_index=segment_index,
                        start_frame=start, end_frame=end,
                        start_seconds=start / fps, end_seconds=end / fps, reason=reason,
                        frames=int(end - start + 1), status='ok' if text else 'empty',
                        text=text, translate_ms=elapsed,
                        pose_quality=(details or {}).get('pose_quality'),
                        rejected_reason=(details or {}).get('rejected_reason'),
                        created_at_utc=utc_now()))
                    print(json.dumps(variants[-1], ensure_ascii=False), flush=True)
        for extractor, *_ in extractors.values():
            extractor.close()
    finally:
        backend.close()

    result = dict(manifest=manifest, variants=variants, reference=None,
                  limitations=['Automatic segments come from pose-only activity detection with '
                               'require_words=False; this is a probe condition, not a production default.',
                               'Semantic correctness requires human review; keyword hits are not accuracy.'])
    if args.reference_text:
        keyword_list = [w.strip() for w in (args.expect_keywords or '').split(',') if w.strip()]
        result['reference'] = [dict(pose_input=row['pose_input'], interval=row['interval'],
                                    segment_index=row['segment_index'],
                                    **score_reference(args.reference_text, row.get('text', ''),
                                                      keyword_list))
                               for row in variants if row.get('status') == 'ok']
    write_json(output / 'variants.json', result)
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())