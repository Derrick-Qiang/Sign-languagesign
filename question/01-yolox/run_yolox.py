#!/usr/bin/env python3
"""一个真实会议切片的 YOLOX 人物检测演示；不运行 RTMW 或 Uni-Sign。

在项目根目录使用 Conda 环境运行：
    conda run -n signlanguage-bridge python question/01-yolox/run_yolox.py

复用已保存的浏览器切片，按 communication.py 转码，再逐帧解码。
与当前 RtmposeExtractor.extract 一样，每 5 帧检测一次，其余复用人物框。
输出全部原始帧、标框帧、对比图、总览和逐帧 JSON；不会修改源视频。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from datetime import datetime, timezone


ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
TRACE = ROOT / "artifacts/linux-runtime/segment-trace-S005980_P0000_T00-20261122/trace.json"
MANIFEST = ROOT / "artifacts/linux-runtime/unisign-pose/manifest.json"
WEIGHTS = ROOT / "models/uni-sign/rtmlib-cache/hub/checkpoints/yolox_tiny_8xb8-300e_humanart-6f3252f9.onnx"


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def probe(ffprobe, path, frames=False):
    entries = "stream=width,height,avg_frame_rate,nb_frames:format=duration"
    if frames:
        entries += ":frame=best_effort_timestamp_time"
    result = subprocess.run(
        [str(ffprobe), "-v", "error", "-select_streams", "v:0", "-show_entries", entries,
         "-of", "json", str(path)], check=True, capture_output=True, text=True,
    )
    return json.loads(result.stdout)


def main():
    candidate = Path(sys.executable).resolve().parents[2] / "rd4ad/bin/ffmpeg"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=HERE)
    parser.add_argument("--ffmpeg", default=str(candidate) if candidate.is_file() else shutil.which("ffmpeg"))
    args = parser.parse_args()
    output = args.output_dir.resolve()
    input_dir = output / "input"
    raw_dir = output / "frames/raw"
    boxed_dir = output / "frames/boxed"
    for folder in (input_dir, raw_dir, boxed_dir):
        folder.mkdir(parents=True, exist_ok=True)

    trace = json.loads(TRACE.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    runtime = manifest["runtime"]
    stride = runtime["pose_detect_stride"]
    if runtime["pose_mode"] != "lightweight" or stride != 5:
        raise RuntimeError("当前配置已经变化；请先核对演示的权重、输入尺寸和检测步长。")
    source = ROOT / trace["source"]
    if sha256(source) != trace["source_sha256"]:
        raise RuntimeError("源视频与已有切片的来源记录不一致。")
    pause_trace = next(item for item in trace["traces"] if item["mode"] == "pause")
    clip_record = pause_trace["files"][0]
    recorded_clip = ROOT / clip_record["saved_path"]
    webm = input_dir / "segment.webm"
    mp4 = input_dir / "segment.mp4"
    shutil.copy2(recorded_clip, webm)
    shutil.copy2(TRACE, input_dir / "segment-trace.json")
    shutil.copy2(MANIFEST, input_dir / "runtime-manifest.json")

    if not args.ffmpeg:
        raise RuntimeError("找不到 FFmpeg；请用 --ffmpeg 指定 Conda 环境中的可执行文件。")
    # 不 resolve 系统 Snap 包装器链接，否则 argv[0] 变成 snap，参数含义随之改变。
    ffmpeg = Path(args.ffmpeg).absolute()
    ffprobe = ffmpeg.with_name("ffprobe")
    # 与 slbridge/communication.py 的 convert_recording 参数保持一致。
    command = [str(ffmpeg), "-v", "fatal", "-xerror", "-y", "-i", str(webm),
               "-map", "0:v:0", "-an", "-t", "15.1", "-c:v", "libx264",
               "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
               "-threads", "2", str(mp4)]
    subprocess.run(command, check=True)
    clip_info = probe(ffprobe, mp4, frames=True)
    duration = float(clip_info["format"]["duration"])
    if not 0 < duration <= 15:
        raise RuntimeError(f"切片时长不符合当前服务约束：{duration}")
    # 这是浏览器录制的可变帧率视频，时间戳不能简单用帧号 / 平均 FPS 代替。
    timestamps = [float(frame["best_effort_timestamp_time"]) for frame in clip_info["frames"]]
    if len(timestamps) > runtime["max_video_frames"]:
        raise RuntimeError("转码后帧数超过当前服务 max_video_frames。")

    # 先导入 torch，为 ONNX Runtime 加载同一 Conda 环境的 CUDA/cuDNN 库。
    import torch
    import cv2
    import numpy as np
    import onnxruntime as ort

    sys.path.insert(0, str(ROOT / "models/model-support/uni_sign_source/demo/rtmlib-main"))
    import rtmlib
    from rtmlib import Wholebody, YOLOX

    detector = YOLOX(str(WEIGHTS),
                     model_input_size=Wholebody.MODE["lightweight"]["det_input_size"],
                     backend="onnxruntime", device="cuda")
    providers = detector.session.get_providers()
    if "CUDAExecutionProvider" not in providers:
        raise RuntimeError(f"本次演示要求 CUDA，但会话只启用了 {providers}")
    print(f"YOLOX ready; providers={providers}; decoded frames expected={len(timestamps)}", flush=True)

    def write_image(path, image):
        if not cv2.imwrite(str(path), image, [cv2.IMWRITE_JPEG_QUALITY, 93]):
            raise RuntimeError(f"无法保存图片：{path}")

    cap = cv2.VideoCapture(str(mp4))
    if not cap.isOpened():
        raise RuntimeError(f"OpenCV 无法打开切片：{mp4}")
    records = []
    boxes = None
    latest_detection = None
    comparisons = None
    detection_frames = []
    try:
        index = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            # 完全对应 RtmposeExtractor 的起始帧与检测框复用条件。
            detect_now = boxes is None or index % stride == 0
            if detect_now:
                boxes = detector(frame)
                latest_detection = index
            if index >= len(timestamps):
                raise RuntimeError("OpenCV 解码帧数超过 ffprobe 的逐帧记录。")
            timestamp = timestamps[index]
            marked = frame.copy()
            color = (70, 210, 40) if detect_now else (30, 175, 245)
            for box in boxes:
                x1, y1, x2, y2 = np.rint(box).astype(int)
                cv2.rectangle(marked, (x1, y1), (x2, y2), color, 3)
                cv2.putText(marked, "person", (max(0, x1), max(65, y1 - 10)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2, cv2.LINE_AA)
            status = "YOLOX" if detect_now else f"REUSED from #{latest_detection:04d}"
            cv2.rectangle(marked, (0, 0), (marked.shape[1], 50), (24, 30, 40), -1)
            cv2.putText(marked, f"#{index:04d} | {timestamp:.3f}s | {status}", (12, 33),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.70, (255, 255, 255), 2, cv2.LINE_AA)
            filename = f"frame_{index:04d}.jpg"
            write_image(raw_dir / filename, frame)
            write_image(boxed_dir / filename, marked)
            records.append({
                "frame_index": index, "clip_timestamp_seconds": timestamp,
                "detector_ran": detect_now, "box_from_frame_index": latest_detection,
                "boxes_xyxy": boxes.tolist(),
                "raw_image": str((raw_dir / filename).relative_to(output)),
                "boxed_image": str((boxed_dir / filename).relative_to(output)),
            })
            if detect_now:
                detection_frames.append(marked)
            if index == 0:
                prepared, ratio = detector.preprocess(frame)
                write_image(output / "model-input-416.jpg", prepared)
                comparisons = np.hstack([frame, marked])
                write_image(output / "before-after.jpg", comparisons)
            index += 1
            if index % 25 == 0:
                print(f"Saved {index} frames", flush=True)
    finally:
        cap.release()
    if len(records) != len(timestamps) or not records:
        raise RuntimeError(f"解码帧数与 ffprobe 不符：{len(records)} / {len(timestamps)}")

    # 总览只选真正运行了 YOLOX 的帧；完整结果仍保留所有帧。
    chosen = np.linspace(0, len(detection_frames) - 1, min(12, len(detection_frames)), dtype=int)
    tile = 360
    rows = (len(chosen) + 3) // 4
    overview = np.full((rows * tile + 60, tile * 4, 3), (245, 245, 245), dtype=np.uint8)
    cv2.putText(overview, "YOLOX-tiny | actual detection frames | green = person bbox", (18, 39),
                cv2.FONT_HERSHEY_SIMPLEX, 0.85, (35, 40, 50), 2, cv2.LINE_AA)
    for cell, choice in enumerate(chosen):
        row, column = divmod(cell, 4)
        overview[60 + row * tile:60 + (row + 1) * tile, column * tile:(column + 1) * tile] = (
            cv2.resize(detection_frames[choice], (tile, tile), interpolation=cv2.INTER_AREA))
    write_image(output / "overview.jpg", overview)
    save_json(output / "detections.json", records)
    det_indices = [record["frame_index"] for record in records if record["detector_ran"]]
    summary = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "purpose": "单切片 YOLOX 人物框可视化；不包含关键点提取、手语翻译或准确率评测。",
        "source_video": str(source.relative_to(ROOT)), "source_sha256": sha256(source),
        "source_video_info": probe(ffprobe, source),
        "slice": {"mode": "pause", "record": clip_record,
                  "region": pause_trace["region"], "webm_sha256": sha256(webm),
                  "webm_info": probe(ffprobe, webm), "converted_mp4_sha256": sha256(mp4),
                  "converted_info": {k: v for k, v in clip_info.items() if k != "frames"}},
        "model": {"name": "YOLOX-tiny", "weights": str(WEIGHTS.relative_to(ROOT)),
                  "sha256": sha256(WEIGHTS), "input_size_wh": [416, 416],
                  "backend": "onnxruntime", "active_providers": providers,
                  "provider_options": detector.session.get_provider_options(),
                  "rtmlib_source": rtmlib.__file__,
                  "output_signature": [{"name": value.name, "shape": value.shape}
                                       for value in detector.session.get_outputs()],
                  "bbox_selection": "RTMLib 原始后处理：仅保留面积最大的一个人物框。",
                  "confidence_note": "原始 YOLOX 接口只返回坐标，因此图片未编造置信度。"},
        "processing": {"decode": "cv2.VideoCapture.read，BGR，解码全部帧",
                       "detect_stride": stride, "decoded_frames": len(records),
                       "detection_calls": len(det_indices), "detection_frame_indices": det_indices,
                       "reused_box_frames": len(records) - len(det_indices),
                       "frames_with_person_box": sum(bool(record["boxes_xyxy"]) for record in records),
                       "timestamps": "ffprobe best_effort_timestamp_time，切片内时间，非原始视频精确帧时间",
                       "runtime_manifest_sha256": sha256(MANIFEST),
                       "conversion_command": command},
        "environment": {"python": sys.executable, "torch": torch.__version__,
                        "onnxruntime": ort.__version__, "opencv": cv2.__version__,
                        "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
                        "cuda_device_name": torch.cuda.get_device_name(0)},
        "script_sha256": sha256(__file__),
        "notes": ["浏览器已将整个识别区域绘制为 720x720 的新录制视频，所以帧数不等于原视频的 193 帧。",
                  "绿色为本帧实际运行 YOLOX；橙色为沿用此前的检测框。",
                  "overview.jpg 的 12 张图均为实际检测帧；全部逐帧记录见 detections.json。",
                  "此演示仅验证可以运行并展示人物框，不代表手语识别准确率或模型验收结果。"],
    }
    save_json(output / "summary.json", summary)
    print(json.dumps({"output": str(output), **summary["processing"]}, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
