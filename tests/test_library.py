import pytest
from PIL import Image

from pbr_atlas.core.channels import CHANNELS, Channel
from pbr_atlas.core.library import LibraryError, MaterialLibrary


def test_folder_import_detects_four_materials_with_four_channels(sample_dir):
    library = MaterialLibrary()
    report = library.add_paths([sample_dir])
    assert len(report.added) == 16 and not report.errors
    overview = library.overview()
    assert len(overview) == 4
    for ov in overview:
        assert set(ov.channels) == set(CHANNELS)
    assert all(e.auto_detected for e in library.entries)


def test_importing_the_same_file_twice_is_skipped(sample_dir):
    library = MaterialLibrary()
    library.add_paths([sample_dir])
    report = library.add_paths([sample_dir])
    assert not report.added and len(report.skipped) == 16


def test_manual_correction_of_channel_and_material(tmp_path):
    Image.new("RGB", (8, 8), (1, 2, 3)).save(tmp_path / "mystery.png")
    library = MaterialLibrary()
    library.add_paths([tmp_path / "mystery.png"])
    entry = library.entries[0]
    assert entry.channel is None  # not detected -> ignored until assigned
    with pytest.raises(LibraryError):
        library.build_materials()
    library.set_channel(entry, Channel.ROUGHNESS)
    library.set_material(entry, "stone")
    (material,) = library.build_materials()
    assert material.name == "stone" and material.has(Channel.ROUGHNESS)


def test_conflicting_assignments_are_reported(sample_dir):
    library = MaterialLibrary()
    library.add_paths([sample_dir])
    victim = next(e for e in library.entries if e.channel is Channel.NORMAL)
    library.set_channel(victim, Channel.METALLIC)  # now two Metallic maps in one material
    assert library.conflicts()
    with pytest.raises(LibraryError):
        library.build_materials()


def test_unsupported_and_missing_files_are_errors(tmp_path):
    (tmp_path / "notes.txt").write_text("x")
    library = MaterialLibrary()
    report = library.add_paths([tmp_path / "notes.txt", tmp_path / "nope.png"])
    assert len(report.errors) == 2 and not library.entries


def test_corrupt_image_is_reported_not_raised(tmp_path):
    (tmp_path / "bad_Normal.png").write_bytes(b"not a png")
    library = MaterialLibrary()
    report = library.add_paths([tmp_path])
    assert len(report.errors) == 1 and not library.entries


def test_adding_a_custom_channel_reassigns_waiting_images_and_removing_unassigns(sample_dir, tmp_path):
    import shutil
    from pbr_atlas.core.channels import Channel as Ch

    src = sample_dir / "checker_red" / "checker_red_Metallic.png"
    shutil.copy(src, tmp_path / "checker_red_AO.png")
    library = MaterialLibrary()
    library.add_paths([sample_dir, tmp_path])
    ao_entry = next(e for e in library.entries if e.path.name == "checker_red_AO.png")
    assert ao_entry.channel is None                       # AO is not a built-in channel

    ao = library.add_channel(Ch.custom("Ambient Occlusion", ["ao"]))
    assert ao_entry.channel == ao and ao_entry.material == "checker_red"
    materials = {m.name: m for m in library.build_materials()}
    assert ao in materials["checker_red"].maps and ao not in materials["stripes_green"].maps

    library.remove_channel(ao)
    assert ao_entry.channel is None
    assert all(ao not in m.maps for m in library.build_materials())


def test_editing_a_channel_updates_assigned_images_and_detects_waiting_ones(sample_dir, tmp_path):
    import shutil
    from pbr_atlas.core.channels import Channel as Ch

    src = sample_dir / "checker_red" / "checker_red_Metallic.png"
    shutil.copy(src, tmp_path / "checker_red_AO.png")
    shutil.copy(src, tmp_path / "stripes_green_occlusion.png")
    library = MaterialLibrary()
    ao = library.add_channel(Ch.custom("Ambient Occlusion", ["ao"], (255, 255, 255, 255)))
    library.add_paths([sample_dir, tmp_path])
    waiting = next(e for e in library.entries if e.path.name == "stripes_green_occlusion.png")
    assigned = next(e for e in library.entries if e.path.name == "checker_red_AO.png")
    assert waiting.channel is None and assigned.channel == ao

    new = library.update_channel(ao, Ch.custom("Ambient Occlusion", ["ao", "occlusion"], (10, 20, 30, 255)))
    assert waiting.channel == new and waiting.material == "stripes_green"   # now detected
    assert assigned.channel.default_color == (10, 20, 30, 255)             # entries carry the new definition
    assert len(library.registry.channels) == 5
    materials = {m.name: m for m in library.build_materials()}
    assert new in materials["stripes_green"].maps
