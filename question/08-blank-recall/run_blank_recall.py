#!/usr/bin/env python3
"""Explore existing SLRT decoding settings on frozen frames and RTMW poses.

Inference only: no reference labels, translation, vocabulary restriction,
production config edits, or service restarts. Run with the existing Conda env.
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
FROZEN = ROOT / "question/07-fixed-input-gloss"
PROFILES = {
    "baseline": {"soft_blank_threshold": 0.30},
    "recall-025": {"soft_blank_threshold": 0.25},
    "recall-020": {"soft_blank_threshold": 0.20},
    "recall-010": {"soft_blank_threshold": 0.10},
    "recall-001": {"soft_blank_threshold": 0.01},
    "vote-1": {"soft_blank_threshold": 0.30, "vote_size": 1},
}
CASES = {
    "target-center": "target-center-square-20261128",
    "target-upper": "target-upper-body-20261128",
    "target-letterbox": "target-letterbox-20261128",
    "dataset-control": "control-repeat5-20261128",
    "synthetic-static": "target-upper-body-20261128",
}


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def sha_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def window_key(images, points):
    h = hashlib.sha256()
    for array in (images, points):
        h.update(str((array.shape, array.dtype.str)).encode())
        h.update(array.tobytes())
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--physical-gpu", default="1")
    parser.add_argument("--config", type=Path, default=ROOT / "artifacts/linux-runtime/slrt.json",
                        help="0.30 baseline config; after deployment use deployment/slrt-before.json")
    args = parser.parse_args()
    os.environ["CUDA_VISIBLE_DEVICES"] = args.physical_gpu
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    sys.path.insert(0, str(ROOT))
    import torch  # Load native Torch before the remaining CV stack.
    import numpy as np
    from slbridge.realtime_engine import RealtimeEngine
    from slbridge.realtime_protocol import DecodedFrame
    from slbridge.slrt.assets import SLRTConfig
    from slbridge.slrt.runtime import SLRTRuntime
    from slbridge.sources import FramePacket

    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    (out / "script-source.txt").write_bytes(Path(__file__).read_bytes())
    config_path = args.config.resolve()
    production_path = ROOT / "artifacts/linux-runtime/slrt.json"
    live_path = ROOT / "artifacts/linux-runtime/realtime.json"
    production_before = {str(p.relative_to(ROOT)): sha_file(p) for p in (production_path, live_path)}
    config = replace(SLRTConfig.from_file(config_path), device_id=0)
    if config.allowed_glosses is not None or config.open_class_weight != 1:
        raise ValueError("All 2001 classes must remain available without reweighting")
    if config.stride != 4 or config.vote_size != 3 or config.soft_blank_threshold != .3:
        raise ValueError("Review experiment protocol after production baseline changes")
    live = json.loads(live_path.read_text())
    runtime = SLRTRuntime(config)
    for name, changes in PROFILES.items():
        (out / "profiles").mkdir(exist_ok=True)
        save(out / "profiles" / f"{name}.json", replace(config, **changes).to_dict())
    manifest = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.executable,
        "physical_gpu": args.physical_gpu,
        "runtime": runtime.info,
        "baseline_config_path": str(config_path),
        "baseline_config_sha256": sha_file(config_path),
        "profiles": PROFILES,
        "production_config_sha256_before": production_before,
        "live_config": live,
        "code_sha256": {name: sha_file(ROOT / name) for name in (
            "slbridge/slrt/decoder.py", "slbridge/slrt/stream.py",
            "slbridge/slrt/runtime.py", "slbridge/realtime_engine.py",
            "slbridge/realtime_segment.py", "question/08-blank-recall/run_blank_recall.py")},
        "protocol": "Current RealtimeEngine; imported frozen RGB/poses; real checkpoint scores computed once per unique window and reused exactly across profiles; unchanged activity gates; natural EOF; no translator; adaptive stride disabled; no input queue debt.",
        "scope": "Exploratory comparison on previously inspected inputs; not a held-out webcam acceptance test. The original RTMW extraction is imported, not rerun. No reference is read by inference. Timings include score reuse and are not performance benchmarks.",
        "profile_selection": "The 0.25 candidate follows an initial exploratory re-decode of saved scores. This is a follow-up verification, not independent calibration or blind validation.",
    }
    save(out / "manifest.json", manifest)
    rows = []
    try:
        for case, directory in CASES.items():
            source = FROZEN / directory
            original = json.loads((source / "manifest.json").read_text())
            frozen_path = source / "frozen-input.npz"
            if sha_file(frozen_path) != original["frozen_file_sha256"]:
                raise ValueError(f"Frozen input hash mismatch: {case}")
            with np.load(frozen_path, allow_pickle=False) as data:
                frames = data["frames_bgr"].copy()
                points = data["keypoints"].copy()
                valid = data["valid"].copy()
                timestamps = data["timestamps"].copy()
            if case == "synthetic-static":
                frames[:] = frames[-1].copy()
                points[:] = points[-1].copy()
                valid[:] = valid[-1]
            if len(frames) != original["decoded_frames"] or not valid.all():
                raise ValueError("Protocol requires complete, reliable frozen input")
            fps = float(original["fps"])
            case_out = out / case
            case_out.mkdir()
            save(case_out / "input.json", {
                "source_frozen_path": str(frozen_path),
                "source_frozen_sha256": sha_file(frozen_path),
                "source_manifest_sha256": sha_file(source / "manifest.json"),
                "source_video_sha256": original["video_sha256"],
                "frames": len(frames), "fps": fps,
                "transformation": "Repeat last frozen image and pose for every frame; synthetic zero-motion control, not a real camera recording." if case == "synthetic-static" else "None",
            })
            score_cache = {}
            runtime.clear_frame_cache()

            class FrozenFrontend:
                info = {"frontend": "frozen-rtmw", "case": case}

                def extract_prepared(self, image, *, frame_index, timestamp):
                    return frames[frame_index], points[frame_index]

            class Session:
                cancelled = False
                pending_frames = 0
                session_id = case

                def __init__(self):
                    self.events = []

                def emit(self, kind, **data):
                    self.events.append(dict(type=kind, **data))

            class CachedRuntime:
                vocabulary = runtime.vocabulary
                allowed_ids = None
                info = runtime.info

                def __init__(self):
                    self.probabilities = []
                    self.keys = []

                def predict(self, images, kp):
                    key = window_key(images, kp)
                    if key not in score_cache:
                        score_cache[key] = runtime.predict(images, kp)[0].copy()
                    p = score_cache[key].copy()
                    self.probabilities.append(p)
                    self.keys.append(key)
                    return p, dict(preprocess_ms=0., inference_ms=0., window_total_ms=0.)

            class TracedEngine(RealtimeEngine):
                def __init__(self, *a, **kw):
                    self.windows, self.decisions = [], []
                    super().__init__(*a, **kw)

                def _window(self, value):
                    self.windows.append(dict(value, window_sha256=proxy.keys[-1]))
                    super()._window(value)

                def _word(self, event):
                    before = len(self.session.events)
                    super()._word(event)
                    self.decisions.append(dict(event, active=self.tracker.active,
                        flushing=self._flushing,
                        forwarded=any(e.get("type") == "word" for e in self.session.events[before:])))

            for name, changes in PROFILES.items():
                profile = replace(config, **changes)
                proxy, session = CachedRuntime(), Session()
                engine = TracedEngine(session, proxy, FrozenFrontend(), profile,
                    translator=None, fps=fps, pause_seconds=live["pause_seconds"],
                    max_seconds=live["max_seconds"], max_pose_frames=live["max_pose_frames"],
                    translate_without_words=live["translate_without_words"], adaptive_stride=False)
                for i, timestamp in enumerate(timestamps):
                    packet = FramePacket(frames[i], float(timestamp), i, case)
                    engine.feed(DecodedFrame(packet, float(timestamp * 1000)))
                engine.finish()
                matrix = np.stack(proxy.probabilities)
                path = case_out / name
                path.mkdir()
                np.savez_compressed(path / "probabilities.npz", probabilities=matrix)
                save(path / "windows.json", engine.windows)
                save(path / "word-decisions.json", engine.decisions)
                save(path / "events.json", session.events)
                published = [e["gloss"] for e in session.events if e.get("type") == "word" and e.get("status") == "final"]
                row = dict(case=case, profile=name, published_gloss=published,
                    decoded_gloss=[e["gloss"] for e in engine.decisions if e["status"] == "final"],
                    model_windows=len(matrix), raw_blank_top1=int((matrix.argmax(1) == 0).sum()),
                    non_eof_model_windows=sum(not w["eos_padding"] for w in engine.windows),
                    blocked_word_events=sum(not e["forwarded"] for e in engine.decisions),
                    recovered_by_soft_blank=sum(e["status"] == "final" and e["soft_blank"] for e in engine.decisions))
                if name == "baseline" and case != "synthetic-static":
                    previous = json.loads((source / "summary.json").read_text())["repeats"][0]
                    with np.load(source / "repeat-01/probabilities.npz", allow_pickle=False) as old:
                        old_scores = old["probabilities"]
                    row["baseline_published_matches_previous"] = published == previous["published_gloss"]
                    row["baseline_scores_bit_identical_to_previous"] = np.array_equal(matrix, old_scores)
                    if not row["baseline_published_matches_previous"] or not row["baseline_scores_bit_identical_to_previous"]:
                        raise ValueError(f"Baseline replay changed: {case}")
                save(path / "summary.json", row)
                rows.append(row)
                print(json.dumps(row, ensure_ascii=False), flush=True)
            save(case_out / "score-cache.json", {"unique_measured_windows": len(score_cache),
                "shared_scores_equal_by_window_hash": True})
    finally:
        runtime.close()
    after = {str(p.relative_to(ROOT)): sha_file(p) for p in (production_path, live_path)}
    if after != production_before:
        raise ValueError("Production configuration unexpectedly changed")
    manifest["production_config_sha256_after"] = after
    manifest["status"] = "completed"
    save(out / "manifest.json", manifest)
    save(out / "results.json", rows)


if __name__ == "__main__":
    main()
