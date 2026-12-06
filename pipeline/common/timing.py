"""Wall-clock timing for the run record and the statistics rows.

Usage:

    timings = {}
    with timed(timings, "t_read_s"):
        red = read_window(...)
    with timed(timings, "t_read_s"):  # a second block adds to the same key
        nir = read_window(...)
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager


@contextmanager
def timed(timings: dict[str, float], key: str) -> Iterator[None]:
    """Add the seconds spent inside the block to timings[key], also when it raises."""
    start = time.perf_counter()
    try:
        yield
    finally:
        timings[key] = timings.get(key, 0.0) + (time.perf_counter() - start)
