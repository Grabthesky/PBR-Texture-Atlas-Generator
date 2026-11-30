"""Preferences (automatic) and project files (explicit)."""

import json
import shutil
from pathlib import Path

import pytest

from pbr_atlas.core.atlas import AtlasSettings, GroupSpec, generate_atlases
from pbr_atlas.core.channels import CHANNEL_PRESETS, Channel, ChannelRegistry
from pbr_atlas.core.library import MaterialLibrary
from pbr_atlas.core.packer import Heuristic
from pbr_atlas.core.persistence import (
    Preferences, ProjectError, apply_project, build_project_data, channel_from_dict, channel_to_dict,
    config_dir, load_preferences, load_project, save_preferences, save_project, settings_from_dict,
    settings_to_dict,
)
from pbr_atlas.core.verification import verify_atlas_set


# ---- preferences ----------------------------------------------------------------------------------

def test_config_dir_honours_the_override(tmp_path, monkeypatch):
    monkeypatch.setenv("PBR_ATLAS_CONFIG_DIR", str(tmp_path / "x"))
    assert config_dir() == tmp_path / "x"


def test_config_dir_on_windows_uses_appdata(monkeypatch, tmp_path):
    monkeypatch.delenv("PBR_ATLAS_CONFIG_DIR")
    monkeypatch.setattr("sys.platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    assert config_dir() == tmp_path / "Roaming" / "PBRAtlasGenerator"


def test_channel_round_trip_keeps_every_field():
    ao = ChannelRegistry().add(CHANNEL_PRESETS[0])
    again = channel_from_dict(json.loads(json.dumps(channel_to_dict(ao))))
    assert again == ao
    for field in ("label", "file_suffix", "default_color", "background_color", "keywords", "order"):
        assert getattr(again, field) == getattr(ao, field)


@pytest.mark.parametrize("bad", [
    {}, {"key": "k"}, {"key": "k", "label": "L", "file_suffix": "!!!", "default_color": [0, 0, 0, 255], "background_color": [0, 0, 0, 255]},
    {"key": "k", "label": "L", "file_suffix": "L", "default_color": [0, 0, 0], "background_color": [0, 0, 0, 255]},
    {"key": "k", "label": "L", "file_suffix": "L", "default_color": [0, 0, 0, 999], "background_color": [0, 0, 0, 255]},
    {"key": "k", "label": "L", "file_suffix": "L", "default_color": [0, 0, 0, 255], "background_color": [0, 0, 0, 255], "keywords": "ao"},
    "nope",
])
def test_invalid_channel_entries_are_rejected(bad):
    with pytest.raises(ValueError):
        channel_from_dict(bad)


def test_settings_round_trip_and_validation():
    s = AtlasSettings(width=2048, height=None, padding=5, extrusion=1, heuristic=Heuristic.BOTTOM_LEFT)
    assert settings_from_dict(json.loads(json.dumps(settings_to_dict(s)))) == s
    assert settings_from_dict(settings_to_dict(AtlasSettings())).heuristic is None
    for bad in ({"heuristic": "NOPE"}, {"padding": -3}, {"width": 0}, {"padding": "x"}, "text"):
        with pytest.raises(ValueError):
            settings_from_dict(bad)


def test_preferences_round_trip_with_custom_and_edited_builtin_channels(tmp_path):
    registry = ChannelRegistry()
    registry.add(CHANNEL_PRESETS[0])
    registry.update(Channel.NORMAL, Channel.custom("x", ["normal", "bumpmap"], (1, 2, 3, 255)))
    prefs = Preferences(list(registry.channels), AtlasSettings(width=1024, padding=7), "my scene", "QUJD")
    path = save_preferences(prefs, tmp_path / "p.json")

    loaded, warnings = load_preferences(path)
    assert not warnings and loaded.export_name == "my scene" and loaded.window_geometry == "QUJD"
    assert loaded.settings.width == 1024 and loaded.settings.padding == 7

    fresh = ChannelRegistry()                                  # a "new session"
    assert fresh.restore(loaded.channels) == []
    assert [c.label for c in fresh.channels] == [c.label for c in registry.channels]
    assert fresh.detect("brick_AO.png").channel is not None
    assert fresh.detect("rock_bumpmap.png").channel == Channel.NORMAL
    assert fresh.get("normal").default_color == (1, 2, 3, 255)
    assert fresh.get("normal").label == "Normal"               # built-in name stays locked


def test_missing_preferences_file_is_normal(tmp_path):
    assert load_preferences(tmp_path / "nothing.json") == (None, [])


@pytest.mark.parametrize("content", ["{ not json", "[1, 2, 3]", ""])
def test_corrupt_preferences_are_set_aside_not_fatal(tmp_path, content):
    path = tmp_path / "settings.json"
    path.write_text(content)
    prefs, warnings = load_preferences(path)
    assert prefs is None and warnings
    assert not path.exists() and (tmp_path / "settings.json.bad").exists()   # next save starts clean


def test_partially_invalid_preferences_keep_the_valid_parts(tmp_path):
    ok = channel_to_dict(ChannelRegistry().add(CHANNEL_PRESETS[0]))
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"channels": [ok, {"key": "broken"}], "atlas_settings": {"padding": -1},
                                "export_name": "  "}))
    prefs, warnings = load_preferences(path)
    assert len(prefs.channels) == 1 and prefs.export_name == "atlas" and prefs.settings == AtlasSettings()
    assert len(warnings) == 2


def test_restore_reports_conflicts_instead_of_failing():
    registry = ChannelRegistry()
    clash = Channel.custom("Other", ["x"], file_suffix="Normal")        # suffix of a built-in
    ok = Channel.custom("Fine", ["fine"])
    warnings = registry.restore([clash, ok])
    assert len(warnings) == 1 and registry.get("fine") is not None and registry.get("other") is None


def test_save_is_atomic_and_leaves_no_temp_file(tmp_path):
    path = save_preferences(Preferences(), tmp_path / "nested" / "s.json")
    assert path.exists() and not list(path.parent.glob("*.tmp"))


# ---- projects --------------------------------------------------------------------------------------

@pytest.fixture
def work(sample_dir, tmp_path):
    """A private copy of the sample textures so that tests may move them around."""
    target = tmp_path / "work" / "textures"
    shutil.copytree(sample_dir, target)
    return target


def make_library(folder: Path) -> MaterialLibrary:
    lib = MaterialLibrary()
    lib.add_paths([folder])
    return lib


def test_project_round_trip_restores_images_assignments_groups_settings_and_channels(work, tmp_path):
    lib = make_library(work)
    ao = lib.add_channel(CHANNEL_PRESETS[0])
    a, b, c, d = lib.material_names()
    lib.group_materials([c, a], name="tiles", direction="vertical", align="center")
    manual = next(e for e in lib.entries if e.material == b and e.channel is Channel.METALLIC)
    lib.set_channel(manual, ao)                                       # a manual correction
    settings = AtlasSettings(width=1024, height=1024, padding=3, extrusion=1, heuristic=Heuristic.BEST_AREA_FIT)

    project = save_project(build_project_data(lib, settings, "scene"), tmp_path / "work" / "demo")
    assert project.name == "demo.pbratlas"

    fresh = MaterialLibrary()                                         # new session, no custom channels yet
    data, warnings = load_project(project)
    assert warnings == [] and data.settings == settings and data.export_name == "scene"
    assert apply_project(fresh, data) == []
    assert len(fresh.entries) == 16 and fresh.registry.get(ao.key) is not None
    restored = next(e for e in fresh.entries if e.path == manual.path)
    assert restored.channel == ao and restored.material == b and restored.auto_detected is False
    assert [(g.name, g.members, g.direction, g.align) for g in fresh.groups] == [("tiles", (c, a), "vertical", "center")]

    mats = fresh.build_materials()
    result = generate_atlases(mats, data.settings, fresh.resolved_groups(mats))
    assert verify_atlas_set(result, mats).ok and result.size == (1024, 1024)


def test_project_survives_moving_the_whole_folder(work, tmp_path):
    lib = make_library(work)
    project = save_project(build_project_data(lib, AtlasSettings(), "atlas"), work.parent / "p.pbratlas")
    moved = tmp_path / "elsewhere"
    shutil.move(str(work.parent), str(moved))                         # textures + project move together
    data, warnings = load_project(moved / "p.pbratlas")
    assert warnings == [] and all(img.path.exists() for img in data.images)
    assert all(moved in img.path.parents for img in data.images)      # found through the relative path


def test_project_falls_back_to_the_absolute_path_when_the_project_moves_alone(work, tmp_path):
    lib = make_library(work)
    project = save_project(build_project_data(lib, AtlasSettings(), "atlas"), work.parent / "p.pbratlas")
    lonely = tmp_path / "somewhere" / "p.pbratlas"
    lonely.parent.mkdir()
    shutil.copy(project, lonely)
    data, warnings = load_project(lonely)
    assert warnings == [] and all(img.path.exists() for img in data.images)


def test_missing_images_are_reported_and_the_rest_still_loads(work, tmp_path):
    lib = make_library(work)
    project = save_project(build_project_data(lib, AtlasSettings(), "atlas"), tmp_path / "p")
    victim = next(e for e in lib.entries if e.path.name == "dots_yellow_Normal.png")
    victim.path.unlink()
    data, _ = load_project(project)
    fresh = MaterialLibrary()
    warnings = apply_project(fresh, data)
    assert len(fresh.entries) == 15
    assert any("File not found" in w and "dots_yellow_Normal.png" in w for w in warnings)


def test_group_with_a_missing_member_is_reported(work, tmp_path):
    lib = make_library(work)
    a, b, c, d = lib.material_names()
    lib.group_materials([a, b], name="g")
    project = save_project(build_project_data(lib, AtlasSettings(), "atlas"), tmp_path / "p")
    for e in [e for e in lib.entries if e.material == b]:
        e.path.unlink()
    data, _ = load_project(project)
    fresh = MaterialLibrary()
    warnings = apply_project(fresh, data)
    assert fresh.groups == [] and any("Group 'g' was not restored" in w for w in warnings)


def test_opening_a_project_never_overwrites_your_own_channels(work, tmp_path):
    lib = make_library(work)
    lib.add_channel(Channel.custom("Ambient Occlusion", ["ao"], (255, 255, 255, 255)))
    project = save_project(build_project_data(lib, AtlasSettings(), "atlas"), tmp_path / "p")
    mine = MaterialLibrary()
    mine.add_channel(Channel.custom("Ambient Occlusion", ["ao", "occlusion"], (9, 9, 9, 255)))
    apply_project(mine, load_project(project)[0])
    mine_ao = mine.registry.get("ambient_occlusion")
    assert "occlusion" in mine_ao.keywords and mine_ao.default_color == (9, 9, 9, 255)   # yours, not the project's


@pytest.mark.parametrize("content, message", [
    ("{ nope", "Cannot read"),
    (json.dumps({"hello": 1}), "not a PBR Atlas project"),
    (json.dumps({"format": "pbr-atlas-project", "version": 99}), "newer version"),
])
def test_invalid_project_files_raise_a_clear_error(tmp_path, content, message):
    path = tmp_path / "bad.pbratlas"
    path.write_text(content)
    with pytest.raises(ProjectError, match=message):
        load_project(path)
    with pytest.raises(ProjectError):
        load_project(tmp_path / "does-not-exist.pbratlas")


def test_unknown_channel_in_a_project_leaves_the_image_unassigned(work, tmp_path):
    lib = make_library(work)
    ao = lib.add_channel(CHANNEL_PRESETS[0])
    entry = lib.entries[0]
    lib.set_channel(entry, ao)
    project = save_project(build_project_data(lib, AtlasSettings(), "atlas"), tmp_path / "p")
    raw = json.loads(project.read_text())
    raw["channels"] = []                                               # the channel definition got lost
    project.write_text(json.dumps(raw))
    fresh = MaterialLibrary()
    warnings = apply_project(fresh, load_project(project)[0])
    restored = next(e for e in fresh.entries if e.path == entry.path)
    assert restored.channel is None and any("unknown channel" in w for w in warnings)


# ---- recent list and the new preference fields -------------------------------------------------------

from pbr_atlas.core.persistence import MAX_RECENT, add_recent  # noqa: E402


def test_add_recent_orders_dedupes_and_caps(tmp_path):
    a, b, c = (str(tmp_path / n) for n in ("a.pbratlas", "b.pbratlas", "c.pbratlas"))
    recent = add_recent([], a)
    recent = add_recent(recent, b)
    recent = add_recent(recent, a)                       # moving an existing entry to the top
    assert recent == [a, b]
    assert add_recent(recent, c, limit=2) == [c, a]
    many = []
    for i in range(MAX_RECENT + 5):
        many = add_recent(many, tmp_path / f"{i}.pbratlas")
    assert len(many) == MAX_RECENT and many[0].endswith(f"{MAX_RECENT + 4}.pbratlas")


def test_preferences_keep_recent_projects_and_the_reminder_flag(tmp_path):
    prefs = Preferences(recent_projects=["/x/a.pbratlas", "/x/b.pbratlas"], warn_unsaved_changes=False)
    loaded, warnings = load_preferences(save_preferences(prefs, tmp_path / "s.json"))
    assert warnings == [] and loaded.recent_projects == ["/x/a.pbratlas", "/x/b.pbratlas"]
    assert loaded.warn_unsaved_changes is False
    assert Preferences().warn_unsaved_changes is True


def test_old_or_odd_preference_files_get_safe_defaults(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"version": 1}))                        # a file written by an older version
    loaded, _ = load_preferences(path)
    assert loaded.recent_projects == [] and loaded.warn_unsaved_changes is True
    path.write_text(json.dumps({"recent_projects": ["/a", 5, "", "/a", "/b"] + [f"/p{i}" for i in range(20)],
                                "warn_unsaved_changes": "yes"}))
    loaded, _ = load_preferences(path)
    assert loaded.recent_projects[:2] == ["/a", "/b"] and len(loaded.recent_projects) == MAX_RECENT
    assert loaded.warn_unsaved_changes is True                         # a non-bool value is ignored
    path.write_text(json.dumps({"recent_projects": "nope"}))
    assert load_preferences(path)[0].recent_projects == []
