"""Material: a named set of PBR maps that all share exactly one resolution."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from .channels import Channel, sort_channels


def _validate_map(name: str, channel: Channel, arr: np.ndarray) -> None:
    if arr.ndim != 3 or arr.shape[2] != 4 or arr.dtype != np.uint8:
        raise ValueError(f"{name}/{channel.label}: expected an RGBA uint8 array (H, W, 4)")
    if arr.shape[0] == 0 or arr.shape[1] == 0:
        raise ValueError(f"{name}/{channel.label}: empty image")


@dataclass
class Material:
    """All maps of a material have exactly ``size`` = (width, height).

    This is the invariant that lets every channel atlas share one layout: a material
    is packed ONCE, using ``size``, and every channel is written into that same region.
    """

    name: str
    size: tuple[int, int]
    maps: dict[Channel, np.ndarray]
    sources: dict[Channel, Path] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    resized_channels: set[Channel] = field(default_factory=set)

    @property
    def width(self) -> int:
        return self.size[0]

    @property
    def height(self) -> int:
        return self.size[1]

    def has(self, channel: Channel) -> bool:
        return channel in self.maps

    def missing_from(self, channels) -> list[Channel]:
        """Channels of ``channels`` that this material does not provide."""
        return [c for c in sort_channels(channels) if c not in self.maps]

    def map_for(self, channel: Channel) -> np.ndarray:
        """The map for ``channel``, or a default-filled array of the material size."""
        existing = self.maps.get(channel)
        if existing is not None:
            return existing
        filled = np.empty((self.height, self.width, 4), dtype=np.uint8)
        filled[:] = channel.default_color
        return filled

    @classmethod
    def from_maps(
        cls,
        name: str,
        maps: dict[Channel, np.ndarray],
        sources: dict[Channel, Path] | None = None,
        warnings: list[str] | None = None,
    ) -> "Material":
        if not maps:
            raise ValueError(f"Material '{name}' has no maps")
        for channel, arr in maps.items():
            _validate_map(name, channel, arr)

        # Reference size: the Base Color if present, otherwise the largest map.
        if Channel.BASE_COLOR in maps:
            ref = maps[Channel.BASE_COLOR]
        else:
            ref = max((maps[c] for c in sort_channels(maps)), key=lambda a: a.shape[0] * a.shape[1])
        height, width = ref.shape[:2]

        out_warnings = list(warnings or [])
        resized: set[Channel] = set()
        final: dict[Channel, np.ndarray] = {}
        for channel in sort_channels(maps):
            arr = maps[channel]
            if arr.shape[:2] != (height, width):
                resample = Image.BILINEAR if channel is Channel.NORMAL else Image.LANCZOS
                img = Image.fromarray(arr).resize((width, height), resample)
                arr = np.ascontiguousarray(np.asarray(img, dtype=np.uint8))
                resized.add(channel)
                out_warnings.append(
                    f"{name}/{channel.label}: resized from {maps[channel].shape[1]}x{maps[channel].shape[0]} "
                    f"to {width}x{height} so all channels share one region"
                )
            final[channel] = arr
        return cls(
            name=name,
            size=(width, height),
            maps=final,
            sources=dict(sources or {}),
            warnings=out_warnings,
            resized_channels=resized,
        )
