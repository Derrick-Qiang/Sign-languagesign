#!/usr/bin/env python3
"""Evaluate saved predictions after inference; references never reach the model."""
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from experiments.p1.eval.metrics import wer_breakdown

    reference_path = ROOT / "question/06-gloss-stability/user-gt-20261128/user-reference.json"
    reference = read(reference_path)["reference_gloss"]
    variants = [
        ("target-center-square-20261128", "Full-frame ROI: center square"),
        ("target-letterbox-20261128", "Full frame: letterbox"),
        ("target-upper-body-20261128", "Upper-body ROI: y=160..880"),
    ]
    evaluation = []
    fig, axes = plt.subplots(3, 1, figsize=(12, 10), sharex=True, sharey=True, constrained_layout=True)
    english = {"你": "ni / you", "房子": "fangzi / house", "人": "ren / person", "多少": "duoshao / how many"}
    source_hashes = set()
    for ax, (name, title) in zip(axes, variants):
        folder = HERE / name
        summary, manifest = read(folder / "summary.json"), read(folder / "manifest.json")
        source_hashes.add(manifest["video_sha256"])
        windows = read(folder / "repeat-01/windows.json")
        decisions = read(folder / "repeat-01/word-decisions.json")
        frames = read(folder / "repeat-01/frames.json")
        row = {
            "variant": name, "reference_gloss": reference,
            "geometry": manifest["geometry"], "roi_original_pixels": manifest.get("roi_original_pixels"),
            "video_sha256": manifest["video_sha256"], "pose_valid_frames": manifest["valid_pose_frames"],
            "source_frames": manifest["decoded_frames"], "repeats": len(summary["repeats"]),
            "published_gloss": summary["repeats"][0]["published_gloss"],
            "all_published_gloss_equal": summary["all_published_gloss_equal"],
            "all_probabilities_bit_identical": summary["all_probabilities_bit_identical"],
            "first_active_frame": next((f["index"] for f in frames if f["active"]), None),
            "active_frames": sum(f["active"] for f in frames),
            "performance_first_repeat": summary["repeats"][0],
            "target_decoder_events": {w: sum(e["gloss"]==w for e in decisions) for w in reference},
            "target_blocked_events": {w: sum(e["gloss"]==w and not e["forwarded"] for e in decisions) for w in reference},
            "raw_peak_windows": {},
            "scope": "Saved predictions evaluated retrospectively against user-supplied GT; one known clip, no independent/generalization claim.",
        }
        row["wer"] = wer_breakdown(" ".join(reference), " ".join(row["published_gloss"]))
        if name == "target-center-square-20261128":
            center = next(i for i,w in enumerate(windows) if w["anchor_frame"]==60)
            neighbors = windows[center-1:center+2]
            values = [w["watched"]["房子"]["probability"] for w in neighbors]
            row["house_vote_at_anchor_2s"] = {
                "anchor_frames": [w["anchor_frame"] for w in neighbors],
                "top_ids": [w["top_id"] for w in neighbors],
                "house_scores": values,
                "house_mean": sum(values)/len(values),
                "soft_blank_threshold": manifest["config"]["soft_blank_threshold"],
            }
        times = [w["anchor_time"] for w in windows]
        for word in reference:
            best = max(windows, key=lambda w: w["watched"][word]["probability"])
            row["raw_peak_windows"][word] = {
                "anchor_time": best["anchor_time"], "anchor_frame": best["anchor_frame"],
                "eos_padding": best["eos_padding"], "probability": best["watched"][word]["probability"],
                "rank_at_peak": best["watched"][word]["rank"],
            }
            ax.plot(times, [w["watched"][word]["probability"] for w in windows],
                    marker=".", linewidth=1.7, label=english.get(word, word))
        ax.plot(times, [w["blank_probability"] for w in windows], color="gray", linestyle="--", alpha=.65, label="blank")
        ax.set_title(title)
        ax.set_ylim(0, 1)
        ax.set_ylabel("Raw model score")
        ax.grid(alpha=.25)
        evaluation.append(row)
    assert len(source_hashes)==1
    axes[0].legend(ncol=5, fontsize=9, loc="upper right")
    axes[-1].set_xlabel("Window anchor time (s); not gesture boundary")
    fig.suptitle("Same 118-frame video, current SLRT weights and decoder\nRaw scores are not calibrated correctness probabilities", fontsize=13)
    fig.savefig(HERE / "target-score-curves.png", dpi=160)
    plt.close(fig)
    result = {
        "reference_source": str(reference_path.relative_to(ROOT)),
        "reference_source_sha256": hashlib.sha256(reference_path.read_bytes()).hexdigest(),
        "variants": evaluation,
        "replay_scope": "Original browser ROI/timing/JPEG bytes were not retained. These are explicit fixed-input geometry diagnostics, not exact reproductions of the old five sessions.",
        "limitation": "No Uni-Sign/mT5 inference or training, no threshold tuning, no held-out accuracy assessment.",
    }
    (HERE / "target-evaluation.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps([{"variant": r["variant"], "output": r["published_gloss"], "WER": r["wer"]["wer"], "repeats": r["repeats"]} for r in evaluation], ensure_ascii=False))


if __name__ == "__main__":
    main()
