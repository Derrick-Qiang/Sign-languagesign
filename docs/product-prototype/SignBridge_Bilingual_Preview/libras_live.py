"""Compatibility entry point for prototypes.learning.libras_live."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).absolute().parents[3]))

from prototypes.learning.libras_live import main, make_libras_live_router


if __name__ == '__main__':
    main()
