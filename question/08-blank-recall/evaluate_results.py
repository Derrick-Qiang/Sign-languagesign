#!/usr/bin/env python3
"""Read the user reference only after the inference comparison has completed."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from experiments.p1.eval.metrics import wer_breakdown


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()
    import numpy as np
    run = args.run.resolve()
    manifest = json.loads((run / "manifest.json").read_text())
    if manifest.get("status") != "completed":
        raise ValueError("Inference must finish before reading the reference")
    reference_path = ROOT / "question/06-gloss-stability/user-gt-20261128/user-reference.json"
    reference = json.loads(reference_path.read_text())["reference_gloss"]
    rows = json.loads((run / "results.json").read_text())
    target_results = []
    for row in rows:
        if row["case"].startswith("target-"):
            prediction = row["published_gloss"]
            target_results.append(dict(case=row["case"], profile=row["profile"],
                prediction=prediction,
                **wer_breakdown(" ".join(reference), " ".join(prediction)),
                missing_reference_labels=[w for w in reference if w not in prediction],
                labels_absent_from_reference=[w for w in prediction if w not in reference]))

    checks = []
    for case in sorted({r["case"] for r in rows}):
        by_window = {}
        for row in (r for r in rows if r["case"] == case):
            folder = run / case / row["profile"]
            windows = json.loads((folder / "windows.json").read_text())
            with np.load(folder / "probabilities.npz", allow_pickle=False) as data:
                scores = data["probabilities"]
            if len(windows) != len(scores) or scores.shape[1] != 2001:
                raise ValueError("Missing windows or restricted class probabilities")
            non_eof = [(w, p) for w, p in zip(windows, scores) if not w["eos_padding"]]
            checks.append(dict(case=case, profile=row["profile"],
                non_eof_windows=len(non_eof),
                non_eof_raw_blank_top1=sum(int(p.argmax()) == 0 for _, p in non_eof)))
            for window, probability in zip(windows, scores):
                key = window["window_sha256"]
                if key in by_window and not np.array_equal(by_window[key], probability):
                    raise ValueError("Same model window changed scores across decoder profiles")
                by_window[key] = probability
    result = dict(reference_source=str(reference_path), reference_gloss=reference,
        target_results=target_results, common_window_checks=checks,
        shared_model_scores_bit_identical=True,
        scope="Three geometries of one previously seen target video; not three independent samples. No dataset-control reference was evaluated. Synthetic static is not real-camera negative validation. WER is not accuracy.",
        count_note="Inference field recovered_by_soft_blank counts final runs that ever used the compensation branch; it does not count newly recovered correct words relative to baseline.")
    (run / "evaluation.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for row in target_results:
        print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main()
