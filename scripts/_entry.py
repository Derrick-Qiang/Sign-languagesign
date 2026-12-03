"""Checkout root and compatibility dispatch shared by repository tools."""
from importlib import import_module
from pathlib import Path
import sys


REPO_ROOT = Path(__file__).resolve().parents[1]


def forward_legacy(namespace, target):
    """Preserve module identity on imports and script semantics when executed."""
    name = namespace["__name__"]
    stem = target.rsplit(".", 1)[-1]
    if name in {stem, f"scripts.{stem}"}:
        registered = sys.modules.get(name)
        if registered is not None and registered.__dict__ is namespace:
            sys.modules[name] = import_module(target)
            return

    # For direct execution, -m, runpy, and caller-defined module specs, retain
    # the caller's name and globals while compiling the actual source file.
    source = REPO_ROOT.joinpath(*target.split(".")).with_suffix(".py")
    namespace["__file__"] = str(source)
    namespace["__package__"] = target.rsplit(".", 1)[0]
    exec(compile(source.read_bytes(), str(source), "exec"), namespace)
