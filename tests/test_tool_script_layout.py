"""Regression checks for script entrypoints used by historical commands."""
from importlib import import_module, util
from pathlib import Path
import runpy
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
LEGACY = ROOT / "scripts" / "download_uni_sign.py"
CANONICAL = ROOT / "scripts" / "recognition" / LEGACY.name


@pytest.mark.parametrize("relative_cwd", [True, False])
def test_new_and_legacy_direct_paths_keep_cli_help(tmp_path, relative_cwd):
    cwd = ROOT if relative_cwd else tmp_path
    outputs = []
    for script in (LEGACY, CANONICAL):
        command = script.relative_to(cwd) if relative_cwd else script
        result = subprocess.run([sys.executable, str(command), "--help"], cwd=cwd,
                                capture_output=True, check=True, timeout=15)
        assert result.stdout.startswith(b"usage:")
        outputs.append(result.stdout)
    assert outputs[0] == outputs[1]


def test_legacy_package_and_flat_imports_share_state(monkeypatch):
    monkeypatch.syspath_prepend(str(LEGACY.parent))
    current = import_module("scripts.recognition.download_uni_sign")
    assert current is import_module("scripts.download_uni_sign")
    assert current is import_module("download_uni_sign")
    assert current.ROOT == ROOT


def test_old_script_path_supports_custom_runpy_and_spec_loaders():
    path = ROOT / "scripts" / "validate_realtime_pipeline.py"
    canonical = ROOT / "scripts" / "diagnostics" / path.name

    namespace = runpy.run_path(str(path))
    assert namespace["ROOT"] == ROOT
    assert Path(namespace["sha"].__code__.co_filename) == canonical

    spec = util.spec_from_file_location("tool_layout_probe", path)
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.ROOT == ROOT
    assert Path(module.sha.__code__.co_filename) == canonical


def test_old_module_cli_help_matches_canonical():
    argv = [sys.executable, "-m"]
    old = subprocess.run([*argv, "scripts.download_uni_sign", "--help"], cwd=ROOT,
                         capture_output=True, check=True, timeout=15)
    new = subprocess.run([*argv, "scripts.recognition.download_uni_sign", "--help"], cwd=ROOT,
                         capture_output=True, check=True, timeout=15)
    assert old.stdout == new.stdout
