"""Compatibility entry point for prototypes.learning.serve."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).absolute().parents[3]))

from prototypes.learning.paths import DEFAULT_PROJECT_ROOT, LearningPaths
from prototypes.learning.serve import create_app, main


def __getattr__(name):
    if name == 'app':
        # Keep the previous "uvicorn serve:app" invocation working.
        app = create_app(LearningPaths(project_root=DEFAULT_PROJECT_ROOT))
        globals()[name] = app
        return app
    raise AttributeError(name)


if __name__ == '__main__':
    main()
