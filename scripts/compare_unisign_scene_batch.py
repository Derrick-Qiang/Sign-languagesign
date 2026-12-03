"""Compatibility command and import for :mod:`scripts.diagnostics.compare_unisign_scene_batch`."""
import sys as _sys
from pathlib import Path as _Path

if not __package__:
    _sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))

from scripts._entry import forward_legacy as _forward_legacy

_forward_legacy(globals(), "scripts.diagnostics.compare_unisign_scene_batch")
