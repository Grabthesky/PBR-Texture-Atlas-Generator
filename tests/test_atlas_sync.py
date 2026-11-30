"""Mandatory synchronization tests: all channels share exactly the same layout."""

import numpy as np
import pytest
from PIL import Image

from pbr_atlas.core.atlas import AtlasSettings, generate_atlases, plan_layout, render_atlases, render_channel
from pbr_atlas.core.channels import CHANNELS, Channel
from pbr_atlas.core.material import Material
from pbr_atlas.core.packer import Heuristic, PackingError
from pbr_atlas.core.verification import expected_slot_pixels, verify_atlas_set

SETTINGS = AtlasSettings(padding=2, extrusion=2, heuristic=Heuristic.BEST_SHORT_SIDE_FIT)


@pytest.fixture(scope="module")
def atlas(materials):
    return generate_atlases(materials, SETTINGS)


def locate(atlas_img, tile):
    """Independent search: every (x, y) where ``tile`` appears exactly inside ``atlas_img``."""
    th, tw = tile.shape[:2]
    atlas_h, atlas_w = atlas_img.shape[:2]
    hits = []
    for y, x in np.argwhere((atlas_img == tile[0, 0]).all(axis=2)):
        if y + th > atlas_h or x + tw > atlas_w:
            continue
        if np.array_equal(atlas_img[y:y + th, x:x + tw], tile):
            hits.append((int(x), int(y)))
    return hits


def test_four_materials_with_four_channels_are_loaded(materials):
    assert len(materials) == 4
    assert all(set(m.maps) == set(CHANNELS) for m in materials)
    assert len({m.size for m in materials}) == 4  # different resolutions


def test_atlas_is_generated_for_every_channel(atlas):
    assert set(atlas.images) == set(CHANNELS)
    shapes = {img.shape for img in atlas.images.values()}
    assert len(shapes) == 1


def test_each_material_occupies_the_same_coordinates_in_all_channels(atlas, materials):
    for m in materials:
        rect = atlas.layout.placements[m.name].rect
        for channel in CHANNELS:
            # 1) registered coordinates hold exactly this material's map
            assert np.array_equal(atlas.images[channel][rect.slices], m.maps[channel]), (m.name, channel)
            # 2) independent pixel search finds the map at the registered coordinates (and nowhere else)
            hits = locate(atlas.images[channel], m.maps[channel])
            assert hits == [(rect.x, rect.y)], (m.name, channel, hits, rect)


def test_all_maps_have_the_same_region_dimensions(atlas, materials):
    for m in materials:
        rect = atlas.layout.placements[m.name].rect
        for channel in CHANNELS:
            assert m.maps[channel].shape[:2] == (rect.h, rect.w)
        assert (rect.w, rect.h) == m.size


def test_no_material_overlaps_another(atlas):
    placements = list(atlas.layout.placements.values())
    for i, a in enumerate(placements):
        for b in placements[i + 1:]:
            assert not a.slot.intersects(b.slot), (a.name, b.name)
            assert not a.rect.intersects(b.rect)
    ownership = np.zeros((atlas.layout.height, atlas.layout.width), dtype=np.int32)
    for p in placements:
        ownership[p.slot.slices] += 1
    assert ownership.max() == 1  # every pixel belongs to at most one slot


@pytest.mark.parametrize("padding, extrusion", [(0, 0), (0, 3), (4, 0), (2, 2), (8, 5)])
def test_padding_and_extrusion_do_not_alter_original_coordinates(materials, padding, extrusion):
    settings = AtlasSettings(padding=padding, extrusion=extrusion, heuristic=Heuristic.BEST_SHORT_SIDE_FIT)
    result = generate_atlases(materials, settings)
    margin = padding + extrusion
    for m in materials:
        p = result.layout.placements[m.name]
        assert p.rect == p.slot.inset(margin)                 # content sits exactly `margin` inside its slot
        assert (p.rect.w, p.rect.h) == m.size                 # original dimensions untouched
        for channel in CHANNELS:
            atlas_img = result.images[channel]
            assert np.array_equal(atlas_img[p.rect.slices], m.maps[channel])
            expected = expected_slot_pixels(m.maps[channel], channel, padding, extrusion)
            assert np.array_equal(atlas_img[p.slot.slices], expected)
    assert verify_atlas_set(result, materials).ok


def test_extrusion_changes_only_pixels_outside_the_content_regions(materials):
    layout = plan_layout(materials, AtlasSettings(padding=4, extrusion=3, heuristic=Heuristic.BEST_SHORT_SIDE_FIT))
    inside = np.zeros((layout.height, layout.width), dtype=bool)
    for p in layout.placements.values():
        inside[p.rect.slices] = True
    for channel in CHANNELS:
        without = render_channel(channel, layout, materials, extrusion=0)
        with_ext = render_channel(channel, layout, materials, extrusion=3)
        assert np.array_equal(without[inside], with_ext[inside])          # content identical
        assert not np.array_equal(without, with_ext)                       # extrusion did something
        for p in layout.placements.values():                               # edge pixels were replicated
            r = p.rect
            assert np.array_equal(with_ext[r.y - 3:r.y, r.x:r.right], np.repeat(with_ext[r.y:r.y + 1, r.x:r.right], 3, axis=0))
            assert np.array_equal(with_ext[r.y:r.bottom, r.x - 3:r.x], np.repeat(with_ext[r.y:r.bottom, r.x:r.x + 1], 3, axis=1))


def test_layout_does_not_depend_on_pixel_data_or_channel(materials):
    layout_a = plan_layout(materials, SETTINGS)
    layout_b = plan_layout(list(reversed(materials)), SETTINGS)
    assert layout_a.placements == layout_b.placements


def test_materials_lose_no_information(atlas, materials, tmp_path):
    # Compare against the original files read with a plain PIL call (not our loader)
    for m in materials:
        rect = atlas.layout.placements[m.name].rect
        for channel, path in m.sources.items():
            original = np.asarray(Image.open(path).convert("RGBA"))
            assert np.array_equal(atlas.images[channel][rect.slices], original), (m.name, channel)


def test_verifier_passes_on_valid_atlas(atlas, materials):
    report = verify_atlas_set(atlas, materials)
    assert report.ok, report.format()


def test_verifier_detects_a_one_pixel_shift(materials):
    result = generate_atlases(materials, SETTINGS)
    victim = materials[0]
    rect = result.layout.placements[victim.name].rect
    broken = result.images[Channel.ROUGHNESS]
    broken[rect.slices] = np.roll(broken[rect.slices], 1, axis=1)   # shift Roughness by 1 px
    report = verify_atlas_set(result, materials)
    assert not report.ok
    assert any(not c.passed for c in report.checks)


def test_verifier_detects_a_dimension_mismatch(materials):
    result = generate_atlases(materials, SETTINGS)
    result.images[Channel.METALLIC] = result.images[Channel.METALLIC][:-1]
    assert not verify_atlas_set(result, materials).ok


def test_mismatched_channel_sizes_are_unified_to_one_region():
    base = np.zeros((64, 48, 4), np.uint8); base[...] = (10, 20, 30, 255)
    rough = np.full((32, 24, 4), 200, np.uint8)       # half resolution
    material = Material.from_maps("odd", {Channel.BASE_COLOR: base, Channel.ROUGHNESS: rough})
    assert material.size == (48, 64)
    assert material.maps[Channel.ROUGHNESS].shape[:2] == (64, 48)
    assert Channel.ROUGHNESS in material.resized_channels and material.warnings
    result = generate_atlases([material], AtlasSettings(padding=1, extrusion=1))
    rect = result.layout.placements["odd"].rect
    for channel in (Channel.BASE_COLOR, Channel.ROUGHNESS):
        assert np.array_equal(result.images[channel][rect.slices], material.maps[channel])
    assert verify_atlas_set(result, [material]).ok


def test_missing_channel_is_filled_with_default_and_other_atlases_still_sync(materials):
    sparse = Material.from_maps("sparse", {Channel.BASE_COLOR: materials[0].maps[Channel.BASE_COLOR].copy()})
    result = generate_atlases([sparse, materials[1]], SETTINGS)
    assert set(result.images) == set(CHANNELS)
    rect = result.layout.placements["sparse"].rect
    assert (result.images[Channel.NORMAL][rect.slices] == np.array(Channel.NORMAL.default_color)).all()
    assert any("sparse has no Normal" in w for w in result.warnings)
    assert verify_atlas_set(result, [sparse, materials[1]]).ok


def test_fixed_size_is_respected_and_too_small_size_fails(materials):
    ok = generate_atlases(materials, AtlasSettings(width=1024, height=1024))
    assert ok.size == (1024, 1024)
    with pytest.raises(PackingError):
        generate_atlases(materials, AtlasSettings(width=256, height=256))


def test_auto_size_picks_a_power_of_two_that_fits(materials):
    result = generate_atlases(materials, AtlasSettings())
    w, h = result.size
    assert (w & (w - 1)) == 0 and (h & (h - 1)) == 0
    assert verify_atlas_set(result, materials).ok


@pytest.mark.parametrize("heuristic", list(Heuristic) + [None])
def test_every_heuristic_produces_a_valid_synchronized_atlas(materials, heuristic):
    result = generate_atlases(materials, AtlasSettings(width=1024, height=1024, heuristic=heuristic))
    assert verify_atlas_set(result, materials).ok


def test_invalid_settings_rejected():
    with pytest.raises(ValueError):
        AtlasSettings(padding=-1)
    with pytest.raises(ValueError):
        AtlasSettings(width=0)


# ---- custom channels stay synchronized too ---------------------------------------------------------

def _materials_with_custom_channels(materials):
    ao = Channel.custom("Ambient Occlusion", ["ao"])
    alpha = Channel.custom("Alpha", ["alpha"], (255, 255, 255, 255), (0, 0, 0, 255))
    out = []
    for i, m in enumerate(materials):
        maps = dict(m.maps)
        h, w = m.size[1], m.size[0]
        gradient = np.linspace(0, 255, w, dtype=np.uint8)[None, :].repeat(h, axis=0)
        maps[ao] = np.dstack([gradient, gradient, gradient, np.full_like(gradient, 255)])
        if i != 1:  # material 1 has no Alpha map -> default fill
            maps[alpha] = np.rot90(maps[ao], i).copy() if m.size[0] == m.size[1] else maps[ao][::-1].copy()
        out.append(Material.from_maps(m.name, maps))
    return out, ao, alpha


def test_custom_channels_use_exactly_the_same_layout(materials):
    custom, ao, alpha = _materials_with_custom_channels(materials)
    result = generate_atlases(custom, AtlasSettings(padding=2, extrusion=2))
    assert set(result.images) == set(CHANNELS) | {ao, alpha}
    assert len({img.shape for img in result.images.values()}) == 1
    for m in custom:
        rect = result.layout.placements[m.name].rect
        for channel in (ao, alpha):
            region = result.images[channel][rect.slices]
            assert np.array_equal(region, m.map_for(channel))

    no_alpha = custom[1]                      # this material has no Alpha map -> default fill
    assert not no_alpha.has(alpha)
    region = result.images[alpha][result.layout.placements[no_alpha.name].rect.slices]
    assert (region == np.array(alpha.default_color)).all()
    report = verify_atlas_set(result, custom)
    assert report.ok, report.format()


def test_custom_channels_are_exported(materials, tmp_path):
    from pbr_atlas.core.export import export_atlases
    import json
    custom, ao, alpha = _materials_with_custom_channels(materials)
    result = generate_atlases(custom, AtlasSettings())
    files = {f.name for f in export_atlases(result, tmp_path, "scene")}
    assert {"scene_AmbientOcclusion.png", "scene_Alpha.png", "scene_BaseColor.png", "scene.json"} <= files
    meta = json.loads((tmp_path / "scene.json").read_text())
    assert meta["channels"]["ambient_occlusion"] == "scene_AmbientOcclusion.png"
    exported = np.asarray(Image.open(tmp_path / "scene_AmbientOcclusion.png").convert("RGBA"))
    assert np.array_equal(exported, result.images[ao])


def test_verifier_detects_stray_pixels_outside_the_slots(materials):
    result = generate_atlases(materials, AtlasSettings(width=1024, height=1024, padding=2, extrusion=2))
    assert verify_atlas_set(result, materials).ok
    owned = np.zeros((1024, 1024), dtype=bool)
    for p in result.layout.placements.values():
        owned[p.slot.slices] = True
    y, x = np.argwhere(~owned)[0]                      # a pixel that no material owns
    result.images[Channel.NORMAL][y, x] = (1, 2, 3, 255)
    report = verify_atlas_set(result, materials)
    assert not report.ok
    assert any("stray pixels" in d for c in report.checks for d in c.details)


def test_parallel_loading_and_rendering_are_deterministic(sample_dir):
    from pbr_atlas.core.library import MaterialLibrary
    results = []
    for _ in range(3):
        lib = MaterialLibrary()
        lib.add_paths([sample_dir])
        atlas = generate_atlases(lib.build_materials(), AtlasSettings())
        results.append((atlas.layout.placements, {c: img.tobytes() for c, img in atlas.images.items()}))
    assert results[0] == results[1] == results[2]
