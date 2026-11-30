"""Independent verification of a generated AtlasSet against its source materials.

These checks do not trust the packer: they inspect the atlas pixels and the geometry.
They are used by the automated tests and by the application after every generation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

import numpy as np

from .atlas import AtlasSet
from .channels import Channel, sort_channels
from .material import Material


@dataclass
class CheckResult:
    name: str
    passed: bool
    details: list[str] = field(default_factory=list)


@dataclass
class VerificationReport:
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(c.passed for c in self.checks)

    def format(self) -> str:
        lines = []
        for check in self.checks:
            lines.append(f"[{'PASS' if check.passed else 'FAIL'}] {check.name}")
            lines.extend(f"        - {d}" for d in check.details[:10])
            if len(check.details) > 10:
                lines.append(f"        ... and {len(check.details) - 10} more")
        return "\n".join(lines)


def expected_slot_pixels(tile: np.ndarray, channel: Channel, padding: int, extrusion: int) -> np.ndarray:
    """What the whole slot of a material must contain: background + extrusion + content."""
    h, w = tile.shape[:2]
    margin = padding + extrusion
    canvas = np.empty((h + 2 * margin, w + 2 * margin, 4), dtype=np.uint8)
    canvas[:] = channel.background_color
    body = np.pad(tile, ((extrusion, extrusion), (extrusion, extrusion), (0, 0)), mode="edge") if extrusion else tile
    canvas[padding: padding + body.shape[0], padding: padding + body.shape[1]] = body
    return canvas


def _present_channels(atlas: AtlasSet) -> list[Channel]:
    return sort_channels(atlas.images)


def verify_atlas_set(atlas: AtlasSet, materials: Sequence[Material]) -> VerificationReport:
    layout = atlas.layout
    settings = layout.settings
    by_name = {m.name: m for m in materials}
    report = VerificationReport()
    channels = _present_channels(atlas)

    # 1. Every material has exactly one placement and every atlas has the same size.
    details = []
    if set(by_name) != set(layout.placements):
        details.append("placements and materials do not match")
    for channel in channels:
        shape = atlas.images[channel].shape
        if shape != (layout.height, layout.width, 4):
            details.append(f"{channel.label} atlas has shape {shape}, expected {(layout.height, layout.width, 4)}")
    report.checks.append(CheckResult("All channel atlases have the same dimensions", not details, details))

    # 2. Region dimensions identical across channels (and equal to the placement).
    details = []
    for name, placement in layout.placements.items():
        material = by_name.get(name)
        if material is None:
            continue
        if (placement.rect.w, placement.rect.h) != material.size:
            details.append(f"{name}: region {placement.rect.w}x{placement.rect.h} != material {material.width}x{material.height}")
        for channel, arr in material.maps.items():
            if arr.shape[:2] != (placement.rect.h, placement.rect.w):
                details.append(f"{name}/{channel.label}: map {arr.shape[1]}x{arr.shape[0]} != region "
                               f"{placement.rect.w}x{placement.rect.h}")
    report.checks.append(CheckResult("Every map has the same region dimensions", not details, details))

    # 3. Bounds and overlaps (geometric and by pixel ownership).
    details = []
    owner = np.zeros((layout.height, layout.width), dtype=np.uint16)
    for name, p in layout.placements.items():
        if p.slot.x < 0 or p.slot.y < 0 or p.slot.right > layout.width or p.slot.bottom > layout.height:
            details.append(f"{name}: slot outside the atlas")
            continue
        owner[p.slot.slices] += 1
    if owner.max(initial=0) > 1:
        details.append(f"{int((owner > 1).sum())} pixels are claimed by more than one material")
    names = list(layout.placements)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = layout.placements[names[i]], layout.placements[names[j]]
            if a.slot.intersects(b.slot) or a.rect.intersects(b.rect):
                details.append(f"{names[i]} overlaps {names[j]}")
    report.checks.append(CheckResult("No material overlaps another or leaves the atlas", not details, details))

    # 4. Content is pixel-identical to the source at the SAME coordinates in every channel.
    details = []
    for name, p in layout.placements.items():
        material = by_name.get(name)
        if material is None:
            continue
        for channel in channels:
            region = atlas.images[channel][p.rect.slices]
            if not np.array_equal(region, material.map_for(channel)):
                diff = int((region != material.map_for(channel)).any(axis=2).sum())
                details.append(f"{name}/{channel.label}: {diff} pixels differ at {p.rect.to_dict()}")
    report.checks.append(CheckResult("Content is lossless and identical in every channel", not details, details))

    # 5. Margin geometry: padding/extrusion exactly as configured, content inset by margin.
    details = []
    for name, p in layout.placements.items():
        material = by_name.get(name)
        if material is None:
            continue
        if p.rect != p.slot.inset(settings.margin):
            details.append(f"{name}: content region is not the slot inset by padding+extrusion")
            continue
        for channel in channels:
            expected = expected_slot_pixels(material.map_for(channel), channel, settings.padding, settings.extrusion)
            if not np.array_equal(atlas.images[channel][p.slot.slices], expected):
                details.append(f"{name}/{channel.label}: padding/extrusion area differs from the expected pixels")
    report.checks.append(CheckResult("Padding and extrusion are exact and leave coordinates untouched", not details, details))

    # 6. Nothing was written outside the slots.
    details = []
    for channel in channels:
        img = atlas.images[channel]
        if img.shape != (layout.height, layout.width, 4):
            continue  # wrong dimensions were already reported by the first check
        # Compare packed RGBA pixels (uint32) in one pass instead of building (H, W, 4) temporaries:
        # stray = non-background pixels in the whole atlas - non-background pixels inside the slots.
        bg = np.array(channel.background_color, dtype=np.uint8).view(np.uint32)[0]
        flat = np.ascontiguousarray(img).view(np.uint32).reshape(layout.height, layout.width)
        total = int(np.count_nonzero(flat != bg))
        inside = sum(int(np.count_nonzero(flat[p.slot.slices] != bg)) for p in layout.placements.values())
        stray = total - inside
        if stray > 0:
            details.append(f"{channel.label}: {stray} stray pixels outside material slots")
    report.checks.append(CheckResult("Unused atlas area is untouched background", not details, details))

    # 7. Grouped materials form a contiguous block (touching slots, consistent alignment).
    details = []
    for g in layout.groups.values():
        placements = [layout.placements.get(n) for n in g.members]
        if any(pl is None for pl in placements):
            details.append(f"group {g.name}: a member has no placement")
            continue
        horizontal = g.direction == "horizontal"
        for a, b in zip(placements, placements[1:]):
            if horizontal:
                touching = a.slot.right == b.slot.x and a.slot.y < b.slot.bottom and b.slot.y < a.slot.bottom
            else:
                touching = a.slot.bottom == b.slot.y and a.slot.x < b.slot.right and b.slot.x < a.slot.right
            if not touching:
                details.append(f"group {g.name}: {a.name} and {b.name} are not adjacent")
        for pl in placements:
            if not g.rect.contains(pl.slot):
                details.append(f"group {g.name}: {pl.name} lies outside the group block")
            if horizontal:
                lead, trail = pl.slot.y - g.rect.y, g.rect.bottom - pl.slot.bottom
            else:
                lead, trail = pl.slot.x - g.rect.x, g.rect.right - pl.slot.right
            ok = {"start": lead == 0, "end": trail == 0, "center": abs(lead - trail) <= 1}[g.align]
            if not ok:
                details.append(f"group {g.name}: {pl.name} is not aligned ({g.align})")
    report.checks.append(CheckResult("Grouped materials are adjacent and aligned", not details, details))

    return report
