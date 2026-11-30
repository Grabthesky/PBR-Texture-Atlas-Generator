"""PBR channel definitions, a user-extensible channel registry, and filename-based detection."""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

RGBA = tuple[int, int, int, int]


@dataclass(frozen=True)
class Channel:
    """One texture channel (Base Color, Normal, Ambient Occlusion, ...).

    Two channels are equal when their ``key`` is equal. The built-in channels are available
    as ``Channel.BASE_COLOR``, ``Channel.NORMAL``, ``Channel.ROUGHNESS`` and ``Channel.METALLIC``.
    """

    key: str
    label: str = field(default="", compare=False)
    file_suffix: str = field(default="", compare=False)
    # Value of the region of a material that lacks this channel.
    default_color: RGBA = field(default=(128, 128, 128, 255), compare=False)
    # Value of atlas pixels not covered by any material.
    background_color: RGBA = field(default=(0, 0, 0, 0), compare=False)
    # File-name words that identify the channel. "a_b" matches the two consecutive words a, b.
    keywords: tuple[str, ...] = field(default=(), compare=False)
    order: int = field(default=1000, compare=False)

    @property
    def value(self) -> str:  # kept for readability in metadata / older code
        return self.key

    @staticmethod
    def custom(
        label: str,
        keywords: Iterable[str] = (),
        default_color: RGBA = (255, 255, 255, 255),
        background_color: RGBA | None = None,
        file_suffix: str | None = None,
        include_name_keyword: bool = True,
    ) -> "Channel":
        label = label.strip()
        if not label:
            raise ValueError("The channel name cannot be empty")
        suffix = sanitize_suffix(file_suffix if file_suffix else label)
        if not suffix:
            raise ValueError("The file suffix must contain letters or digits")
        key = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_") or suffix.lower()
        words = ([key] if "_" in key else [key.replace("_", "")]) if include_name_keyword else []
        kws = tuple(dict.fromkeys(normalize_keyword(k) for k in [*keywords, *words] if normalize_keyword(k)))
        return Channel(
            key=key,
            label=label,
            file_suffix=suffix,
            default_color=tuple(default_color),  # type: ignore[arg-type]
            background_color=tuple(background_color if background_color is not None else default_color),  # type: ignore[arg-type]
            keywords=kws,
        )


def sanitize_suffix(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9\-]", "", text.strip())


def normalize_keyword(text: str) -> str:
    return re.sub(r"[\s\-]+", "_", text.strip().lower()).strip("_")


# Built-in channels (class attributes so existing code can keep writing Channel.NORMAL).
Channel.BASE_COLOR = Channel(
    "base_color", "Base Color", "BaseColor", (128, 128, 128, 255), (0, 0, 0, 0),
    ("basecolor", "base_color", "basecolour", "base_colour", "albedo", "alb", "diffuse", "diffuse_color",
     "diff", "color", "colour", "col", "bc", "base"), 0)
Channel.NORMAL = Channel(
    "normal", "Normal", "Normal", (128, 128, 255, 255), (128, 128, 255, 255),
    ("normal", "normals", "normalgl", "normaldx", "nrm", "nrml", "norm", "nor", "nm"), 1)
Channel.ROUGHNESS = Channel(
    "roughness", "Roughness", "Roughness", (255, 255, 255, 255), (255, 255, 255, 255),
    ("roughness", "rough", "rgh", "rou"), 2)
Channel.METALLIC = Channel(
    "metallic", "Metallic", "Metallic", (0, 0, 0, 255), (0, 0, 0, 255),
    ("metallic", "metalness", "metal", "mtl", "met"), 3)

BUILTIN_CHANNELS: tuple[Channel, ...] = (
    Channel.BASE_COLOR, Channel.NORMAL, Channel.ROUGHNESS, Channel.METALLIC)
CHANNELS = BUILTIN_CHANNELS  # backwards-compatible name: the four built-in channels

# Ready-made definitions offered by the "Add channel" dialog (all editable there).
CHANNEL_PRESETS: tuple[Channel, ...] = (
    Channel.custom("Ambient Occlusion", ("ao", "ambientocclusion", "ambient_occlusion", "occlusion", "occ"),
                   (255, 255, 255, 255), (255, 255, 255, 255), "AmbientOcclusion"),
    Channel.custom("Alpha", ("alpha", "opacity", "opac", "transparency"),
                   (255, 255, 255, 255), (0, 0, 0, 255), "Alpha"),
    Channel.custom("Height", ("height", "displacement", "disp", "bump"),
                   (128, 128, 128, 255), (128, 128, 128, 255), "Height"),
    Channel.custom("Emissive", ("emissive", "emission", "emit", "glow"),
                   (0, 0, 0, 255), (0, 0, 0, 255), "Emissive"),
    Channel.custom("Specular", ("specular", "spec"),
                   (128, 128, 128, 255), (128, 128, 128, 255), "Specular"),
)


def sort_channels(channels: Iterable[Channel]) -> list[Channel]:
    """Stable display/export order: built-ins first, then custom channels in creation order."""
    return sorted(set(channels), key=lambda c: (c.order, c.key))


class ChannelRegistry:
    """The channels known to a project: the four built-in ones plus user-defined ones."""

    def __init__(self) -> None:
        self._channels: list[Channel] = list(BUILTIN_CHANNELS)

    @property
    def channels(self) -> tuple[Channel, ...]:
        return tuple(self._channels)

    def is_builtin(self, channel: Channel) -> bool:
        return channel in BUILTIN_CHANNELS

    def get(self, key: str) -> Channel | None:
        return next((c for c in self._channels if c.key == key), None)

    def add(self, channel: Channel) -> Channel:
        """Register a custom channel (returns the stored channel, which carries its order)."""
        for other in self._channels:
            if other.key == channel.key or other.label.lower() == channel.label.lower():
                raise ValueError(f"A channel named '{other.label}' already exists")
            if other.file_suffix.lower() == channel.file_suffix.lower():
                raise ValueError(f"The file suffix '{channel.file_suffix}' is already used by '{other.label}'")
        stored = dataclasses.replace(channel, order=max(c.order for c in self._channels) + 1)
        self._channels.append(stored)
        return stored

    def update(self, old: Channel, new: Channel) -> Channel:
        """Replace the definition of ``old`` (same key, same position). Returns the stored channel.

        Built-in channels keep their name and file suffix; their keywords and colours can change.
        """
        if old not in self._channels:
            raise ValueError(f"Unknown channel '{old.label}'")
        current = next(c for c in self._channels if c == old)
        if self.is_builtin(current):
            new = dataclasses.replace(new, label=current.label, file_suffix=current.file_suffix)
        new = dataclasses.replace(new, key=current.key, order=current.order)
        for other in self._channels:
            if other == current:
                continue
            if other.label.lower() == new.label.lower():
                raise ValueError(f"A channel named '{other.label}' already exists")
            if other.file_suffix.lower() == new.file_suffix.lower():
                raise ValueError(f"The file suffix '{new.file_suffix}' is already used by '{other.label}'")
        self._channels = [new if c == current else c for c in self._channels]
        return new

    def restore(self, channels: Iterable[Channel]) -> list[str]:
        """Apply saved definitions: built-ins get their saved keywords/colours, custom ones are added.

        Returns warnings for entries that could not be applied (e.g. name clashes)."""
        warnings: list[str] = []
        for channel in channels:
            try:
                existing = self.get(channel.key)
                if existing is not None:
                    self.update(existing, channel)
                else:
                    self.add(channel)
            except ValueError as exc:
                warnings.append(f"Channel '{channel.label}' was not restored: {exc}")
        return warnings

    def remove(self, channel: Channel) -> None:
        if self.is_builtin(channel):
            raise ValueError("The built-in channels cannot be removed")
        self._channels = [c for c in self._channels if c != channel]

    def detect(self, filename: str | Path) -> "Detection":
        return detect_channel(filename, self._channels)


# --------------------------------------------------------------------------
# Detection
# --------------------------------------------------------------------------

# Tokens that may follow the channel keyword without being part of the material name.
_TRAILING_NOISE = {
    "map", "tex", "texture", "gl", "dx", "opengl", "directx",
    "k", "bit", "srgb", "linear", "raw",
}
# Subset of the noise that is removed from the material name when it follows the keyword.
_REMOVABLE_AFTER = {"map", "tex", "texture", "gl", "dx", "opengl", "directx"}

_TOKEN_RE = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")


@dataclass(frozen=True)
class Detection:
    material: str
    channel: Channel | None


def _clean_name(text: str) -> str:
    text = re.sub(r"[ _\-.]{2,}", "_", text)
    return text.strip(" _-.")


def _keyword_tables(channels: Iterable[Channel]):
    single: dict[str, Channel] = {}
    compound: dict[tuple[str, ...], Channel] = {}
    for channel in sorted(channels, key=lambda c: (c.order, c.key)):
        for kw in channel.keywords:
            parts = tuple(p for p in normalize_keyword(kw).split("_") if p)
            if len(parts) == 1:
                single.setdefault(parts[0], channel)
            elif parts:
                compound.setdefault(parts, channel)
    return single, compound


def detect_channel(filename: str | Path, channels: Iterable[Channel] = BUILTIN_CHANNELS) -> Detection:
    """Guess (material name, channel) from a file name.

    The channel keyword must be the last meaningful token of the stem
    (resolution / bit-depth tokens and ``map``/``gl``/``dx`` are ignored), e.g.
    ``Brick_BaseColor.png``, ``wood-nrm.jpg``, ``Rock_AO_2K.png``.
    """
    single, compound = _keyword_tables(channels)
    max_parts = max((len(k) for k in compound), default=1)
    stem = Path(filename).stem
    tokens = [(m.group().lower(), m.start(), m.end()) for m in _TOKEN_RE.finditer(stem)]

    i = len(tokens) - 1
    while i >= 0 and (tokens[i][0] in _TRAILING_NOISE or tokens[i][0].isdigit()):
        i -= 1
    if i < 0:
        return Detection(_clean_name(stem), None)

    channel: Channel | None = None
    first = i
    for n in range(min(max_parts, i + 1), 1, -1):
        key = tuple(t[0] for t in tokens[i - n + 1: i + 1])
        if key in compound:
            channel, first = compound[key], i - n + 1
            break
    if channel is None and tokens[i][0] in single:
        channel = single[tokens[i][0]]

    if channel is None:
        return Detection(_clean_name(stem), None)

    spans = [(tokens[first][1], tokens[i][2])]
    for tok in tokens[i + 1:]:
        if tok[0] in _REMOVABLE_AFTER:
            spans.append((tok[1], tok[2]))
    name = stem
    for start, end in sorted(spans, reverse=True):
        name = name[:start] + " " + name[end:]
    return Detection(_clean_name(name), channel)
