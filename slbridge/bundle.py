"""Compatibility import for :mod:`slbridge.recognition.bundle`."""
from importlib import import_module
import sys

sys.modules[__name__] = import_module("slbridge.recognition.bundle")
