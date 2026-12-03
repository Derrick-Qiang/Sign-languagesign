"""Compatibility entry point for prototypes.learning.prepare."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).absolute().parents[3]))

from prototypes.learning.prepare import main


if __name__ == '__main__':
    main()
