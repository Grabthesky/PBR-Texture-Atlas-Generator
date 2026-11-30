"""Tiny helper: how many threads to use for I/O- and numpy-bound work (both release the GIL)."""

from __future__ import annotations

import os


def max_workers(jobs: int) -> int:
    return max(1, min(jobs, 8, os.cpu_count() or 2))
