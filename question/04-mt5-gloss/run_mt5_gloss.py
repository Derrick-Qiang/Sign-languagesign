#!/usr/bin/env python3
"""独立文字输入探针：把用户提供的 Gloss 送入当前 Uni-Sign 内置 mT5。

这不是生产输入协议，也不是训练好的 Gloss2Text 接口。
使用 Conda 环境运行；默认隔离到物理 GPU 1，不连接或修改运行中的服务。
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time


ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
GLOSSES = ["房子", "找", "刚才", "是", "不是", "桌子", "这"]


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")


def digest(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--physical-gpu", default="1")
    parser.add_argument("--bundle", type=Path, default=ROOT / "artifacts/linux-runtime/unisign-pose")
    parser.add_argument("--output-dir", type=Path, default=HERE / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S"))
    args = parser.parse_args()
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    os.environ["CUDA_VISIBLE_DEVICES"] = args.physical_gpu
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    sys.path.insert(0, str(ROOT))

    import torch
    import transformers
    from slbridge.uni_sign import UniSignConfig, TorchUniSignRuntime
    from slbridge.uni_sign_assets import verify_file, verify_mt5_dir, all_checks_ok

    torch.set_num_threads(4)
    torch.manual_seed(0)
    config = UniSignConfig.from_bundle(args.bundle)
    input_text = " ".join(GLOSSES)
    save_json(output / "input.json", {
        "glosses": GLOSSES,
        "exact_text": input_text,
        "prompt": None,
        "pose_or_video_supplied": False,
        "mode": "out_of_protocol_text_input_probe",
    })
    print("Verifying current local checkpoint and mT5 assets...", flush=True)
    checkpoint_check = verify_file(config.checkpoint, expected_bytes=config.checkpoint_bytes,
                                   expected_sha256=config.checkpoint_sha256)
    mt5_checks = verify_mt5_dir(config.mt5_dir)
    save_json(output / "asset-checks.json", {
        "checkpoint": checkpoint_check.to_dict(),
        "mt5": {key: value.to_dict() for key, value in mt5_checks.items()},
    })
    if not checkpoint_check.ok or not all_checks_ok(mt5_checks):
        raise RuntimeError("Model asset verification failed")
    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise RuntimeError("The configured experiment requires CUDA with bfloat16 support")

    # Load the complete task checkpoint through the existing strict-key-checking
    # runtime. Thus mT5 uses the CSL-Daily task weights, not only google/mt5-base.
    runtime = TorchUniSignRuntime(config, device="cuda", dtype="bfloat16")
    print("Loading Uni-Sign CSL-Daily checkpoint on isolated GPU...", flush=True)
    runtime.load()
    tokenizer = runtime._tokenizer
    model = runtime._model.mt5_model
    encoded = tokenizer(input_text, return_tensors="pt", add_special_tokens=True)
    encoded = {key: value.to("cuda") for key, value in encoded.items()}
    generation_kwargs = {
        "num_beams": int(config.runtime.get("num_beams", 4)),
        "max_new_tokens": int(config.runtime.get("max_new_tokens", 100)),
        "do_sample": False,
        "return_dict_in_generate": True,
    }
    print(f"Exact text input: {input_text}", flush=True)
    torch.cuda.synchronize()
    started = time.perf_counter()
    with torch.inference_mode():
        generated = model.generate(**encoded, **generation_kwargs)
    torch.cuda.synchronize()
    generate_ms = (time.perf_counter() - started) * 1000
    input_ids = encoded["input_ids"].detach().cpu().tolist()[0]
    token_ids = generated.sequences.detach().cpu().tolist()[0]
    text = tokenizer.decode(token_ids, skip_special_tokens=True)
    result = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "out_of_protocol_text_input_probe",
        "production_pipeline_result": False,
        "input_text": input_text,
        "input_token_ids": input_ids,
        "input_tokens": tokenizer.convert_ids_to_tokens(input_ids),
        "output_text": text,
        "output_with_special_tokens": tokenizer.decode(token_ids, skip_special_tokens=False),
        "output_token_ids": token_ids,
        "output_tokens": tokenizer.convert_ids_to_tokens(token_ids),
        "generation_kwargs": generation_kwargs,
        "generate_ms": generate_ms,
        "checkpoint": str(config.checkpoint),
        "checkpoint_sha256": config.checkpoint_sha256,
        "model_revision": config.model_revision,
        "source_commit": config.source_commit,
        "script_sha256": digest(__file__),
        "bundle_manifest_sha256": digest(config.bundle_dir / "manifest.json"),
        "mt5_source": "task-finetuned mt5_model inside the fully loaded Uni-Sign checkpoint",
        "dtype": "bfloat16",
        "physical_gpu": args.physical_gpu,
        "gpu_name": torch.cuda.get_device_name(0),
        "torch_version": torch.__version__,
        "transformers_version": transformers.__version__,
        "python_executable": sys.executable,
        "load_details": runtime.load_details,
        "scope": "One requested word sequence; no reference text, no accuracy evaluation, no production changes.",
        "limitation": "Production Uni-Sign consumes pose-derived embeddings plus a task prefix, not Gloss text. This probe does not establish a usable Gloss2Text model.",
    }
    save_json(output / "result.json", result)
    (output / "result.txt").write_text(text + "\n", encoding="utf-8")
    print(json.dumps({"output_text": text, "output_dir": str(output), "generate_ms": generate_ms},
                     ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
