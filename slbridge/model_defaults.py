"""Compatibility import for :mod:`slbridge.recognition.model_defaults`."""
from importlib import import_module
import sys

sys.modules[__name__] = import_module("slbridge.recognition.model_defaults")
