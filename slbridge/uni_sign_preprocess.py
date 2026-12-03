"""Compatibility import for :mod:`slbridge.recognition.uni_sign_preprocess`."""
from importlib import import_module
import sys

sys.modules[__name__] = import_module("slbridge.recognition.uni_sign_preprocess")
