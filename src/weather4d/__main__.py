"""python -m weather4d — launches the GUI."""

from __future__ import annotations

import sys

from .app import main  # noqa: E402 – std before relative is correct isort order

if __name__ == "__main__":
    sys.exit(main(sys.argv))
