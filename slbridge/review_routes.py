"""Compatibility alias for :mod:`slbridge.product.review_routes`."""
from importlib import import_module as _import_module
import sys as _sys

_sys.modules[__name__] = _import_module("slbridge.product.review_routes")
