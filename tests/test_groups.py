"""Groups: materials that must stay adjacent. They are packed as one rigid block."""

import json
import random

import numpy as np
import pytest

from pbr_atlas.core.atlas import (
    AtlasSettings, GroupSpec, Placement, generate_atlases, plan_layout,
)
from pbr_atlas.core.channels import CHANNELS, Channel
from pbr_atlas.core.export import export_atlases
from pbr_atlas.core.library import MaterialLibrary
from pbr_atlas.core.material import Material
from pbr_atlas.core.packer import Rect
from pbr_atlas.core.verification import verify_atlas_set

SETTINGS = AtlasSettings(padding=2, extrusion=2)


def names(materials):
    return [m.name for m in materials]


def flat_material(name, w, h, value):
    arr = np.full((h, w, 4), value, np.uint8)
    arr[..., 3] = 255
    return Material.from_maps(name, {Channel.BASE_COLOR: arr, Channel.NORMAL: arr.copy()})


@pytest.mark.parametrize("direction", ["horizontal", "vertical"])
@pytest.mark.parametrize("align", ["start", "center", "end"])
def test_group_members_are_adjacent_and_everything_stays_synchronized(materials, direction, align):
    a, b, c = names(materials)[:3]
    group = GroupSpec("pair", (a, b, c), direction, align)
    result = generate_atlases(materials, SETTINGS, [group])
    report = verify_atlas_set(result, materials)
    assert report.ok, report.format()
    slots = [result.layout.placements[n].slot for n in group.members]
    for first, second in zip(slots, slots[1:]):
        if direction == "horizontal":
            assert first.right == second.x          # touching along the group's axis
        else:
            assert first.bottom == second.y
    assert {result.layout.placements[n].group for n in group.members} == {"pair"}
    assert result.layout.placements[names(materials)[3]].group is None
    for m in materials:  # pixel-exact in every channel, same rect everywhere
        rect = result.layout.placements[m.name].rect
        for channel in CHANNELS:
            assert np.array_equal(result.images[channel][rect.slices], m.maps[channel])


def test_alignment_rules(materials):
    a, b = names(materials)[:2]   # different heights
    for align in ("start", "center", "end"):
        layout = plan_layout(materials, SETTINGS, [GroupSpec("g", (a, b), "horizontal", align)])
        sa, sb = layout.placements[a].slot, layout.placements[b].slot
        block = layout.groups["g"].rect
        if align == "start":
            assert sa.y == sb.y == block.y
        elif align == "end":
            assert sa.bottom == sb.bottom == block.bottom
        else:
            assert abs((sa.y - block.y) - (block.bottom - sa.bottom)) <= 1
            assert abs((sb.y - block.y) - (block.bottom - sb.bottom)) <= 1


def test_member_order_is_respected(materials):
    a, b, c = names(materials)[:3]
    layout = plan_layout(materials, SETTINGS, [GroupSpec("g", (c, a, b), "horizontal")])
    xs = [layout.placements[n].slot.x for n in (c, a, b)]
    assert xs == sorted(xs)


def test_two_groups_and_loose_materials_never_overlap(materials):
    a, b, c, d = names(materials)
    groups = [GroupSpec("g1", (a, b), "horizontal"), GroupSpec("g2", (c, d), "vertical", "center")]
    result = generate_atlases(materials, SETTINGS, groups)
    assert verify_atlas_set(result, materials).ok
    r1, r2 = result.layout.groups["g1"].rect, result.layout.groups["g2"].rect
    assert not r1.intersects(r2)


@pytest.mark.parametrize("seed", range(6))
def test_adjacency_survives_adding_other_materials(seed):
    rng = random.Random(seed)
    mats = [flat_material(f"m{i}", rng.randint(16, 120), rng.randint(16, 120), 10 + i) for i in range(10)]
    group = GroupSpec("g", ("m3", "m7"), rng.choice(["horizontal", "vertical"]), rng.choice(["start", "center", "end"]))
    for count in (2, 6, 10):                       # adding materials never breaks the group
        subset = [m for m in mats if m.name in ("m3", "m7")] + [m for m in mats if m.name not in ("m3", "m7")][:count - 2]
        result = generate_atlases(subset, AtlasSettings(padding=1, extrusion=1), [group])
        assert verify_atlas_set(result, subset).ok


def test_group_layout_is_deterministic_and_order_independent(materials):
    group = GroupSpec("g", tuple(names(materials)[:2]))
    a = plan_layout(materials, SETTINGS, [group])
    b = plan_layout(list(reversed(materials)), SETTINGS, [group])
    assert a.placements == b.placements and a.groups == b.groups


def test_group_waste_is_reported(materials):
    a, b = names(materials)[:2]
    layout = plan_layout(materials, SETTINGS, [GroupSpec("g", (a, b), "horizontal")])
    waste = layout.group_waste("g")
    assert 0 <= waste < 1
    block = layout.groups["g"].rect
    used = sum(layout.placements[n].slot.area for n in (a, b))
    assert waste == pytest.approx(1 - used / block.area)


def test_invalid_groups_are_rejected(materials):
    a, b, c = names(materials)[:3]
    with pytest.raises(ValueError):
        GroupSpec("g", (a,))                                     # needs two
    with pytest.raises(ValueError):
        GroupSpec("g", (a, a))                                   # duplicate member
    with pytest.raises(ValueError):
        GroupSpec("g", (a, b), "diagonal")
    with pytest.raises(ValueError):
        plan_layout(materials, SETTINGS, [GroupSpec("g", (a, "ghost"))])   # unknown material
    with pytest.raises(ValueError):
        plan_layout(materials, SETTINGS, [GroupSpec("g1", (a, b)), GroupSpec("g2", (b, c))])  # in two groups
    with pytest.raises(ValueError):
        plan_layout(materials, SETTINGS, [GroupSpec("g", (a, b)), GroupSpec("g", (c, names(materials)[3]))])


def test_group_that_cannot_fit_reports_a_clear_error(materials):
    from pbr_atlas.core.packer import PackingError
    group = GroupSpec("all", tuple(names(materials)), "horizontal")
    with pytest.raises(PackingError):
        generate_atlases(materials, AtlasSettings(width=512, height=512), [group])


def test_verifier_detects_broken_adjacency(materials):
    a, b = names(materials)[:2]
    result = generate_atlases(materials, AtlasSettings(width=2048, height=2048, padding=2, extrusion=2),
                              [GroupSpec("g", (a, b), "horizontal")])
    assert verify_atlas_set(result, materials).ok
    # move member b 1px away from a (only the placement data, to isolate the adjacency check)
    pb = result.layout.placements[b]
    moved = Rect(pb.slot.x + 1, pb.slot.y, pb.slot.w, pb.slot.h)
    result.layout.placements[b] = Placement(b, moved, moved.inset(4), "g")
    report = verify_atlas_set(result, materials)
    failed = [c.name for c in report.checks if not c.passed]
    assert "Grouped materials are adjacent and aligned" in failed


def test_metadata_lists_groups(materials, tmp_path):
    a, b = names(materials)[:2]
    result = generate_atlases(materials, SETTINGS, [GroupSpec("pair", (a, b), "vertical", "center")])
    export_atlases(result, tmp_path, "scene")
    meta = json.loads((tmp_path / "scene.json").read_text())
    assert meta["groups"]["pair"]["members"] == [a, b]
    assert meta["groups"]["pair"]["direction"] == "vertical"
    assert meta["groups"]["pair"]["rect"] == result.layout.groups["pair"].rect.to_dict()


# ---- library bookkeeping ------------------------------------------------------------------------

@pytest.fixture
def library(sample_dir):
    lib = MaterialLibrary()
    lib.add_paths([sample_dir])
    return lib


def test_library_group_and_ungroup(library):
    a, b, c, d = [ov.name for ov in library.overview()]
    spec = library.group_materials([a, b], direction="vertical")
    assert spec.name == "Group 1" and library.group_of(a) == spec and library.group_of(c) is None
    assert library.group_materials([c, d]).name == "Group 2"
    with pytest.raises(ValueError):
        library.group_materials([a, "ghost"])
    library.ungroup("Group 1")
    assert library.group_of(a) is None


def test_a_material_belongs_to_one_group_at_a_time(library):
    a, b, c, d = [ov.name for ov in library.overview()]
    library.group_materials([a, b, c], name="old")
    library.group_materials([c, d], name="new")
    assert library.group_of(c).name == "new"
    assert library.group_of(a).name == "old" and library.group_of(a).members == (a, b)   # old shrinks
    library.group_materials([b, d], name="third")
    assert library.group_of(a) is None                                  # old fell below two -> dissolved


def test_renaming_or_removing_materials_updates_groups(library):
    a, b, c, d = [ov.name for ov in library.overview()]
    library.group_materials([a, b])
    for entry in [e for e in library.entries if e.material == a]:
        library.set_material(entry, "renamed")                           # rename the whole material
    assert library.groups[0].members == ("renamed", b)
    library.remove([e for e in library.entries if e.material == b])      # remove a member entirely
    assert library.groups == []                                          # <2 members -> group gone


def test_resolved_groups_skip_materials_without_maps(library):
    a, b, c, d = [ov.name for ov in library.overview()]
    library.group_materials([a, b, c])
    materials = [m for m in library.build_materials() if m.name != c]
    (group,) = library.resolved_groups(materials)
    assert group.members == (a, b)
    assert library.resolved_groups([m for m in materials if m.name == a]) == []


def test_groups_flow_through_library_to_atlas(library):
    a, b, c, d = [ov.name for ov in library.overview()]
    library.group_materials([c, a], direction="horizontal", align="center")
    materials = library.build_materials()
    result = generate_atlases(materials, SETTINGS, library.resolved_groups(materials))
    assert verify_atlas_set(result, materials).ok
    assert result.layout.groups["Group 1"].members == (c, a)


# ---- editing an existing group ----------------------------------------------------------------------

def test_update_group_keeps_its_position_in_the_list(library):
    a, b, c, d = [ov.name for ov in library.overview()]
    library.group_materials([a, b], name="first")
    library.group_materials([c, d], name="second")
    library.update_group("first", GroupSpec("first v2", (b, a), "vertical", "end"))
    assert [g.name for g in library.groups] == ["first v2", "second"]        # same slot in the list
    assert library.groups[0].members == (b, a)
    assert library.groups[0].direction == "vertical" and library.groups[0].align == "end"
    library.update_group("second", GroupSpec("second v2", (d, c)))
    assert [g.name for g in library.groups] == ["first v2", "second v2"]


def test_update_group_takes_members_from_other_groups(library):
    a, b, c, d = [ov.name for ov in library.overview()]
    library.group_materials([a, b], name="first")
    library.group_materials([c, d], name="second")
    library.update_group("first", GroupSpec("first", (a, b, c)))
    assert library.group_of(c).name == "first"
    assert library.group_of(d) is None                    # 'second' fell below two members -> dissolved
    assert [g.name for g in library.groups] == ["first"]


def test_update_group_can_shrink_and_keep_the_name(library):
    a, b, c, d = [ov.name for ov in library.overview()]
    library.group_materials([a, b, c], name="g")
    library.update_group("g", GroupSpec("g", (c, a), "horizontal", "center"))
    assert library.groups[0].members == (c, a) and library.group_of(b) is None


def test_update_group_validation(library):
    a, b, c, d = [ov.name for ov in library.overview()]
    library.group_materials([a, b], name="one")
    library.group_materials([c, d], name="two")
    with pytest.raises(ValueError):
        library.update_group("one", GroupSpec("two", (a, b)))                # name already used
    with pytest.raises(ValueError):
        library.update_group("one", GroupSpec("one", (a, "ghost")))          # unknown material
    with pytest.raises(ValueError):
        library.update_group("missing", GroupSpec("x", (a, b)))              # unknown group
    with pytest.raises(ValueError):
        GroupSpec("one", (a,))                                               # <2 members is rejected by the spec
    assert [g.name for g in library.groups] == ["one", "two"]                # failed edits changed nothing


def test_edited_group_is_packed_with_its_new_definition(library):
    a, b, c, d = [ov.name for ov in library.overview()]
    library.group_materials([a, b], name="g", direction="horizontal")
    library.update_group("g", GroupSpec("g", (d, c, b), "vertical", "start"))
    materials = library.build_materials()
    result = generate_atlases(materials, SETTINGS, library.resolved_groups(materials))
    assert verify_atlas_set(result, materials).ok
    slots = [result.layout.placements[n].slot for n in (d, c, b)]
    assert slots[0].bottom == slots[1].y and slots[1].bottom == slots[2].y
