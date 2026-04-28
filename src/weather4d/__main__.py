"""python -m weather4d — launches the GUI."""

from __future__ import annotations

import faulthandler
import sys

# Print a Python traceback on segfault/abort. Critical for diagnosing
# eccodes/matplotlib crashes that would otherwise produce a silent exit.
faulthandler.enable()

from .app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv))
