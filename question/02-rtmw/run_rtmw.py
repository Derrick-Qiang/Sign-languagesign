#!/usr/bin/env python3
"""用上一问的相同视频帧和人物框，运行 RTMW 并可视化 133 个关键点。

项目根目录运行：
    conda run -n signlanguage-bridge python question/02-rtmw/run_rtmw.py

只加载 RTMW 权重，不重复运行 YOLOX。输入为上一问的无损解码帧，
通过重新编码的 JPEG 哈希核对它与上一问保存的每一张原图对应。
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
PREVIOUS = ROOT / "question/01-yolox"
WEIGHTS = ROOT / "models/uni-sign/rtmlib-cache/hub/checkpoints/rtmw-dw-l-m_simcc-cocktail14_270e-256x192_20231122.onnx"
RTMLIB = ROOT / "models/model-support/uni_sign_source/demo/rtmlib-main"


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=HERE)
    parser.add_argument("--draw-threshold", type=float, default=0.3,
                        help="只影响画图；JSON/NPZ 始终保存所有原始关键点及分数")
    parser.add_argument("--detail-frame", type=int, default=25)
    args = parser.parse_args()
    if not 0 <= args.draw_threshold <= 1:
        raise ValueError("画图阈值须在 [0, 1] 内")
    output = args.output_dir.resolve()
    frames_dir = output / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    previous_summary = json.loads((PREVIOUS / "summary.json").read_text(encoding="utf-8"))
    detections_file = PREVIOUS / "detections.json"
    detections = json.loads(detections_file.read_text(encoding="utf-8"))
    clip = PREVIOUS / "input/segment.mp4"
    if sha256(clip) != previous_summary["slice"]["converted_mp4_sha256"]:
        raise RuntimeError("上一问的视频切片已经改变，无法确认是相同的输入帧。")
    if not 0 <= args.detail_frame < len(detections):
        raise ValueError("细节图帧号超出切片范围")

    # 先加载同一 Conda 环境内 torch 的 CUDA/cuDNN 库，再导入 ONNX Runtime。
    import torch
    import cv2
    import numpy as np
    import onnxruntime as ort

    sys.path.insert(0, str(RTMLIB))
    from rtmlib import RTMPose, draw_skeleton
    from rtmlib.visualization.skeleton.coco133 import coco133
    from rtmlib.tools.pose_estimation.pre_processings import bbox_xyxy2cs, top_down_affine

    # RTMPose 是项目使用的通用推理封装名；实际加载的模型为 RTMW。
    pose = RTMPose(str(WEIGHTS), model_input_size=(192, 256),
                  to_openpose=False, backend="onnxruntime", device="cuda")
    providers = pose.session.get_providers()
    if "CUDAExecutionProvider" not in providers:
        raise RuntimeError(f"本次要求使用 CUDA，但会话提供者为 {providers}")
    print(f"RTMW ready; providers={providers}; input frames={len(detections)}", flush=True)

    def write_image(path, image):
        if not cv2.imwrite(str(path), image, [cv2.IMWRITE_JPEG_QUALITY, 93]):
            raise RuntimeError(f"无法保存图片：{path}")

    def heading(image, text):
        image = image.copy()
        cv2.rectangle(image, (0, 0), (image.shape[1], 46), (24, 30, 40), -1)
        cv2.putText(image, text, (10, 31), cv2.FONT_HERSHEY_SIMPLEX,
                    0.65, (255, 255, 255), 2, cv2.LINE_AA)
        return image

    def detail_panel(image, points, scores, title):
        # 放大已经预测出的点及其对应原图区域，不做第二轮模型推理。
        height, width = image.shape[:2]
        visible = (scores >= args.draw_threshold) & np.isfinite(points).all(axis=1)
        visible &= (points[:, 0] >= 0) & (points[:, 0] < width)
        visible &= (points[:, 1] >= 0) & (points[:, 1] < height)
        panel = np.full((240, 360, 3), 235, dtype=np.uint8)
        if visible.any():
            lo = points[visible].min(axis=0)
            hi = points[visible].max(axis=0)
            margin = max(float((hi - lo).max()) * 0.20, 12)
            x1, y1 = np.maximum(np.floor(lo - margin), 0).astype(int)
            x2, y2 = np.minimum(np.ceil(hi + margin), [width, height]).astype(int)
            crop = image[y1:y2, x1:x2]
            ratio = min(360 / crop.shape[1], 196 / crop.shape[0])
            resized = cv2.resize(crop, (max(1, round(crop.shape[1] * ratio)),
                                        max(1, round(crop.shape[0] * ratio))),
                                 interpolation=cv2.INTER_CUBIC)
            top = 44 + (196 - resized.shape[0]) // 2
            left = (360 - resized.shape[1]) // 2
            panel[top:top + resized.shape[0], left:left + resized.shape[1]] = resized
        return heading(panel, title)

    cap = cv2.VideoCapture(str(clip))
    if not cap.isOpened():
        raise RuntimeError(f"无法打开上一问的切片：{clip}")
    records, all_points, all_scores, frame_digests = [], [], [], []
    detection_indices = [item["frame_index"] for item in detections if item["detector_ran"]]
    chosen = np.linspace(0, len(detection_indices) - 1, min(12, len(detection_indices)), dtype=int)
    preview_indices = [detection_indices[index] for index in chosen]
    previews = {}
    try:
        for index, prior in enumerate(detections):
            ok, frame = cap.read()
            if not ok or prior["frame_index"] != index:
                raise RuntimeError(f"解码帧序或数量与上一问不一致：frame {index}")
            encoded_ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 93])
            if not encoded_ok:
                raise RuntimeError("无法核对原始帧")
            jpeg_hash = hashlib.sha256(jpeg.tobytes()).hexdigest()
            if jpeg_hash != sha256(PREVIOUS / prior["raw_image"]):
                raise RuntimeError(f"第 {index} 帧与上一问原图不一致")
            frame_digests.append(hashlib.sha256(frame.tobytes()).hexdigest())
            boxes = np.asarray(prior["boxes_xyxy"], dtype=np.float32)
            if boxes.shape != (1, 4):
                raise RuntimeError(f"第 {index} 帧没有唯一的已保存人物框")
            points, scores = pose(frame, bboxes=boxes)
            if points.shape != (1, 133, 2) or scores.shape != (1, 133):
                raise RuntimeError(f"关键点输出形状异常：{points.shape}, {scores.shape}")
            if not np.isfinite(points).all() or not np.isfinite(scores).all():
                raise RuntimeError(f"第 {index} 帧关键点含 NaN/Inf")
            marked = draw_skeleton(frame.copy(), points, scores, openpose_skeleton=False,
                                   kpt_thr=args.draw_threshold, radius=2, line_width=2)
            title = f"#{index:04d} | {prior['clip_timestamp_seconds']:.3f}s | RTMW 133"
            labeled = heading(marked, title)
            write_image(frames_dir / f"frame_{index:04d}.jpg", labeled)
            if index in preview_indices:
                previews[index] = labeled
            if index == 0:
                write_image(output / "before-after.jpg",
                            np.hstack([heading(frame, "Original decoded frame #0000"), labeled]))
                center, scale = bbox_xyxy2cs(boxes[0], padding=1.25)
                model_input, _ = top_down_affine((192, 256), scale, center, frame)
                write_image(output / "model-input-192x256.jpg", model_input)
            if index == args.detail_frame:
                panels = [detail_panel(marked, points[0, lo:hi], scores[0, lo:hi], name)
                          for lo, hi, name in ((23, 91, "FACE / 68 points"),
                                               (91, 112, "LEFT HAND / 21 points"),
                                               (112, 133, "RIGHT HAND / 21 points"))]
                write_image(output / "details.jpg", np.hstack([labeled, np.vstack(panels)]))
            records.append({"frame_index": index,
                            "clip_timestamp_seconds": prior["clip_timestamp_seconds"],
                            "input_decoded_bgr_sha256": frame_digests[-1],
                            "previous_raw_jpeg_sha256": jpeg_hash,
                            "same_frame_verified": True,
                            "boxes_xyxy": prior["boxes_xyxy"],
                            "box_from_frame_index": prior["box_from_frame_index"],
                            "keypoints_xy": points.tolist(), "scores": scores.tolist(),
                            "visualization": f"frames/frame_{index:04d}.jpg"})
            all_points.append(points)
            all_scores.append(scores)
            if (index + 1) % 25 == 0:
                print(f"Saved {index + 1} / {len(detections)} frames", flush=True)
        if cap.read()[0]:
            raise RuntimeError("切片比上一问多出额外帧")
    finally:
        cap.release()

    overview = np.full((60 + 360 * ((len(preview_indices) + 3) // 4), 1440, 3), 245, dtype=np.uint8)
    cv2.putText(overview, "RTMW | same frames as YOLOX overview | body, face, hands", (18, 39),
                cv2.FONT_HERSHEY_SIMPLEX, 0.85, (35, 40, 50), 2, cv2.LINE_AA)
    for cell, index in enumerate(preview_indices):
        row, col = divmod(cell, 4)
        overview[60 + row * 360:60 + (row + 1) * 360, col * 360:(col + 1) * 360] = (
            cv2.resize(previews[index], (360, 360), interpolation=cv2.INTER_AREA))
    write_image(output / "overview.jpg", overview)
    np.savez_compressed(output / "keypoints.npz", keypoints=np.stack(all_points), scores=np.stack(all_scores),
                        frame_indices=np.arange(len(records)),
                        timestamps_seconds=np.array([item["clip_timestamp_seconds"] for item in records]),
                        boxes_xyxy=np.array([item["boxes_xyxy"] for item in records], dtype=np.float32))
    schema = {"layout": "COCO-WholeBody 133, to_openpose=False",
              "coordinate_system": "720x720 原始解码图上的像素坐标 (x,y)，未归一化",
              "parts": {"body": [0, 17], "feet": [17, 23], "face": [23, 91],
                        "left_hand": [91, 112], "right_hand": [112, 133]},
              "part_ranges": "Python 左闭右开索引；左右按人物自身解剖学方向",
              "names": [coco133["keypoint_info"][index]["name"] for index in range(133)]}
    save_json(output / "keypoints.json", {"schema": schema, "frames": records})
    summary = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "purpose": "同一切片的 RTMW 关键点可视化，不做翻译或质量评测",
        "input": {"video": str(clip.relative_to(ROOT)), "sha256": sha256(clip),
                  "detections": str(detections_file.relative_to(ROOT)),
                  "detections_sha256": sha256(detections_file),
                  "frame_count": len(records), "same_frame_jpeg_hash_matches": len(records),
                  "box_mode": "saved_yolox_boxes", "yolox_calls_this_run": 0,
                  "source_summary_sha256": sha256(PREVIOUS / "summary.json")},
        "model": {"name": "RTMW", "weights": str(WEIGHTS.relative_to(ROOT)), "sha256": sha256(WEIGHTS),
                  "wrapper": "rtmlib.RTMPose", "input_size_wh": [192, 256],
                  "bbox_padding": 1.25, "to_openpose": False,
                  "backend": "onnxruntime", "providers": providers,
                  "wrapper_source_sha256": sha256(RTMLIB / "rtmlib/tools/pose_estimation/rtmpose.py")},
        "output": {"rtmw_calls": len(records), "keypoints_shape": list(np.stack(all_points).shape),
                   "scores_shape": list(np.stack(all_scores).shape), "schema": schema,
                   "drawing_threshold": args.draw_threshold, "detail_frame": args.detail_frame,
                   "overview_frame_indices": preview_indices,
                   "drawing_note": "仅分数达到阈值的点及连线会画出；原始 133 点和分数完整保留"},
        "environment": {"python": sys.executable, "torch": torch.__version__,
                        "onnxruntime": ort.__version__, "opencv": cv2.__version__,
                        "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
                        "cuda_device_name": torch.cuda.get_device_name(0)},
        "script_sha256": sha256(__file__),
    }
    save_json(output / "summary.json", summary)
    print(json.dumps({"output": str(output), "frames": len(records),
                      "same_input_frames_verified": len(records), "keypoints_per_frame": 133,
                      "providers": providers}, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
