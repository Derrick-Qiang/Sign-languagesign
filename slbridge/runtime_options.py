"""Compatibility import for :mod:`slbridge.recognition.runtime_options`."""
from importlib import import_module
import sys

sys.modules[__name__] = import_module("slbridge.recognition.runtime_options")
