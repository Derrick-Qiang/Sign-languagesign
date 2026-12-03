"""Compatibility import for :mod:`slbridge.recognition.export_onnx`."""
from importlib import import_module
import sys

if __name__ == "__main__":
    raise SystemExit(import_module("slbridge.recognition.export_onnx").main())

sys.modules[__name__] = import_module("slbridge.recognition.export_onnx")
