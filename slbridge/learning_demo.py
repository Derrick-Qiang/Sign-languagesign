"""Compatibility entry point for :mod:`slbridge.product.learning_demo`."""
from importlib import import_module as _import_module
import sys as _sys


_module = _import_module("slbridge.product.learning_demo")
if __name__ == "__main__":
    raise SystemExit(_module.main())
_sys.modules[__name__] = _module
