#!/usr/bin/env python3
"""Freeze video frames and RTMW poses, then trace five SLRT live-engine replays.

Run in the existing signlanguage-bridge Conda environment. All inference runs
use the full vocabulary. Watched labels only select values for diagnostics;
no reference sentence is passed to the model. Production files are read only.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def sha_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def sha_array(x):
    h = hashlib.sha256()
    h.update(str((x.dtype.str, x.shape)).encode())
    h.update(x.tobytes())
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=ROOT / "artifacts/linux-runtime/slrt.json")
    parser.add_argument("--physical-gpu", default="1")
    parser.add_argument("--geometry", choices=("center-square", "full-frame-letterbox", "full-frame-stretch"), default="center-square")
    parser.add_argument("--roi", help="Optional x,y,width,height in original pixels; chosen from visible signer bounds, not label scores")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--watch", default="你,房子,人,多少")
    args = parser.parse_args()
    roi = tuple(int(x) for x in args.roi.split(",")) if args.roi else None
    if roi is not None and (len(roi) != 4 or min(roi[:2]) < 0 or min(roi[2:]) <= 0):
        raise ValueError("ROI must be nonnegative x,y and positive width,height")
    os.environ["CUDA_VISIBLE_DEVICES"] = args.physical_gpu
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    sys.path.insert(0, str(ROOT))
    import torch  # Native runtime order: Torch before OpenCV/ONNX.
    import cv2
    import numpy as np
    from slbridge.slrt.assets import SLRTConfig
    from slbridge.slrt.runtime import SLRTRuntime
    from slbridge.slrt.pose import RTMPoseExperimentalFrontend
    from slbridge.realtime_engine import RealtimeEngine
    from slbridge.realtime_protocol import DecodedFrame
    from slbridge.sources import FramePacket

    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    (out / "script-source.txt").write_bytes(Path(__file__).read_bytes())
    # A partial temporary-mount copy can expose valid metadata and initial
    # frames. Never report a truncated clip as a completed repeat experiment.
    check = cv2.VideoCapture(str(args.video))
    declared_frames = int(check.get(cv2.CAP_PROP_FRAME_COUNT))
    decoded_frames = 0
    while True:
        ok, _ = check.read()
        if not ok:
            break
        decoded_frames += 1
        if decoded_frames > 600:
            raise ValueError("Diagnostic limited to 600 frames")
    check.release()
    if decoded_frames == 0 or declared_frames <= 0 or decoded_frames != declared_frames:
        failure = dict(status="incomplete_video_decode", video=str(args.video.resolve()),
                       declared_frames=declared_frames, decoded_frames=decoded_frames,
                       model_inference_executed=False)
        save(out / "failure.json", failure)
        raise ValueError(f"Input video is incomplete: decoded {decoded_frames}/{declared_frames} frames")
    config = replace(SLRTConfig.from_file(args.config), device_id=0)
    if config.allowed_glosses is not None or config.open_class_weight != 1:
        raise ValueError("This diagnostic requires the unmodified full-vocabulary configuration")
    torch.set_num_threads(4)
    torch.manual_seed(0)
    cv2.setNumThreads(1)
    print("Loading the current SLRT checkpoint and RTMW frontend on isolated GPU...", flush=True)
    runtime = SLRTRuntime(config)
    frontend = RTMPoseExperimentalFrontend(config)
    frontend.extractor.warmup_live()
    live_config = json.loads((ROOT / "artifacts/linux-runtime/realtime.json").read_text())
    manifest = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "video": str(args.video.resolve()), "video_sha256": sha_file(args.video),
        "geometry": args.geometry, "jpeg_quality": 90,
        "roi_original_pixels": list(roi) if roi is not None else None,
        "geometry_scope": "Explicit original-pixel ROI." if roi is not None else "Full-frame ROI.",
        "replay_scope": "Original browser ROI and sampling are unavailable; this is a fixed-input diagnostic, not a byte-identical replay of the five old sessions.",
        "config": config.to_dict(), "config_file_sha256": sha_file(args.config),
        "live_config": live_config,
        "live_config_file_sha256": sha_file(ROOT / "artifacts/linux-runtime/realtime.json"),
        "code_sha256": {name: sha_file(ROOT / name) for name in (
            "slbridge/slrt/runtime.py", "slbridge/slrt/stream.py", "slbridge/slrt/decoder.py",
            "slbridge/slrt/pose.py", "slbridge/slrt/preprocess.py", "slbridge/realtime_engine.py",
            "slbridge/realtime_segment.py")},
        "script_sha256": sha_file(__file__), "physical_gpu": args.physical_gpu,
        "python": sys.executable, "runtime": runtime.info, "frontend": frontend.info,
        "torch_cudnn_deterministic": torch.backends.cudnn.deterministic,
        "torch_cudnn_benchmark": torch.backends.cudnn.benchmark,
        "protocol": "direct dense frame decode; fixed timestamps; RTMW once; frozen RGB/poses; fresh live engine and cleared frame cache for each replay",
        "translator": None,
        "scope": "SLRT probabilities, decoder and publication only; no Uni-Sign/mT5 sentence inference; no production changes.",
    }
    save(out / "manifest.json", manifest)
    save(out / "config-used.json", config.to_dict())
    save(out / "live-config-used.json", live_config)

    cap = cv2.VideoCapture(str(args.video))
    if not cap.isOpened():
        raise RuntimeError("Cannot decode input video")
    fps = float(cap.get(cv2.CAP_PROP_FPS))
    if not 10 <= fps <= 60:
        raise ValueError(f"Unsupported source FPS: {fps}")
    frames, points, valid, source_shapes = [], [], [], []
    previews = out / "previews"
    previews.mkdir()
    print("Decoding fixed frames and extracting RTMW poses once...", flush=True)
    while True:
        ok, original = cap.read()
        if not ok:
            break
        index = len(frames)
        if index >= 600:
            raise ValueError("Diagnostic limited to 600 frames")
        h, w = original.shape[:2]
        source_shapes.append([w, h])
        image = original
        if roi is not None:
            rx, ry, rw, rh = roi
            if rx+rw > w or ry+rh > h:
                raise ValueError("ROI exceeds source frame")
            image = original[ry:ry+rh, rx:rx+rw]
            h, w = image.shape[:2]
        if args.geometry == "center-square":
            side = min(w, h)
            x, y = (w-side)//2, (h-side)//2
            captured = cv2.resize(image[y:y+side, x:x+side], (512, 512), interpolation=cv2.INTER_LINEAR)
        elif args.geometry == "full-frame-letterbox":
            scale = 512 / max(w, h)
            sw, sh = round(w*scale), round(h*scale)
            small = cv2.resize(image, (sw, sh), interpolation=cv2.INTER_LINEAR)
            captured = np.zeros((512, 512, 3), np.uint8)
            x, y = (512-sw)//2, (512-sh)//2
            captured[y:y+sh, x:x+sw] = small
        else:
            captured = cv2.resize(image, (512, 512), interpolation=cv2.INTER_LINEAR)
        ok, encoded = cv2.imencode(".jpg", captured, [cv2.IMWRITE_JPEG_QUALITY, 90])
        if not ok:
            raise RuntimeError("JPEG encoding failed")
        captured = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        prepared, kp = frontend.extract_prepared(captured, frame_index=index, timestamp=index/fps)
        frames.append(prepared.copy())
        points.append(kp.copy() if kp is not None else np.zeros((133, 3), np.float32))
        valid.append(kp is not None)
        if index % 15 == 0:
            cv2.imwrite(str(previews / f"frame-{index:04d}-source.jpg"), original)
            cv2.imwrite(str(previews / f"frame-{index:04d}-capture.jpg"), captured)
            drawing = prepared.copy()
            if kp is not None:
                for joint, (px, py, score) in enumerate(kp):
                    if score > .2:
                        cv2.circle(drawing, (round(px*320/512), round(py*320/512)), 2 if joint >= 91 else 1,
                                   (0, 255, 255) if joint >= 91 else (0, 220, 0), -1)
            cv2.imwrite(str(previews / f"frame-{index:04d}-pose.jpg"), drawing)
    cap.release()
    if not frames:
        raise ValueError("No decoded frames")
    rgb = np.stack(frames)
    poses = np.stack(points).astype(np.float32)
    valid = np.asarray(valid, dtype=bool)
    timestamps = np.arange(len(rgb), dtype=np.float64)/fps
    np.savez_compressed(out / "frozen-input.npz", frames_bgr=rgb, keypoints=poses,
                        valid=valid, timestamps=timestamps)
    manifest.update(decoded_frames=len(rgb), fps=fps, source_shape=source_shapes[0],
                    valid_pose_frames=int(valid.sum()), frames_sha256=sha_array(rgb),
                    poses_sha256=sha_array(poses), frozen_file_sha256=sha_file(out / "frozen-input.npz"))
    save(out / "manifest.json", manifest)
    frontend.close()

    watched = [w.strip() for w in args.watch.split(",") if w.strip()]
    watched_ids = {w: runtime.vocabulary.index(w) for w in watched}
    input_id = manifest["frames_sha256"] + ":" + manifest["poses_sha256"]

    class FrozenFrontend:
        info = dict(frontend="frozen-current-rtmw", input_identity=input_id)
        def extract_prepared(self, image, *, frame_index, timestamp):
            return rgb[frame_index], poses[frame_index] if valid[frame_index] else None

    class Session:
        cancelled = False
        pending_frames = 0
        def __init__(self, number):
            self.session_id = f"fixed-{number}"
            self.events = []
        def emit(self, kind, **data):
            self.events.append(dict(type=kind, **data))

    class TracedRuntime:
        def __init__(self):
            self.probabilities = []
            self.input_hashes = []
        def __getattr__(self, name):
            return getattr(runtime, name)
        def predict(self, images, kp):
            p, timing = runtime.predict(images, kp)
            self.probabilities.append(p.copy())
            self.input_hashes.append(dict(frames=sha_array(images), poses=sha_array(kp)))
            return p, timing

    class TracedEngine(RealtimeEngine):
        def __init__(self, *a, **kw):
            self.window_trace, self.word_trace, self.frame_trace = [], [], []
            super().__init__(*a, **kw)
        def _window(self, row):
            super()._window(row)
            p = self.runtime_proxy.probabilities[-1]
            ranked = np.argsort(-p)[:10]
            self.window_trace.append(dict(row, input_hashes=self.runtime_proxy.input_hashes[-1],
                active_before=self.tracker.active, flushing=self._flushing,
                top10=[dict(gloss=runtime.vocabulary[int(j)], probability=float(p[j])) for j in ranked],
                watched={w:dict(probability=float(p[j]), rank=int((p>p[j]).sum())+1) for w,j in watched_ids.items()},
                blank_probability=float(p[0])))
        def _word(self, event):
            before = len(self.session.events)
            active, flushing = self.tracker.active, self._flushing
            super()._word(event)
            forwarded = any(e.get("type")=="word" and e.get("event_id")==event["event_id"]
                            for e in self.session.events[before:])
            self.word_trace.append(dict(event, active_before=active, flushing=flushing,
                                        forwarded=forwarded,
                                        processing_frame=self._current.packet.frame_index if self._current else None))

    repeat_results, matrices = [], []
    for repeat in range(1, args.repeats+1):
        runtime.clear_frame_cache()
        proxy, session = TracedRuntime(), Session(repeat)
        engine = TracedEngine(session, proxy, FrozenFrontend(), config, translator=None, fps=fps,
                    pause_seconds=live_config["pause_seconds"], max_seconds=live_config["max_seconds"],
                    max_pose_frames=live_config["max_pose_frames"],
                    translate_without_words=live_config["translate_without_words"], adaptive_stride=False)
        engine.runtime_proxy = proxy
        for index in range(len(rgb)):
            packet = FramePacket(rgb[index], float(timestamps[index]), index, input_id)
            engine.feed(DecodedFrame(packet, float(timestamps[index]*1000)))
            engine.frame_trace.append(dict(index=index, timestamp=float(timestamps[index]),
                valid_pose=bool(valid[index]), active=engine.tracker.active,
                moving_run=engine.tracker._moving_run,
                accumulated_frames=len(engine.tracker._samples or []),
                utterance_id=engine.utterance_id, published_words=len(engine._words)))
        engine.finish()
        run = out / f"repeat-{repeat:02d}"
        run.mkdir()
        matrix = np.stack(proxy.probabilities) if proxy.probabilities else np.empty((0,len(runtime.vocabulary)), np.float32)
        np.savez_compressed(run / "probabilities.npz", probabilities=matrix)
        save(run / "windows.json", engine.window_trace)
        save(run / "word-decisions.json", engine.word_trace)
        save(run / "frames.json", engine.frame_trace)
        save(run / "events.json", session.events)
        published = [e["gloss"] for e in session.events if e.get("type")=="word" and e.get("status")=="final"]
        decoded = [e["gloss"] for e in engine.word_trace if e.get("status")=="final"]
        row = dict(repeat=repeat, published_gloss=published, decoded_gloss_before_publication=decoded,
                   windows=len(matrix), raw_blank_top1=int((matrix.argmax(1)==0).sum()) if len(matrix) else 0,
                   probability_sha256=sha_array(matrix),
                   blocked_word_events=sum(not e["forwarded"] for e in engine.word_trace),
                   watched={w:dict(peak_probability=float(matrix[:,j].max()),
                        top1_windows=int((matrix.argmax(1)==j).sum()),
                        best_rank=int(((matrix>matrix[:,j:j+1]).sum(1)+1).min()))
                            for w,j in watched_ids.items()} if len(matrix) else {})
        repeat_results.append(row)
        matrices.append(matrix)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    equal_shapes = all(m.shape==matrices[0].shape for m in matrices)
    summary = dict(input_identity=input_id, watched_glosses=watched, repeats=repeat_results,
        all_published_gloss_equal=all(x["published_gloss"]==repeat_results[0]["published_gloss"] for x in repeat_results),
        all_probabilities_bit_identical=equal_shapes and all(np.array_equal(m,matrices[0]) for m in matrices),
        max_probability_difference=max(float(np.max(np.abs(m-matrices[0]))) if m.size else 0. for m in matrices) if equal_shapes else None,
        geometry=args.geometry, fixed_source_frames=len(rgb),
        input_scope=manifest["geometry_scope"] + " " + manifest["replay_scope"],
        roi_original_pixels=manifest["roi_original_pixels"], no_reference_given_to_model=True)
    save(out / "summary.json", summary)
    runtime.close()
    print(f"Saved diagnostic evidence to {out}", flush=True)


if __name__ == "__main__":
    main()
