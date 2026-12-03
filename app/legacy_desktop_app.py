"""Compatibility entry point for :mod:`legacy.app.legacy_desktop_app`."""

from importlib import import_module as _import_module
from pathlib import Path as _Path
import sys as _sys


if not __package__:
    _sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))

_module = _import_module("legacy.app.legacy_desktop_app")
if __name__ == "__main__":
    raise SystemExit(_module.main())
_sys.modules[__name__] = _module
