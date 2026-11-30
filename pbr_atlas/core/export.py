"""Export atlases as PNG plus a JSON file describing where every material lives."""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

from .atlas import AtlasSet
from .channels import sort_channels


def sanitize_basename(name: str) -> str:
    cleaned = re.sub(r"[^\w\-. ]", "_", name.strip()).strip(" .")
    return cleaned or "atlas"


def build_metadata(atlas: AtlasSet, basename: str = "atlas") -> dict:
    layout = atlas.layout
    s = layout.settings
    W, H = layout.width, layout.height
    materials = {}
    for name, p in layout.placements.items():
        r = p.rect
        materials[name] = {
            "rect": r.to_dict(),
            "slot": p.slot.to_dict(),
            "uv_top_left_origin": {
                "min": [r.x / W, r.y / H],
                "max": [r.right / W, r.bottom / H],
            },
            "uv_bottom_left_origin": {
                "min": [r.x / W, 1 - r.bottom / H],
                "max": [r.right / W, 1 - r.y / H],
            },
        }
    return {
        "atlas": {"width": W, "height": H},
        "settings": {
            "padding": s.padding,
            "extrusion": s.extrusion,
            "heuristic": s.heuristic.value if s.heuristic else "best of all",
        },
        "channels": {c.key: f"{basename}_{c.file_suffix}.png" for c in sort_channels(atlas.images)},
        "groups": {
            g.name: {"rect": g.rect.to_dict(), "members": list(g.members),
                     "direction": g.direction, "align": g.align}
            for g in layout.groups.values()
        },
        "materials": materials,
    }


def _to_image(arr: np.ndarray) -> Image.Image:
    # Drop the alpha channel when it is fully opaque (the pixels stay identical).
    if (arr[..., 3] == 255).all():
        return Image.fromarray(np.ascontiguousarray(arr[..., :3]))
    return Image.fromarray(arr)


def export_atlases(
    atlas: AtlasSet,
    directory: str | Path,
    basename: str = "atlas",
    write_metadata: bool = True,
) -> list[Path]:
    """Write ``<basename>_<Channel>.png`` for every generated channel (+ ``<basename>.json``)."""
    out_dir = Path(directory)
    out_dir.mkdir(parents=True, exist_ok=True)
    basename = sanitize_basename(basename)
    written: list[Path] = []
    for channel in sort_channels(atlas.images):
        arr = atlas.images[channel]
        path = out_dir / f"{basename}_{channel.file_suffix}.png"
        _to_image(arr).save(path, format="PNG")
        written.append(path)
    if write_metadata:
        meta_path = out_dir / f"{basename}.json"
        meta_path.write_text(json.dumps(build_metadata(atlas, basename), indent=2), encoding="utf-8")
        written.append(meta_path)
    return written
