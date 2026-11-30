"""Atlas layout (packing) and rendering (one atlas image per channel).

The layout is computed ONCE from the material sizes and is then reused to render every
channel, so all channel atlases share exactly the same regions by construction.

Slot geometry of every material (margin = padding + extrusion):

    +-----------------------------+  <- slot (what the packer reserves)
    |  padding (background)       |
    |   +---------------------+   |
    |   | extrusion (edge px) |   |
    |   |   +-------------+   |   |
    |   |   |   content   |   |   |  <- rect (the material's original pixels)
    |   |   +-------------+   |   |
    |   +---------------------+   |
    +-----------------------------+
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

import numpy as np

from .channels import BUILTIN_CHANNELS, Channel, sort_channels
from .material import Material
from .packer import Heuristic, PackingError, Rect, pack_rects
from .parallel import max_workers
from concurrent.futures import ThreadPoolExecutor

POWER_OF_TWO_SIZES = (64, 128, 256, 512, 1024, 2048, 4096, 8192)


@dataclass(frozen=True)
class AtlasSettings:
    width: int | None = None          # None = automatic (power of two)
    height: int | None = None
    padding: int = 2
    extrusion: int = 2
    heuristic: Heuristic | None = None  # None = try every heuristic, keep the tightest
    max_auto_size: int = 8192

    def __post_init__(self) -> None:
        for name in ("width", "height"):
            value = getattr(self, name)
            if value is not None and (not isinstance(value, int) or value <= 0):
                raise ValueError(f"{name} must be a positive integer or None")
        if self.padding < 0 or self.extrusion < 0:
            raise ValueError("padding and extrusion must be >= 0")

    @property
    def margin(self) -> int:
        return self.padding + self.extrusion


DIRECTIONS = ("horizontal", "vertical")
ALIGNMENTS = ("start", "center", "end")


@dataclass(frozen=True)
class GroupSpec:
    """Materials that must stay next to each other.

    The group is packed as ONE rigid block: members are laid out one after another along
    ``direction`` (in the given order) and aligned across it with ``align``.
    """

    name: str
    members: tuple[str, ...]
    direction: str = "horizontal"   # horizontal: side by side, vertical: stacked
    align: str = "start"            # start = top/left, center, end = bottom/right

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("A group needs a name")
        if len(self.members) < 2:
            raise ValueError(f"Group '{self.name}' needs at least two materials")
        if len(set(self.members)) != len(self.members):
            raise ValueError(f"Group '{self.name}' lists a material twice")
        if self.direction not in DIRECTIONS:
            raise ValueError(f"Unknown group direction '{self.direction}'")
        if self.align not in ALIGNMENTS:
            raise ValueError(f"Unknown group alignment '{self.align}'")


@dataclass(frozen=True)
class GroupPlacement:
    name: str
    rect: Rect                 # bounding box of the group's slots
    members: tuple[str, ...]
    direction: str
    align: str


@dataclass(frozen=True)
class Placement:
    name: str
    slot: Rect   # reserved area, including padding and extrusion
    rect: Rect   # the material's own pixels (identical in every channel atlas)
    group: str | None = None


@dataclass
class Layout:
    width: int
    height: int
    placements: dict[str, Placement]
    settings: AtlasSettings
    groups: dict[str, GroupPlacement] = field(default_factory=dict)

    def group_waste(self, name: str) -> float:
        """Fraction of a group's bounding box not covered by its members' slots."""
        g = self.groups[name]
        used = sum(self.placements[m].slot.area for m in g.members)
        return 1 - used / g.rect.area

    @property
    def occupancy(self) -> float:
        return sum(p.slot.area for p in self.placements.values()) / (self.width * self.height)

    @property
    def content_occupancy(self) -> float:
        return sum(p.rect.area for p in self.placements.values()) / (self.width * self.height)


@dataclass
class AtlasSet:
    layout: Layout
    images: dict[Channel, np.ndarray]
    warnings: list[str] = field(default_factory=list)

    @property
    def settings(self) -> AtlasSettings:
        return self.layout.settings

    @property
    def size(self) -> tuple[int, int]:
        return self.layout.width, self.layout.height


# --------------------------------------------------------------------------
# Layout
# --------------------------------------------------------------------------

def _candidate_sizes(settings: AtlasSettings, min_area: int, min_w: int, min_h: int) -> list[tuple[int, int]]:
    auto = [s for s in POWER_OF_TWO_SIZES if s <= settings.max_auto_size]
    widths = [settings.width] if settings.width else auto
    heights = [settings.height] if settings.height else auto
    candidates = [
        (w, h) for w in widths for h in heights
        if w >= min_w and h >= min_h and w * h >= min_area
    ]
    candidates.sort(key=lambda s: (s[0] * s[1], abs(s[0] - s[1]), s[0]))
    return candidates


def _validate_groups(groups: Sequence[GroupSpec], material_names: set[str]) -> set[str]:
    seen_groups: set[str] = set()
    grouped: set[str] = set()
    for g in groups:
        if g.name in seen_groups:
            raise ValueError(f"Duplicate group name '{g.name}'")
        seen_groups.add(g.name)
        for member in g.members:
            if member not in material_names:
                raise ValueError(f"Group '{g.name}' refers to an unknown material '{member}'")
            if member in grouped:
                raise ValueError(f"Material '{member}' is in more than one group")
            grouped.add(member)
    return grouped


def _group_geometry(group: GroupSpec, slot_size: dict[str, tuple[int, int]]):
    """Size of the rigid block and the offset of every member slot inside it."""
    sizes = [slot_size[m] for m in group.members]
    horizontal = group.direction == "horizontal"
    block_w = sum(w for w, _ in sizes) if horizontal else max(w for w, _ in sizes)
    block_h = max(h for _, h in sizes) if horizontal else sum(h for _, h in sizes)
    offsets: dict[str, tuple[int, int]] = {}
    cursor = 0
    for member, (w, h) in zip(group.members, sizes):
        cross = (block_h - h) if horizontal else (block_w - w)
        shift = {"start": 0, "center": cross // 2, "end": cross}[group.align]
        offsets[member] = (cursor, shift) if horizontal else (shift, cursor)
        cursor += w if horizontal else h
    return block_w, block_h, offsets


def plan_layout(
    materials: Sequence[Material],
    settings: AtlasSettings,
    groups: Sequence[GroupSpec] = (),
) -> Layout:
    """Pack every material once and return the shared layout.

    Each group is packed as a single rigid block, so its members always stay adjacent.
    """
    if not materials:
        raise ValueError("There are no materials to pack")
    names = [m.name for m in materials]
    if len(set(names)) != len(names):
        raise ValueError("Material names must be unique")
    grouped = _validate_groups(groups, set(names))

    margin = settings.margin
    slot_size = {m.name: (m.width + 2 * margin, m.height + 2 * margin) for m in materials}
    items: list[tuple[tuple[str, str], int, int]] = []
    blocks: dict[str, tuple[int, int, dict[str, tuple[int, int]]]] = {}
    for g in groups:
        blocks[g.name] = _group_geometry(g, slot_size)
        items.append((("group", g.name), blocks[g.name][0], blocks[g.name][1]))
    for name in names:
        if name not in grouped:
            items.append((("material", name), *slot_size[name]))

    min_area = sum(w * h for _, w, h in items)
    min_w = max(w for _, w, _ in items)
    min_h = max(h for _, _, h in items)

    candidates = _candidate_sizes(settings, min_area, min_w, min_h)
    heuristics = [settings.heuristic] if settings.heuristic else list(Heuristic)

    for width, height in candidates:
        best: dict | None = None
        best_extent = None
        for heuristic in heuristics:
            try:
                packed = pack_rects(items, width, height, heuristic)
            except PackingError:
                continue
            extent = max(r.right for r in packed.values()) * max(r.bottom for r in packed.values())
            if best is None or extent < best_extent:
                best, best_extent = packed, extent
        if best is not None:
            return _build_layout(width, height, best, materials, groups, slot_size, blocks, settings)

    if settings.width and settings.height:
        target = f"{settings.width}x{settings.height}"
    elif settings.width or settings.height:
        target = f"an atlas with fixed {'width' if settings.width else 'height'} " \
                 f"{settings.width or settings.height}"
    else:
        target = f"any power-of-two atlas up to {settings.max_auto_size}x{settings.max_auto_size}"
    raise PackingError(
        f"The materials do not fit in {target}. They need at least {min_area} px "
        f"(including padding/extrusion and group blocks). Use a larger atlas, a smaller margin, "
        f"fewer materials or smaller groups."
    )


def _build_layout(width, height, packed, materials, groups, slot_size, blocks, settings) -> Layout:
    margin = settings.margin
    slots: dict[str, Rect] = {}
    member_group: dict[str, str] = {}
    group_placements: dict[str, GroupPlacement] = {}
    for g in groups:
        block = packed[("group", g.name)]
        for member, (dx, dy) in blocks[g.name][2].items():
            w, h = slot_size[member]
            slots[member] = Rect(block.x + dx, block.y + dy, w, h)
            member_group[member] = g.name
        group_placements[g.name] = GroupPlacement(g.name, block, g.members, g.direction, g.align)
    for (kind, name), rect in packed.items():
        if kind == "material":
            slots[name] = rect
    placements = {
        m.name: Placement(m.name, slots[m.name], slots[m.name].inset(margin), member_group.get(m.name))
        for m in materials
    }
    return Layout(width, height, placements, settings, group_placements)


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------

def render_channel(
    channel: Channel,
    layout: Layout,
    materials: Sequence[Material],
    extrusion: int | None = None,
) -> np.ndarray:
    """Render the atlas of ONE channel using the shared layout.

    ``extrusion`` can be overridden (used by tests to prove that it never changes the
    content region); by default the layout's settings are used.
    """
    ext = layout.settings.extrusion if extrusion is None else extrusion
    if ext > layout.settings.margin:
        raise ValueError("extrusion cannot exceed the margin reserved by the layout")
    by_name = {m.name: m for m in materials}
    atlas = np.empty((layout.height, layout.width, 4), dtype=np.uint8)
    atlas[:] = channel.background_color
    for name, placement in layout.placements.items():
        tile = by_name[name].map_for(channel)
        if ext > 0:
            tile = np.pad(tile, ((ext, ext), (ext, ext), (0, 0)), mode="edge")
        r = placement.rect
        atlas[r.y - ext: r.bottom + ext, r.x - ext: r.right + ext] = tile
    return atlas


def render_atlases(layout: Layout, materials: Sequence[Material]) -> AtlasSet:
    """Render one atlas per channel (built-in or custom) that at least one material provides."""
    images: dict[Channel, np.ndarray] = {}
    warnings: list[str] = []
    for material in materials:
        warnings.extend(material.warnings)
    provided = {c for m in materials for c in m.maps}
    for channel in BUILTIN_CHANNELS:
        if channel not in provided:
            warnings.append(f"No material provides {channel.label}: that atlas was not generated")
    channels = sort_channels(provided)
    if channels:
        # One thread per channel: the heavy part is numpy copying, which releases the GIL.
        with ThreadPoolExecutor(max_workers=max_workers(len(channels))) as pool:
            rendered = list(pool.map(lambda c: render_channel(c, layout, materials), channels))
        images = dict(zip(channels, rendered))
        for channel in channels:
            for m in materials:
                if not m.has(channel):
                    warnings.append(
                        f"{m.name} has no {channel.label} map: its region holds the default value "
                        f"{channel.default_color[:3]}"
                    )
    return AtlasSet(layout, images, warnings)


def generate_atlases(
    materials: Sequence[Material],
    settings: AtlasSettings,
    groups: Sequence[GroupSpec] = (),
) -> AtlasSet:
    layout = plan_layout(materials, settings, groups)
    return render_atlases(layout, materials)
