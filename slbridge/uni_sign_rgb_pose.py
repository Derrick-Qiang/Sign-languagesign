"""Compatibility import for :mod:`slbridge.recognition.uni_sign_rgb_pose`."""
from importlib import import_module
import sys

sys.modules[__name__] = import_module("slbridge.recognition.uni_sign_rgb_pose")
