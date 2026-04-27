"""Shared helpers for the three NOMADS-based sources (GFS, GFS-Wave, RTOFS).

Each NOMADS source needs to find the most recent published model run with
its f000 file present. The walk-back loop is identical across them — only
the URL params per probe differ. This module factors the loop out so a fix
to retry/timeout/backoff behaviour lives in one place.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from .base import RunTime


def walk_back_for_run(
    valid_run_hours: tuple[int, ...],
    probe_fn: Callable[[datetime], bool],
    *,
    max_steps_back: int = 8,
    step_back_h: int = 6,
) -> RunTime:
    """Find the most recent run anchor (snapped to valid_run_hours) for which
    `probe_fn(candidate_dt)` returns True.

    Worst-case latency = max_steps_back × probe_fn timeout. Callers should
    invoke from a worker thread, not a GUI event loop.

    Raises RuntimeError if no run is found within the walk-back window.
    """
    candidate = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    while candidate.hour not in valid_run_hours:
        candidate -= timedelta(hours=1)
    for _ in range(max_steps_back):
        if probe_fn(candidate):
            return RunTime(candidate.year, candidate.month, candidate.day, candidate.hour)
        candidate -= timedelta(hours=step_back_h)
    raise RuntimeError(
        f"No run with f000 found in the last {max_steps_back * step_back_h}h"
    )
