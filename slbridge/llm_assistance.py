"""Compatibility alias for :mod:`slbridge.realtime.llm_assistance`."""
from importlib import import_module as _import_module
import sys as _sys

_sys.modules[__name__] = _import_module("slbridge.realtime.llm_assistance")
