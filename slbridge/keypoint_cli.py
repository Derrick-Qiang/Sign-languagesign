"""Compatibility import for :mod:`slbridge.clients.desktop.keypoint_cli`."""

from importlib import import_module as _import_module
import sys as _sys

if __name__ == "__main__":
    from slbridge.clients.desktop.keypoint_cli import main

    raise SystemExit(main())

_sys.modules[__name__] = _import_module("slbridge.clients.desktop.keypoint_cli")
