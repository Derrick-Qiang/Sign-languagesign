"""Optional, research-only animation assets and deterministic motion planning."""

from importlib import import_module as _import_module
import sys as _sys


# Keep importlib.resources callers working without duplicating assets in wheels.
web = _import_module("slbridge.web.animation")
web.communication = _import_module("slbridge.web.communication")
_sys.modules[f"{__name__}.web"] = web
_sys.modules[f"{__name__}.web.communication"] = web.communication
