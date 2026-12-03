"""Compatibility import for :mod:`slbridge.recognition.tfnet_export`."""
from importlib import import_module
import sys

if __name__ == "__main__":
    raise SystemExit(import_module("slbridge.recognition.tfnet_export").main())

sys.modules[__name__] = import_module("slbridge.recognition.tfnet_export")
