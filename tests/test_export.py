import json

import numpy as np
from PIL import Image

from pbr_atlas.core.atlas import AtlasSettings, generate_atlases
from pbr_atlas.core.channels import CHANNELS
from pbr_atlas.core.export import export_atlases, sanitize_basename


def test_export_writes_one_png_per_channel_and_metadata(materials, tmp_path):
    result = generate_atlases(materials, AtlasSettings(padding=2, extrusion=2))
    files = export_atlases(result, tmp_path / "out", "my atlas")
    names = {f.name for f in files}
    assert names == {f"my atlas_{c.file_suffix}.png" for c in CHANNELS} | {"my atlas.json"}

    # PNG round trip is lossless
    for channel in CHANNELS:
        loaded = np.asarray(Image.open(tmp_path / "out" / f"my atlas_{channel.file_suffix}.png").convert("RGBA"))
        assert np.array_equal(loaded, result.images[channel])

    meta = json.loads((tmp_path / "out" / "my atlas.json").read_text())
    assert meta["atlas"] == {"width": result.size[0], "height": result.size[1]}
    for m in materials:
        assert meta["materials"][m.name]["rect"] == result.layout.placements[m.name].rect.to_dict()


def test_basename_is_sanitized():
    assert sanitize_basename("a/b:c*") == "a_b_c_"
    assert sanitize_basename("   ") == "atlas"
