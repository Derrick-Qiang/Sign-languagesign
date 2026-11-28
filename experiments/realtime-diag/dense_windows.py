"""Dense-window SLRT diagnostic run on a frozen fixed input.

This is experiment infrastructure only: it never changes production defaults.
Every window's ensemble and three head scores are stored so stride/vote/decoder
experiments can be replayed offline without re-running RGB+pose inference.

Run inside the recognition Conda environment:
    python experiments/realtime-diag/dense_windows.py --video data/<clip>.mp4 \
        --output-dir experiments/realtime-diag/runs/<id> --stride 1 --vote-size 1
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from common import (PROTOCOL, build_manifest, read_json, sha256_array, sha256_file, utc_now,
                    write_json, write_jsonl)  # noqa: E402

DEFAULT_CONFIG = ROOT / 'artifacts' / 'linux-runtime' / 'slrt.json'


def decode_frames(video, *, geometry, roi, jpeg_quality, limit):
    import cv2
    import numpy as np

    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise RuntimeError(f'Cannot decode input video: {video}')
    declared = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = float(capture.get(cv2.CAP_PROP_FPS))
    frames, shapes = [], []
    if not 10 <= fps <= 60:
        raise ValueError(f'Unsupported source FPS: {fps}')
    try:
        while True:
            ok, original = capture.read()
            if not ok:
                break
            if len(frames) >= limit:
                raise ValueError(f'Diagnostic limited to {limit} frames')
            height, width = original.shape[:2]
            shapes.append([width, height])
            image = original
            if roi is not None:
                rx, ry, rw, rh = roi
                if rx + rw > width or ry + rh > height:
                    raise ValueError('ROI exceeds source frame')
                image = original[ry:ry + rh, rx:rx + rw]
                height, width = image.shape[:2]
            if geometry == 'center-square':
                side = min(width, height)
                x, y = (width - side) // 2, (height - side) // 2
                captured = cv2.resize(image[y:y + side, x:x + side], (512, 512),
                                      interpolation=cv2.INTER_LINEAR)
            elif geometry == 'full-frame-letterbox':
                scale = 512 / max(width, height)
                sw, sh = round(width * scale), round(height * scale)
                small = cv2.resize(image, (sw, sh), interpolation=cv2.INTER_LINEAR)
                captured = np.zeros((512, 512, 3), np.uint8)
                x, y = (512 - sw) // 2, (512 - sh) // 2
                captured[y:y + sh, x:x + sw] = small
            else:
                captured = cv2.resize(image, (512, 512), interpolation=cv2.INTER_LINEAR)
            ok, encoded = cv2.imencode('.jpg', captured, [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality])
            if not ok:
                raise RuntimeError('JPEG encoding failed')
            frames.append(cv2.imdecode(encoded, cv2.IMREAD_COLOR))
    finally:
        capture.release()
    if not frames:
        raise ValueError('No decoded frames')
    if declared > 0 and declared != len(frames):
        raise ValueError(f'Incomplete video decode: {len(frames)}/{declared} frames')
    return np.stack(frames), fps, declared, shapes[0]


def extract_poses(frontend, frames, fps):
    import numpy as np
    prepared, points, valid = [], [], []
    for index, frame in enumerate(frames):
        canonical, keypoints = frontend.extract_prepared(frame, frame_index=index,
                                                          timestamp=index / fps)
        prepared.append(np.ascontiguousarray(canonical))
        points.append(np.zeros((133, 3), np.float32) if keypoints is None else keypoints.copy())
        valid.append(keypoints is not None)
    return (np.stack(prepared), np.stack(points).astype(np.float32), np.asarray(valid, dtype=bool))


def load_frozen(path):
    import numpy as np
    with np.load(path, allow_pickle=False) as data:
        metadata = json.loads(str(data['metadata_json'].item()))
        return (data['frames_bgr'].copy(), data['keypoints'].copy(), data['valid'].copy(),
                data['timestamps'].copy(), metadata)


class FrozenFrontend:
    def __init__(self, frames, points, valid, identity):
        self.frames, self.points, self.valid = frames, points, valid
        self.info = dict(frontend='frozen-realtime-diag', input_identity=identity)

    def extract_prepared(self, image, *, frame_index, timestamp):
        return self.frames[frame_index], (self.points[frame_index] if self.valid[frame_index] else None)

    def close(self):
        self.frames = self.points = None


def run_repeat(runtime, frontend, config, frames, timestamps, output):
    from slbridge.slrt.diagnostics import WindowDiagnostics
    from slbridge.slrt.stream import SLRTStream
    from slbridge.sources import FramePacket
    import numpy as np

    diagnostics = WindowDiagnostics(runtime.vocabulary)
    windows, events = [], []
    stream = SLRTStream(runtime, frontend, config, event_sink=events.append,
                        window_sink=windows.append, diagnostics=diagnostics)
    source = frontend.info['input_identity']
    for index in range(len(frames)):
        stream.feed(FramePacket(frames[index], float(timestamps[index]), index, source))
    stream.flush()
    saved = diagnostics.save(output / 'scores.npz')
    write_jsonl(output / 'windows.jsonl', windows)
    write_jsonl(output / 'events.jsonl', events)
    result = stream.result()
    scores = np.load(output / 'scores.npz', allow_pickle=False)['ensemble']
    return dict(windows=len(windows), events=len(events),
                gloss_sequence=result['gloss_sequence'],
                quality_rejected_frames=result['quality_rejected_frames'],
                raw_blank_windows=saved['raw_blank_windows'],
                mean_raw_top_probability=saved['mean_raw_top_probability'],
                scores_sha256=sha256_array(scores),
                heads_present=bool(saved['heads']))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--video', type=Path)
    parser.add_argument('--frozen-input', type=Path)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--config', type=Path, default=DEFAULT_CONFIG)
    parser.add_argument('--geometry', choices=('center-square', 'full-frame-letterbox',
                                               'full-frame-stretch'), default='center-square')
    parser.add_argument('--roi', help='x,y,width,height in original pixels')
    parser.add_argument('--jpeg-quality', type=int, default=90)
    parser.add_argument('--stride', type=int, default=1)
    parser.add_argument('--vote-size', type=int, default=1)
    parser.add_argument('--soft-blank', type=float)
    parser.add_argument('--repeats', type=int, default=1)
    parser.add_argument('--limit', type=int, default=600)
    parser.add_argument('--physical-gpu', default='0')
    args = parser.parse_args(argv)
    if (args.video is None) == (args.frozen_input is None):
        parser.error('Provide exactly one of --video or --frozen-input')
    if not 0 < args.jpeg_quality <= 100:
        parser.error('--jpeg-quality must be in (0,100]')
    if args.stride < 1 or args.vote_size < 1 or args.repeats < 1:
        parser.error('--stride/--vote-size/--repeats must be positive')
    roi = tuple(int(v) for v in args.roi.split(',')) if args.roi else None
    if roi is not None and (len(roi) != 4 or min(roi[:2]) < 0 or min(roi[2:]) <= 0):
        parser.error('--roi must be x,y,width,height with nonnegative x,y')

    os.environ.setdefault('CUDA_VISIBLE_DEVICES', args.physical_gpu)
    os.environ.setdefault('HF_HUB_OFFLINE', '1')
    os.environ.setdefault('TRANSFORMERS_OFFLINE', '1')

    import torch
    import numpy as np
    from slbridge.slrt.assets import SLRTConfig
    from slbridge.slrt.pose import RTMPoseExperimentalFrontend
    from slbridge.slrt.runtime import SLRTRuntime

    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    if args.frozen_input is not None:
        frames, points, valid, timestamps, frozen_meta = load_frozen(args.frozen_input)
        video_sha256, fps = frozen_meta['video_sha256'], frozen_meta['fps']
        declared = int(frozen_meta['decoded_frames'])
        source_path = frozen_meta.get('video')
        geometry = frozen_meta.get('geometry')
        roi = frozen_meta.get('roi_original_pixels')
        jpeg_quality = frozen_meta.get('jpeg_quality')
        frozen_sha256 = sha256_file(args.frozen_input)
    else:
        video = args.video.resolve()
        if not video.is_file():
            raise SystemExit(f'Input video missing: {video}')
        frames, fps, declared, _ = decode_frames(video, geometry=args.geometry, roi=roi,
                                                 jpeg_quality=args.jpeg_quality, limit=args.limit)
        video_sha256 = sha256_file(video)
        source_path = str(video)
        geometry, jpeg_quality = args.geometry, args.jpeg_quality
        frozen_sha256 = None


    base = SLRTConfig.from_file(args.config)
    config = replace(base, device_id=0, stride=args.stride, vote_size=args.vote_size,
                     soft_blank_threshold=(base.soft_blank_threshold if args.soft_blank is None
                                           else args.soft_blank))
    if config.window_size != 16:
        raise SystemExit('Diagnostic runs require the trained 16-frame window')

    torch.set_num_threads(4)
    torch.manual_seed(0)
    runtime = SLRTRuntime(config)

    if args.frozen_input is None:
        frontend = RTMPoseExperimentalFrontend(config)
        frontend.extractor.warmup_live()
        frames, points, valid = extract_poses(frontend, frames, fps)
        frontend.close()
        frozen_path = output / 'frozen-input.npz'
        with frozen_path.open('wb') as handle:
            np.savez_compressed(
                handle, frames_bgr=frames, keypoints=points, valid=valid,
                timestamps=np.arange(len(frames), dtype=np.float64) / fps,
                metadata_json=np.asarray(json.dumps(dict(
                    schema_version=1, video=source_path, video_sha256=video_sha256,
                    decoded_frames=len(frames), declared_frames=declared, fps=fps,
                    geometry=geometry, roi_original_pixels=roi, jpeg_quality=jpeg_quality,
                    pose_frontend='rtmpose-experimental-320'),
                    ensure_ascii=False)))
        frozen_sha256 = sha256_file(frozen_path)
        frontend_info = dict(frontend='rtmpose-experimental-320',
                             pose_detect_stride=config.pose_detect_stride)
    else:
        frontend_info = dict(frontend='frozen-realtime-diag')

    identity = f'{video_sha256}:{sha256_array(frames)}:{sha256_array(points)}'
    input_protocol = ('slrt-rgb320-crop270-hm170-sigma8 window16 '
                      f'stride{args.stride} vote{args.vote_size} '
                      f'soft_blank{config.soft_blank_threshold} '
                      f'pose512-ref-rtmpose-detect{config.pose_detect_stride} '
                      f'geometry:{geometry} jpeg:{jpeg_quality}')
    manifest = build_manifest(
        experiment_id='A-dense-windows', input_protocol=input_protocol, config=config,
        runtime_info=runtime.info, frontend_info=frontend_info,
        extra=dict(video=source_path, video_sha256=video_sha256, decoded_frames=int(len(frames)),
                   declared_frames=int(declared), fps=fps, geometry=geometry,
                   roi_original_pixels=list(roi) if roi else None, jpeg_quality=jpeg_quality,
                   frozen_input=str(args.frozen_input.resolve()) if args.frozen_input else None,
                   frozen_input_sha256=frozen_sha256,
                   frames_sha256=sha256_array(frames), poses_sha256=sha256_array(points),
                   valid_pose_frames=int(np.asarray(valid).sum()), input_identity=identity,
                   score_type='uncalibrated_mean_ensemble_probability',
                   evaluation_scope='Dense window cache for offline stride/vote/decoder replay; '
                                    'no sentence translation and no generalization claim.'))
    write_json(output / 'manifest.json', manifest)

    repeats, matrices = [], []
    for repeat in range(1, args.repeats + 1):
        runtime.clear_frame_cache()
        frontend = FrozenFrontend(frames, points, valid, identity)
        run = output / f'repeat-{repeat:02d}'
        run.mkdir()
        row = run_repeat(runtime, frontend, config, frames, np.arange(len(frames)) / fps, run)
        with np.load(run / 'scores.npz', allow_pickle=False) as data:
            matrices.append(data['ensemble'].copy())
        repeats.append(dict(repeat=repeat, **row, created_at_utc=utc_now()))
        print(json.dumps(repeats[-1], ensure_ascii=False), flush=True)

    equal = all(m.shape == matrices[0].shape for m in matrices)
    summary = dict(
        protocol=PROTOCOL, experiment_id='A-dense-windows', input_identity=identity,
        input_protocol=input_protocol, windows=repeats[0]['windows'],
        repeats=repeats,
        all_scores_bit_identical=equal and all(np.array_equal(m, matrices[0]) for m in matrices),
        max_score_difference=(float(np.max(np.abs(matrices[-1] - matrices[0])))
                              if equal and len(matrices) > 1 else 0.0),
        effective_region=manifest['effective_region'],
        score_scope='Raw scores are uncalibrated class probabilities, not P(correct).',
        reference_used_in_model=False)
    write_json(output / 'summary.json', summary)
    runtime.close()
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())