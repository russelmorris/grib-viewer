"""CLI entry: python -m weather4d.polars_io.w4d <src.w4d> <dst_dir>."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .w4d import convert_w4d_file


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="weather4d.polars_io.w4d")
    p.add_argument("src", type=Path, help="path to .w4d file")
    p.add_argument("dst", type=Path, help="output directory")
    args = p.parse_args(argv)
    convert_w4d_file(args.src, args.dst)
    print(f"wrote per-sail + combined + sail_winner to {args.dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
