import sys
from pathlib import Path


def pytest_configure():
    """Make `src/` importable as a top-level package root.

    The project code lives in `<repo>/src`, and most modules use absolute imports
    like `from domain...` or `from core...`.
    """

    repo_root = Path(__file__).resolve().parents[1]
    src = repo_root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))
