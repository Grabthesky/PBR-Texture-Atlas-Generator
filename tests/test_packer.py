import random

import pytest

from pbr_atlas.core.packer import Heuristic, MaxRectsPacker, PackingError, Rect, find_overlaps, pack_rects


@pytest.mark.parametrize("heuristic", list(Heuristic))
@pytest.mark.parametrize("seed", range(5))
def test_random_items_never_overlap_and_stay_inside(heuristic, seed):
    rng = random.Random(seed)
    items = [(f"r{i}", rng.randint(5, 120), rng.randint(5, 120)) for i in range(40)]
    bin_w = bin_h = 1024
    placed = pack_rects(items, bin_w, bin_h, heuristic)
    assert set(placed) == {k for k, _, _ in items}
    assert find_overlaps(placed) == []
    for key, w, h in items:
        r = placed[key]
        assert (r.w, r.h) == (w, h)
        assert r.x >= 0 and r.y >= 0 and r.right <= bin_w and r.bottom <= bin_h


def test_perfect_fit_four_squares_in_2x2():
    placed = pack_rects([(i, 50, 50) for i in range(4)], 100, 100)
    assert find_overlaps(placed) == []
    assert sum(r.area for r in placed.values()) == 100 * 100


def test_item_larger_than_bin_raises():
    with pytest.raises(PackingError):
        pack_rects([("big", 300, 10)], 256, 256)


def test_overfull_bin_raises():
    with pytest.raises(PackingError):
        pack_rects([(i, 60, 60) for i in range(5)], 100, 100)


def test_result_does_not_depend_on_input_order():
    items = [(f"m{i}", 10 + 7 * i, 90 - 5 * i) for i in range(12)]
    a = pack_rects(items, 512, 512)
    b = pack_rects(list(reversed(items)), 512, 512)
    assert a == b


def test_duplicate_keys_rejected():
    with pytest.raises(ValueError):
        pack_rects([("a", 5, 5), ("a", 6, 6)], 64, 64)


def test_free_rects_never_overlap_used_rects():
    packer = MaxRectsPacker(256, 256)
    rng = random.Random(1)
    for _ in range(30):
        packer.insert(rng.randint(8, 60), rng.randint(8, 60))
    for free in packer.free_rects:
        assert not any(free.intersects(u) for u in packer.used_rects)


def test_rect_geometry_helpers():
    a, b = Rect(0, 0, 10, 10), Rect(10, 0, 5, 5)
    assert not a.intersects(b)  # touching edges are not an overlap
    assert a.intersects(Rect(9, 9, 5, 5))
    assert a.contains(Rect(2, 2, 3, 3))
    assert a.inset(2) == Rect(2, 2, 6, 6)
