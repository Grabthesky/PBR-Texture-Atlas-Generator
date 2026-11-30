"""MaxRects bin packing (no rotation). Pure Python, independent of images and GUI."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Hashable, Sequence


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    @property
    def right(self) -> int:
        return self.x + self.w

    @property
    def bottom(self) -> int:
        return self.y + self.h

    @property
    def area(self) -> int:
        return self.w * self.h

    @property
    def slices(self) -> tuple[slice, slice]:
        """numpy indexing for an (H, W, ...) array: ``array[rect.slices]``."""
        return slice(self.y, self.bottom), slice(self.x, self.right)

    def intersects(self, other: "Rect") -> bool:
        """True when the interiors overlap (touching edges do not count)."""
        return (
            self.x < other.right and other.x < self.right
            and self.y < other.bottom and other.y < self.bottom
        )

    def contains(self, other: "Rect") -> bool:
        return (
            other.x >= self.x and other.y >= self.y
            and other.right <= self.right and other.bottom <= self.bottom
        )

    def inset(self, margin: int) -> "Rect":
        return Rect(self.x + margin, self.y + margin, self.w - 2 * margin, self.h - 2 * margin)

    def to_dict(self) -> dict[str, int]:
        return {"x": self.x, "y": self.y, "w": self.w, "h": self.h}


class Heuristic(Enum):
    BEST_SHORT_SIDE_FIT = "Best Short Side Fit"
    BEST_LONG_SIDE_FIT = "Best Long Side Fit"
    BEST_AREA_FIT = "Best Area Fit"
    BOTTOM_LEFT = "Bottom-Left"


class PackingError(Exception):
    """Raised when the items cannot be placed in the requested bin."""


class MaxRectsPacker:
    """MaxRects: keep the list of *maximal* free rectangles of the bin.

    Placing an item splits every free rectangle it overlaps into up to four smaller
    maximal rectangles; rectangles contained in another one are then discarded.
    """

    def __init__(self, width: int, height: int, heuristic: Heuristic = Heuristic.BEST_SHORT_SIDE_FIT):
        if width <= 0 or height <= 0:
            raise ValueError("Bin size must be positive")
        self.width = width
        self.height = height
        self.heuristic = heuristic
        self.free_rects: list[Rect] = [Rect(0, 0, width, height)]
        self.used_rects: list[Rect] = []

    # -- public ---------------------------------------------------------------

    def insert(self, w: int, h: int) -> Rect | None:
        """Place a w x h item. Returns its Rect, or None if it does not fit."""
        best: Rect | None = None
        best_score: tuple | None = None
        for free in self.free_rects:
            if w <= free.w and h <= free.h:
                score = self._score(free, w, h)
                if best_score is None or score < best_score:
                    best_score = score
                    best = Rect(free.x, free.y, w, h)
        if best is None:
            return None
        self._place(best)
        return best

    @property
    def used_area(self) -> int:
        return sum(r.area for r in self.used_rects)

    @property
    def occupancy(self) -> float:
        return self.used_area / (self.width * self.height)

    # -- internals ----------------------------------------------------------------

    def _score(self, free: Rect, w: int, h: int) -> tuple:
        leftover_w = free.w - w
        leftover_h = free.h - h
        if self.heuristic is Heuristic.BEST_SHORT_SIDE_FIT:
            return (min(leftover_w, leftover_h), max(leftover_w, leftover_h))
        if self.heuristic is Heuristic.BEST_LONG_SIDE_FIT:
            return (max(leftover_w, leftover_h), min(leftover_w, leftover_h))
        if self.heuristic is Heuristic.BEST_AREA_FIT:
            return (free.area - w * h, min(leftover_w, leftover_h))
        return (free.y + h, free.x)  # BOTTOM_LEFT

    def _place(self, used: Rect) -> None:
        new_free: list[Rect] = []
        for free in self.free_rects:
            if free.intersects(used):
                new_free.extend(_split(free, used))
            else:
                new_free.append(free)
        self.free_rects = _prune(new_free)
        self.used_rects.append(used)


def _split(free: Rect, used: Rect) -> list[Rect]:
    """Maximal rectangles of ``free`` minus ``used`` (assumes they intersect)."""
    out: list[Rect] = []
    if used.x < free.right and used.right > free.x:
        if free.y < used.y < free.bottom:
            out.append(Rect(free.x, free.y, free.w, used.y - free.y))
        if used.bottom < free.bottom:
            out.append(Rect(free.x, used.bottom, free.w, free.bottom - used.bottom))
    if used.y < free.bottom and used.bottom > free.y:
        if free.x < used.x < free.right:
            out.append(Rect(free.x, free.y, used.x - free.x, free.h))
        if used.right < free.right:
            out.append(Rect(used.right, free.y, free.right - used.right, free.h))
    return out


def _prune(rects: list[Rect]) -> list[Rect]:
    """Remove rectangles contained in another one (keeping one of any duplicates)."""
    result: list[Rect] = []
    for i, a in enumerate(rects):
        redundant = False
        for j, b in enumerate(rects):
            if i != j and b.contains(a) and (b != a or j < i):
                redundant = True
                break
        if not redundant:
            result.append(a)
    return result


def pack_rects(
    items: Sequence[tuple[Hashable, int, int]],
    width: int,
    height: int,
    heuristic: Heuristic = Heuristic.BEST_SHORT_SIDE_FIT,
) -> dict[Hashable, Rect]:
    """Pack ``(key, w, h)`` items into a width x height bin.

    Items are sorted (largest side, then area, then key) before insertion, so the
    result is deterministic and independent of the input order.
    Raises PackingError if any item does not fit.
    """
    keys = [key for key, _, _ in items]
    if len(set(keys)) != len(keys):
        raise ValueError("Item keys must be unique")
    for key, w, h in items:
        if w <= 0 or h <= 0:
            raise ValueError(f"Item {key!r} has an invalid size {w}x{h}")
        if w > width or h > height:
            raise PackingError(f"{key!r} ({w}x{h}) is larger than the {width}x{height} bin")

    ordered = sorted(items, key=lambda it: (-max(it[1], it[2]), -(it[1] * it[2]), -it[2], str(it[0])))
    packer = MaxRectsPacker(width, height, heuristic)
    placed: dict[Hashable, Rect] = {}
    for key, w, h in ordered:
        rect = packer.insert(w, h)
        if rect is None:
            raise PackingError(f"{key!r} ({w}x{h}) does not fit in the {width}x{height} bin")
        placed[key] = rect
    return placed


def find_overlaps(rects: dict[Hashable, Rect]) -> list[tuple[Hashable, Hashable]]:
    """All pairs of keys whose rectangles overlap (empty list = valid layout)."""
    items = list(rects.items())
    pairs = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if items[i][1].intersects(items[j][1]):
                pairs.append((items[i][0], items[j][0]))
    return pairs
