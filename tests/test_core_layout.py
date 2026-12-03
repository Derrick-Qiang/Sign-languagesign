"""Exercise recently moved modules through callers that still use old paths."""
import importlib
import pickle
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize(("legacy", "canonical"), [
    ("api", "transport.http.api"),
    ("job_runner", "transport.http.job_runner"),
    ("sources", "capture.sources"),
    ("keypoints", "capture.keypoints"),
    ("session", "capture.session"),
    ("desktop_cli", "clients.desktop.desktop_cli"),
    ("training", "datasets.training"),
    ("features", "datasets.features"),
])
def test_legacy_modules_share_canonical_objects(legacy, canonical):
    current = importlib.import_module(f"slbridge.{canonical}")
    old = importlib.import_module(f"slbridge.{legacy}")
    assert old is current
    assert getattr(importlib.import_module("slbridge"), legacy) is current


def test_legacy_pickle_global_names_resolve_to_canonical_classes():
    from slbridge.capture.sources import FramePacket
    from slbridge.datasets.training import TrainConfig

    assert pickle.loads(b"cslbridge.sources\nFramePacket\n.") is FramePacket
    assert pickle.loads(b"cslbridge.training\nTrainConfig\n.") is TrainConfig


@pytest.mark.parametrize("module", ["api_cli", "desktop_cli", "keypoint_cli", "cecsl_cli"])
def test_legacy_module_cli_runs(module, tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("PYTHONPATH", str(root))
    result = subprocess.run(
        [sys.executable, "-m", f"slbridge.{module}", "--help"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "usage:" in result.stdout.lower()


def test_training_provenance_can_see_moved_code():
    from slbridge.datasets.training import _provenance

    sources = _provenance()["core_files"]
    assert "datasets/training.py" in sources
    assert "recognition/models.py" in sources
    assert "capture/media.py" in sources


def test_mediapipe_source_still_matches_published_bundle_provenance():
    from hashlib import sha256

    from slbridge.capture import media

    # The published mediapipe225_rgb_v1 bundles compare this exact file digest.
    assert sha256(Path(media.__file__).read_bytes()).hexdigest() == (
        "a08ed4a430c08b473405b5ebc9d081c2f3a14d5ea707cd3026cd7b44b0c4a3f2"
    )


@pytest.mark.parametrize(("legacy", "canonical", "asset"), [
    ("slbridge.animation.web", "slbridge.web.animation", "index.html"),
    ("slbridge.animation.web.communication", "slbridge.web.communication", "shell.html"),
])
def test_legacy_frontend_resource_packages(legacy, canonical, asset):
    from importlib.resources import files

    assert importlib.import_module(legacy) is importlib.import_module(canonical)
    assert files(legacy).joinpath(asset).read_bytes() == files(canonical).joinpath(asset).read_bytes()
