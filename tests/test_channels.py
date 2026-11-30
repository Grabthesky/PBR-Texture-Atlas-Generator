import pytest

from pbr_atlas.core.channels import Channel, detect_channel

B, N, R, M = Channel.BASE_COLOR, Channel.NORMAL, Channel.ROUGHNESS, Channel.METALLIC


@pytest.mark.parametrize(
    "filename, material, channel",
    [
        ("brick_BaseColor.png", "brick", B),
        ("Brick_Base_Color.png", "Brick", B),
        ("BrickWall_Albedo.jpg", "BrickWall", B),
        ("wood-diffuse.png", "wood", B),
        ("wood_nrm.png", "wood", N),
        ("wood_Normal_GL.png", "wood", N),
        ("Rock_NormalMap.png", "Rock", N),
        ("Rock_Normal_2K.png", "Rock_2K", N),
        ("plate_Roughness.tga", "plate", R),
        ("plate_rough.png", "plate", R),
        ("plate_Metallic.png", "plate", M),
        ("plate_metalness_4k.png", "plate_4k", M),
        ("T_Rock_BC.png", "T_Rock", B),
        ("metal_plate_albedo.png", "metal_plate", B),
        ("checker_red_BaseColor.png", "checker_red", B),
    ],
)
def test_detection(filename, material, channel):
    result = detect_channel(filename)
    assert result.channel is channel
    assert result.material == material


@pytest.mark.parametrize("filename", ["texture.png", "photo_001.png", "brick_height.png"])
def test_unknown_channel_is_none(filename):
    assert detect_channel(filename).channel is None


# ---- custom channels ---------------------------------------------------------------------------

from pbr_atlas.core.channels import (  # noqa: E402
    BUILTIN_CHANNELS, CHANNEL_PRESETS, ChannelRegistry, sort_channels,
)


def _registry_with_presets():
    registry = ChannelRegistry()
    added = {p.label: registry.add(p) for p in CHANNEL_PRESETS}
    return registry, added


def test_registry_starts_with_the_four_builtin_channels():
    assert ChannelRegistry().channels == BUILTIN_CHANNELS


@pytest.mark.parametrize(
    "filename, material, label",
    [
        ("brick_AO.png", "brick", "Ambient Occlusion"),
        ("brick_Ambient_Occlusion.png", "brick", "Ambient Occlusion"),
        ("brick_ambientOcclusion_2K.png", "brick_2K", "Ambient Occlusion"),
        ("glass_Opacity.png", "glass", "Alpha"),
        ("glass_alpha.png", "glass", "Alpha"),
        ("rock_Displacement.png", "rock", "Height"),
        ("lamp_Emissive.png", "lamp", "Emissive"),
    ],
)
def test_custom_channel_detection(filename, material, label):
    registry, added = _registry_with_presets()
    result = registry.detect(filename)
    assert result.channel == added[label]
    assert result.material == material


def test_custom_keywords_are_unknown_until_the_channel_is_registered():
    assert detect_channel("brick_AO.png").channel is None
    registry = ChannelRegistry()
    registry.add(Channel.custom("Ambient Occlusion", ["ao"]))
    assert registry.detect("brick_AO.png").channel is not None


def test_builtin_keywords_win_over_custom_ones():
    registry = ChannelRegistry()
    registry.add(Channel.custom("Weird", ["normal", "weird"]))
    assert registry.detect("x_normal.png").channel is Channel.NORMAL


def test_channel_registry_rejects_duplicates_and_builtin_removal():
    registry = ChannelRegistry()
    ao = registry.add(Channel.custom("Ambient Occlusion", ["ao"]))
    with pytest.raises(ValueError):
        registry.add(Channel.custom("ambient occlusion", ["x"]))          # same name
    with pytest.raises(ValueError):
        registry.add(Channel.custom("Other", ["x"], file_suffix="Normal"))  # same suffix as built-in
    with pytest.raises(ValueError):
        registry.remove(Channel.NORMAL)
    registry.remove(ao)
    assert ao not in registry.channels


def test_custom_channel_validation_and_order():
    with pytest.raises(ValueError):
        Channel.custom("   ")
    registry = ChannelRegistry()
    a = registry.add(Channel.custom("Zeta", ["z"]))
    b = registry.add(Channel.custom("Alpha2", ["a2"]))
    assert sort_channels([b, a, Channel.METALLIC, Channel.BASE_COLOR]) == [Channel.BASE_COLOR, Channel.METALLIC, a, b]


def test_registry_update_changes_keywords_but_keeps_identity_and_order():
    registry = ChannelRegistry()
    ao = registry.add(Channel.custom("Ambient Occlusion", ["ao"]))
    other = registry.add(Channel.custom("Alpha", ["alpha"]))
    assert registry.detect("x_occlusion.png").channel is None

    edited = Channel.custom("Ambient Occlusion", ["ao", "occlusion"], (200, 200, 200, 255))
    stored = registry.update(ao, edited)
    assert stored == ao and stored.order == ao.order and stored.default_color == (200, 200, 200, 255)
    assert registry.channels[-2] == stored and registry.channels[-1] == other      # same position
    assert registry.detect("x_occlusion.png").channel == stored


def test_registry_update_rejects_clashes_and_locks_builtin_name():
    registry = ChannelRegistry()
    ao = registry.add(Channel.custom("Ambient Occlusion", ["ao"]))
    registry.add(Channel.custom("Alpha", ["alpha"]))
    with pytest.raises(ValueError):
        registry.update(ao, Channel.custom("alpha", ["ao"]))                        # name taken
    with pytest.raises(ValueError):
        registry.update(ao, Channel.custom("Ambient Occlusion", ["ao"], file_suffix="Alpha"))
    renamed = registry.update(Channel.NORMAL, Channel.custom("Bumpy", ["normal", "bumpmap"], file_suffix="Zzz"))
    assert (renamed.label, renamed.file_suffix, renamed.key) == ("Normal", "Normal", "normal")
    assert registry.detect("rock_bumpmap.png").channel == Channel.NORMAL
