"""Unexpected-error logging. A packaged, windowless application has no console, so a crash would be
invisible: every uncaught exception is appended to ``error.log`` in the configuration folder."""

from __future__ import annotations

import platform
import sys
import traceback
from datetime import datetime
from pathlib import Path

from . import __version__
from .core.persistence import config_dir

LOG_NAME = "error.log"
MAX_LOG_BYTES = 512 * 1024


def format_exception(exc_type, exc, tb) -> str:
    return "".join(traceback.format_exception(exc_type, exc, tb))


def log_exception(exc_type, exc, tb, directory: Path | None = None) -> Path:
    """Append a report to error.log (the file is trimmed when it grows too big). Returns its path."""
    folder = directory or config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / LOG_NAME
    header = (f"=== {datetime.now().isoformat(timespec='seconds')} | PBR Atlas Generator {__version__} | "
              f"Python {platform.python_version()} | {platform.platform()} ===\n")
    entry = header + format_exception(exc_type, exc, tb) + "\n"
    previous = ""
    if path.exists():
        previous = path.read_text(encoding="utf-8", errors="replace")[-MAX_LOG_BYTES:]
    path.write_text(previous + entry, encoding="utf-8")
    return path


def install_excepthook(show_dialog=None) -> None:
    """Route uncaught exceptions to the log (and, if given, to ``show_dialog(text, log_path)``)."""

    def hook(exc_type, exc, tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        try:
            path = log_exception(exc_type, exc, tb)
            if show_dialog is not None:
                show_dialog(format_exception(exc_type, exc, tb), path)
        except Exception:  # the error handler itself must never raise
            try:
                sys.__excepthook__(exc_type, exc, tb)
            except Exception:
                pass

    sys.excepthook = hook
