"""Verify that moving the historical desktop scripts keeps their callers and data paths."""
import importlib
from pathlib import Path
import runpy
import sys
from types import ModuleType

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("name", ["train_model", "train_hand_model"])
def test_legacy_training_modules_share_code_and_keep_data_paths(name, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    old = importlib.import_module(f"app.{name}")
    current = importlib.import_module(f"legacy.app.{name}")
    assert old is current
    assert Path(old.SEQ_DIR).resolve() == ROOT / "data/sequences"
    assert Path(old.MODEL_FILE).resolve() == ROOT / "data/gestures/gesture_model.pkl"


@pytest.mark.parametrize("name", ["collect_data", "train_model", "train_hand_model", "legacy_desktop_app"])
def test_old_script_invokes_new_implementation(name, tmp_path, monkeypatch):
    # Keep historical scripts that use a camera, GUI or writable output out of this check.
    calls = []
    target = f"legacy.app.{name}"
    implementation = ModuleType(target)
    implementation.main = lambda: calls.append(Path.cwd())
    monkeypatch.setitem(sys.modules, target, implementation)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as stopped:
        runpy.run_path(str(ROOT / f"app/{name}.py"), run_name="__main__")
    assert stopped.value.code is None
    assert calls == [tmp_path]
