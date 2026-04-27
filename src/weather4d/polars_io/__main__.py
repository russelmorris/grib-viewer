"""CLI entry. Two equivalent invocations:
- python -m weather4d.polars_io       <src.w4d> <dst_dir>
- python -m weather4d.polars_io.w4d   <src.w4d> <dst_dir>
"""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

from .w4d import convert_w4d_file


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="weather4d.polars_io")
    p.add_argument("src", type=Path, help="path to .w4d file")
    p.add_argument("dst", type=Path, help="output directory")
    args = p.parse_args(argv)
    try:
        convert_w4d_file(args.src, args.dst)
    except FileNotFoundError as e:
        print(f"error: source file not found: {e.filename}", file=sys.stderr)
        return 2
    except zipfile.BadZipFile as e:
        print(f"error: not a valid .w4d (zip) file: {args.src} ({e})", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"error: malformed .w4d: {e}", file=sys.stderr)
        return 2
    print(f"wrote per-sail + combined + sail_winner to {args.dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
