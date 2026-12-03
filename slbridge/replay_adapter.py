"""Compatibility import for :mod:`slbridge.recognition.replay_adapter`."""
from importlib import import_module
import sys

sys.modules[__name__] = import_module("slbridge.recognition.replay_adapter")
