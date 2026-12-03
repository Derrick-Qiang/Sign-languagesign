"""Compatibility import for :mod:`slbridge.datasets.cecsl_cli`."""

from importlib import import_module as _import_module
import sys as _sys

if __name__ == "__main__":
    from slbridge.datasets.cecsl_cli import main

    raise SystemExit(main())

_sys.modules[__name__] = _import_module("slbridge.datasets.cecsl_cli")
