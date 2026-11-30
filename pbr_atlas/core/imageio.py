"""Image loading: every image becomes an RGBA uint8 numpy array of shape (H, W, 4)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

SUPPORTED_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".tga", ".bmp", ".tif", ".tiff", ".webp"})

_SIXTEEN_BIT_MODES = {"I;16", "I;16L", "I;16B", "I;16N", "I"}


def is_supported_image(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_EXTENSIONS


def load_rgba(path: str | Path) -> tuple[np.ndarray, list[str]]:
    """Load an image as RGBA uint8. Returns (pixels, warnings)."""
    warnings: list[str] = []
    with Image.open(path) as img:
        img.load()
        if img.mode in _SIXTEEN_BIT_MODES:
            raw = np.asarray(img).astype(np.float64)
            raw = np.clip(raw, 0, 65535)
            gray = np.rint(raw / 257.0).astype(np.uint8)
            rgba = np.dstack([gray, gray, gray, np.full_like(gray, 255)])
            warnings.append(f"{Path(path).name}: 16-bit image reduced to 8 bits per channel")
        else:
            rgba = np.array(img.convert("RGBA"), dtype=np.uint8)
    return np.ascontiguousarray(rgba), warnings
