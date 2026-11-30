"""Synthetic PBR test materials.

Every material has a different resolution (non power-of-two, non-square) and a different
pattern. Each map carries four coloured/graded edge bands (a different value on every side),
a text label and a pattern, so any shift, flip, crop or swap between channels is obvious.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .channels import CHANNELS, Channel

BORDER = 4


@dataclass(frozen=True)
class SampleSpec:
    name: str
    size: tuple[int, int]          # (width, height)
    color: tuple[int, int, int]
    pattern: str                   # checker | stripes | rings | dots
    period: int


SAMPLE_SPECS = (
    SampleSpec("checker_red", (256, 256), (220, 50, 50), "checker", 32),
    SampleSpec("stripes_green", (320, 192), (50, 200, 80), "stripes", 16),
    SampleSpec("rings_blue", (128, 224), (60, 100, 235), "rings", 12),
    SampleSpec("dots_yellow", (200, 120), (235, 210, 50), "dots", 20),
)

_TAGS = {
    Channel.BASE_COLOR: "BASE",
    Channel.NORMAL: "NRM",
    Channel.ROUGHNESS: "ROUGH",
    Channel.METALLIC: "METAL",
}


def _grid(spec: SampleSpec):
    w, h = spec.size
    yy, xx = np.mgrid[0:h, 0:w]
    return xx, yy, w, h


def _mask(spec: SampleSpec) -> np.ndarray:
    xx, yy, w, h = _grid(spec)
    p = spec.period
    if spec.pattern == "checker":
        return ((xx // p + yy // p) % 2) == 0
    if spec.pattern == "stripes":
        return (((xx + yy) // p) % 2) == 0
    if spec.pattern == "rings":
        return ((np.hypot(xx - w / 2, yy - h / 2) // p) % 2) == 0
    if spec.pattern == "dots":
        return np.hypot(xx % p - p / 2, yy % p - p / 2) < p * 0.3
    raise ValueError(spec.pattern)


def _ramp(spec: SampleSpec) -> np.ndarray:
    """A 0..1 gradient whose direction depends on the pattern (so every material differs)."""
    xx, yy, w, h = _grid(spec)
    fx, fy = xx / max(w - 1, 1), yy / max(h - 1, 1)
    return {
        "checker": fx,
        "stripes": fy,
        "rings": (fx + fy) / 2,
        "dots": np.hypot(fx - 0.5, fy - 0.5) * 1.4,
    }[spec.pattern]


def _border(img: np.ndarray, top, right, bottom, left) -> None:
    t = BORDER
    img[:t, :] = top
    img[-t:, :] = bottom
    img[:, :t] = left
    img[:, -t:] = right


def _label(img: np.ndarray, lines: list[str], fg, bg) -> np.ndarray:
    pil = Image.fromarray(img)
    draw = ImageDraw.Draw(pil)
    font = ImageFont.load_default()
    x, y = BORDER + 4, BORDER + 4
    for line in lines:
        left, top, right, bottom = draw.textbbox((x, y), line, font=font)
        draw.rectangle((left - 2, top - 2, right + 2, bottom + 2), fill=bg)
        draw.text((x, y), line, fill=fg, font=font)
        y = bottom + 5
    return np.asarray(pil, dtype=np.uint8).copy()


def _gray_rgba(values: np.ndarray) -> np.ndarray:
    g = np.clip(np.rint(values), 0, 255).astype(np.uint8)
    return np.dstack([g, g, g, np.full_like(g, 255)])


def make_base_color(spec: SampleSpec) -> np.ndarray:
    xx, yy, w, h = _grid(spec)
    col = np.array(spec.color, dtype=np.float64)
    shade = 0.8 + 0.2 * (xx / max(w - 1, 1)) * (yy / max(h - 1, 1))
    rgb = np.where(_mask(spec)[..., None], col, col * 0.35) * shade[..., None]
    img = np.dstack([np.clip(np.rint(rgb), 0, 255).astype(np.uint8), np.full((h, w), 255, np.uint8)])
    _border(img, (255, 255, 255, 255), (255, 0, 255, 255), (0, 0, 0, 255), (0, 255, 255, 255))
    return _label(img, [spec.name, f"{_TAGS[Channel.BASE_COLOR]} {w}x{h}"], (255, 255, 255, 255), (0, 0, 0, 255))


def make_normal(spec: SampleSpec) -> np.ndarray:
    xx, yy, w, h = _grid(spec)
    height = Image.fromarray((_mask(spec) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2))
    height = np.asarray(height, dtype=np.float64) / 255.0
    gy, gx = np.gradient(height)
    n = np.dstack([-gx * 6.0, -gy * 6.0, np.ones_like(height)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    rgb = np.rint((n * 0.5 + 0.5) * 255).astype(np.uint8)
    img = np.dstack([rgb, np.full((h, w), 255, np.uint8)])
    # Bevelled frame: each side tilts its normal outwards (a physically meaningful normal map).
    _border(img, (128, 217, 218, 255), (217, 128, 218, 255), (128, 38, 218, 255), (38, 128, 218, 255))
    return _label(img, [spec.name, f"{_TAGS[Channel.NORMAL]} {w}x{h}"], (255, 255, 255, 255), (128, 128, 255, 255))


def make_roughness(spec: SampleSpec) -> np.ndarray:
    ramp = _ramp(spec)
    values = np.where(_mask(spec), 255 * (0.35 + 0.65 * ramp), 255 * (0.05 + 0.30 * ramp))
    img = _gray_rgba(values)
    _border(img, (255, 255, 255, 255), (190, 190, 190, 255), (100, 100, 100, 255), (0, 0, 0, 255))
    return _label(img, [spec.name, f"{_TAGS[Channel.ROUGHNESS]} {spec.size[0]}x{spec.size[1]}"],
                  (255, 255, 255, 255), (60, 60, 60, 255))


def make_metallic(spec: SampleSpec) -> np.ndarray:
    finer = replace(spec, period=max(4, spec.period // 2))
    img = _gray_rgba(np.where(_mask(finer), 255, 0))
    _border(img, (0, 0, 0, 255), (255, 255, 255, 255), (128, 128, 128, 255), (64, 64, 64, 255))
    return _label(img, [spec.name, f"{_TAGS[Channel.METALLIC]} {spec.size[0]}x{spec.size[1]}"],
                  (255, 255, 255, 255), (0, 0, 0, 255))


_MAKERS = {
    Channel.BASE_COLOR: make_base_color,
    Channel.NORMAL: make_normal,
    Channel.ROUGHNESS: make_roughness,
    Channel.METALLIC: make_metallic,
}


def build_sample_maps(spec: SampleSpec) -> dict[Channel, np.ndarray]:
    return {channel: _MAKERS[channel](spec) for channel in CHANNELS}


def generate_test_materials(out_dir: str | Path, specs=SAMPLE_SPECS) -> list[Path]:
    """Write ``<out_dir>/<material>/<material>_<Channel>.png`` for every sample material.

    Base Color is saved as RGBA, Normal as RGB and Roughness/Metallic as 8-bit grayscale,
    so the importer is exercised with several PNG modes.
    """
    out = Path(out_dir)
    written: list[Path] = []
    for spec in specs:
        folder = out / spec.name
        folder.mkdir(parents=True, exist_ok=True)
        for channel, arr in build_sample_maps(spec).items():
            if channel is Channel.BASE_COLOR:
                img = Image.fromarray(arr)
            elif channel is Channel.NORMAL:
                img = Image.fromarray(np.ascontiguousarray(arr[..., :3]))
            else:
                img = Image.fromarray(np.ascontiguousarray(arr[..., 0]))
            path = folder / f"{spec.name}_{channel.file_suffix}.png"
            img.save(path)
            written.append(path)
    return written
