"""Compatibility import for :mod:`slbridge.capture.keypoint_recording`."""

from importlib import import_module as _import_module
import sys as _sys

_sys.modules[__name__] = _import_module("slbridge.capture.keypoint_recording")
