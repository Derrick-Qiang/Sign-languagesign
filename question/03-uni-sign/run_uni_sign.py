#!/usr/bin/env python3
"""将上一问保存的 RTMW 关键点送入当前 Uni-Sign 模型，生成整句中文。

从项目根目录、在 Conda 环境中运行：
    conda run -n signlanguage-bridge python question/03-uni-sign/run_uni_sign.py

输入仅为 02-rtmw 的坐标与分数，不重跑 YOLOX/RTMW，不读取参考译文。
预处理和推理均调用现有项目实现，另外记录输入张量和生成的 token。
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys


ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
PREVIOUS = ROOT / "question/02-rtmw"
DEFAULT_BUNDLE = ROOT / "artifacts/linux-runtime/unisign-pose"


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=HERE)
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT))

    import torch
    import numpy as np
    from slbridge.uni_sign import UniSignConfig, TorchUniSignRuntime
    from slbridge.uni_sign_assets import verify_file, verify_mt5_dir, all_checks_ok
    from slbridge.uni_sign_preprocess import (
        BODY_INDICES, LEFT_HAND_INDICES, RIGHT_HAND_INDICES, FACE_INDICES,
        normalize_rtmpose_pixels, prepare_pose_window, orient_pose_window,
    )

    config = UniSignConfig.from_bundle(args.bundle)
    runtime_config = config.runtime
    if runtime_config.get("device") != "cuda" or not torch.cuda.is_available():
        raise RuntimeError("此次演示要求与当前配置一致，使用 CUDA。")
    dtype = runtime_config.get("dtype", "auto")
    if dtype == "auto":
        dtype = "bfloat16"
    if dtype == "bfloat16" and not torch.cuda.is_bf16_supported():
        raise RuntimeError("当前 GPU 不支持配置要求的 bfloat16。")
    max_frames = int(runtime_config.get("max_frames", 256))
    num_beams = int(runtime_config.get("num_beams", 4))
    max_new_tokens = int(runtime_config.get("max_new_tokens", 100))
    normalization = runtime_config.get("pose_normalization", "isotropic_short_side")
    orientation = runtime_config.get("pose_orientation", "preserve")

    npz_file = PREVIOUS / "keypoints.npz"
    input_digest = sha256(npz_file)
    previous_summary = json.loads((PREVIOUS / "summary.json").read_text(encoding="utf-8"))
    source_summary = json.loads((ROOT / "question/01-yolox/summary.json").read_text(encoding="utf-8"))
    if previous_summary["input"]["sha256"] != source_summary["slice"]["converted_mp4_sha256"]:
        raise RuntimeError("前两步记录的源切片不一致。")
    stream = source_summary["slice"]["converted_info"]["streams"][0]
    width, height = int(stream["width"]), int(stream["height"])
    with np.load(npz_file, allow_pickle=False) as arrays:
        points = arrays["keypoints"].copy()
        scores = arrays["scores"].copy()
        frame_indices = arrays["frame_indices"].copy()
        timestamps = arrays["timestamps_seconds"].copy()
    if points.shape != (107, 1, 133, 2) or scores.shape != (107, 1, 133):
        raise RuntimeError(f"输入不再是上一问的 107 帧：{points.shape}, {scores.shape}")
    if not np.array_equal(frame_indices, np.arange(107)):
        raise RuntimeError("关键点帧序发生变化。")

    normalized = normalize_rtmpose_pixels(points, width, height, mode=normalization)
    pose = prepare_pose_window(normalized, scores, max_frames=max_frames)
    pose = orient_pose_window(pose, orientation)
    if pose.quality["valid_body_fraction"] < 0.1:
        raise RuntimeError("有效身体帧不足，按现有后端协议不能进行翻译。")
    np.savez_compressed(output / "normalized-133.npz", keypoints=normalized, scores=scores,
                        frame_indices=frame_indices, timestamps_seconds=timestamps)
    np.savez_compressed(output / "model-input-69.npz", **pose.parts,
                        sampled_indices=np.array(pose.sampled_indices),
                        attention_mask=np.ones((1, len(pose.sampled_indices)), dtype=np.int64),
                        src_length_batch=np.array([len(pose.sampled_indices)], dtype=np.int64))
    part_indices = {"body": BODY_INDICES, "left": LEFT_HAND_INDICES,
                    "right": RIGHT_HAND_INDICES, "face_all": FACE_INDICES}
    preprocessing = {
        "input": {"file": str(npz_file.relative_to(ROOT)), "sha256": input_digest,
                  "keypoints_shape": list(points.shape), "scores_shape": list(scores.shape),
                  "width": width, "height": height, "frame_indices": frame_indices.tolist(),
                  "timestamps_seconds": timestamps.tolist()},
        "normalization": normalization, "orientation": orientation, "max_frames": max_frames,
        "selected_keypoint_count": sum(len(indices) for indices in part_indices.values()),
        "parts": {name: {"indices_in_133": list(indices),
                         "saved_shape_T_V_C": list(pose.parts[name].shape),
                         "model_shape_B_T_V_C": [1, *pose.parts[name].shape]}
                  for name, indices in part_indices.items()},
        "channels": ["normalized_x", "normalized_y", "keypoint_score"],
        "pose_quality": pose.quality,
        "notes": ["当前方形画面两个坐标轴均先除以 720。",
                  "身体按整个片段的有效身体范围中心化并缩放；手部以各自腕部为原点，面部以选定面部点为原点。",
                  "分数不高于 0.3 的点按项目原始预处理置零；这与上一步仅绘图隐藏不同。",
                  "本片段不足 256 帧，因此全部 107 帧保留，不补齐到 256 帧。",
                  "模型使用帧顺序，不额外接收真实时间戳作为输入。"],
    }
    save_json(output / "preprocessing.json", preprocessing)
    shutil.copy2(config.bundle_dir / "manifest.json", output / "runtime-manifest.json")
    print(f"Prepared {len(pose.sampled_indices)} frames / 69 points; verifying local weights...", flush=True)

    checkpoint_check = verify_file(config.checkpoint, expected_bytes=config.checkpoint_bytes,
                                   expected_sha256=config.checkpoint_sha256)
    mt5_checks = verify_mt5_dir(config.mt5_dir)
    asset_checks = {"checkpoint": checkpoint_check.to_dict(),
                    "mt5": {name: check.to_dict() for name, check in mt5_checks.items()}}
    save_json(output / "asset-checks.json", asset_checks)
    if not checkpoint_check.ok or not all_checks_ok(mt5_checks):
        raise RuntimeError("权重或 mT5 文件校验失败，详情见 asset-checks.json。")

    runtime = TorchUniSignRuntime(config, device="cuda", dtype=dtype)
    generation = {}
    print("Loading Uni-Sign CSL-Daily pose-only checkpoint...", flush=True)
    try:
        runtime.load()
        original_generate = runtime._model.generate

        def record_generation(precomputed, *generation_args, **generation_kwargs):
            # 只记录真实输出，不更改输入、解码参数或返回值。
            generation["inputs_embeds_shape"] = list(precomputed["inputs_embeds"].shape)
            generation["attention_mask_shape"] = list(precomputed["attention_mask"].shape)
            generation["kwargs"] = generation_kwargs
            generated = original_generate(precomputed, *generation_args, **generation_kwargs)
            generation["token_ids"] = generated.detach().cpu().tolist()
            return generated

        runtime._model.generate = record_generation
        try:
            print("Generating Chinese text from the saved pose sequence...", flush=True)
            text, timings = runtime.infer(pose, num_beams=num_beams, max_new_tokens=max_new_tokens)
        finally:
            runtime._model.generate = original_generate
        generation["tokens"] = [runtime._tokenizer.convert_ids_to_tokens(ids)
                                for ids in generation["token_ids"]]
        generation["decoded_text"] = text
        generation["prompt"] = f"Translate sign language video to {runtime._model.lang}: "
        generation["note"] = "token 是文本子词，不是逐词手语 Gloss，也没有与视频动作逐词对齐。"
        runtime_info = runtime.runtime_info
        result = {
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "text": text, "task": "pose-only sign-language translation (SLT)",
            "input_pose": str(npz_file.relative_to(ROOT)), "input_pose_sha256": input_digest,
            "input_frames": len(points), "model_frames": len(pose.sampled_indices),
            "model_keypoints_per_frame": 69, "model_calls": 1,
            "checkpoint": str(config.checkpoint.relative_to(ROOT)),
            "checkpoint_sha256": config.checkpoint_sha256,
            "num_beams": num_beams, "max_new_tokens": max_new_tokens,
            "device": runtime_info["device"], "dtype": runtime_info["dtype"],
            "source": "本次模型真实生成结果，未人工改写，未经过外部 LLM 润色。",
        }
        save_json(output / "result.json", result)
        (output / "result.txt").write_text(text + "\n", encoding="utf-8")
        save_json(output / "generation.json", generation)
        save_json(output / "summary.json", {
            "result": result, "runtime": runtime_info,
            "single_run_internal_timings_ms": timings,
            "timing_scope": "单次模型内部诊断时间，不包含前两步耗时，不作为性能评测。",
            "input_rtmw_summary_sha256": sha256(PREVIOUS / "summary.json"),
            "input_yolox_summary_sha256": sha256(ROOT / "question/01-yolox/summary.json"),
            "input_pose_sha256": input_digest,
            "manifest_sha256": sha256(config.bundle_dir / "manifest.json"),
            "source_hashes": {"slbridge/recognition/uni_sign.py": sha256(ROOT / "slbridge/recognition/uni_sign.py"),
                              "slbridge/recognition/uni_sign_preprocess.py": sha256(ROOT / "slbridge/recognition/uni_sign_preprocess.py"),
                              "upstream_models.py": sha256(config.source_dir / "models.py"),
                              "run_uni_sign.py": sha256(__file__)},
            "environment": {"python": sys.executable, "torch": torch.__version__,
                            "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
                            "cuda_device_name": torch.cuda.get_device_name(0)},
            "scope": "承接前两步的一个会议录制片段，仅验证离线姿态到中文推理，不是准确率或实时页面验收。",
        })
        if sha256(npz_file) != input_digest:
            raise RuntimeError("运行期间输入关键点文件发生改变。")
        print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
    finally:
        runtime.close()


if __name__ == "__main__":
    main()
