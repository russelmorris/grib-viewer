"""python -m weather4d — launches the GUI."""

from __future__ import annotations

import faulthandler
import logging
import sys

# Suppress cfgrib's noisy per-variable "skipping" tracebacks. ECMWF Open
# Data files pack multiple typeOfLevel values in one GRIB and cfgrib logs a
# DatasetBuildError stack trace for every variable it can't merge — alarming
# in a tail-of-log view despite being completely benign (the variables we
# need are still read).
logging.getLogger("cfgrib.dataset").setLevel(logging.CRITICAL)
logging.getLogger("cfgrib.messages").setLevel(logging.CRITICAL)
# Some cfgrib backends route via the root logger too; silence the "skipping
# corrupted Message" stack-traces emitted from gribapi.
logging.getLogger("cfgrib").setLevel(logging.CRITICAL)

# Print a Python traceback on segfault/abort. Critical for diagnosing
# eccodes/matplotlib crashes that would otherwise produce a silent exit.
# When bundled by PyInstaller with console=False, sys.stderr is None, so
# we fall back to a log file in the user's config dir.
if sys.stderr is not None:
    faulthandler.enable()
else:
    try:
        from pathlib import Path as _P
        import platformdirs as _pd
        _log_dir = _P(_pd.user_log_dir("weather4d", appauthor=False))
        _log_dir.mkdir(parents=True, exist_ok=True)
        _fh = open(_log_dir / "faulthandler.log", "a", encoding="utf-8")
        faulthandler.enable(file=_fh)
    except Exception:
        pass  # last resort — without faulthandler, just don't crash here

from weather4d.app import main  # noqa: E402  (absolute import — PyInstaller compatible)

if __name__ == "__main__":
    sys.exit(main(sys.argv))
