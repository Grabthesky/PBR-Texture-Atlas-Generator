"""Locate bundled data files, both from source and from a PyInstaller bundle."""

from __future__ import annotations

from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "assets"


def asset_path(name: str) -> Path:
    return ASSETS / name
