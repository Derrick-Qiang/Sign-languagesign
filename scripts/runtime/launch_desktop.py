"""Run this checkout's desktop code with an externally selected Python runtime."""

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import sys
from pathlib import Path

from slbridge.desktop_cli import main

if __name__ == '__main__':
    raise SystemExit(main())
