"""Saving and loading: user preferences (automatic) and project files (explicit).

* Preferences: channel definitions, atlas settings, export name, window geometry. Stored in a JSON
  file in the per-user configuration folder (``%APPDATA%\\PBRAtlasGenerator`` on Windows).
* Projects (``.pbratlas``): the imported images (paths, material and channel assignments), groups,
  settings and the custom channels they use. Pixels are never stored, only paths.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .atlas import AtlasSettings, GroupSpec
from .channels import Channel, sanitize_suffix
from .library import MaterialLibrary
from .packer import Heuristic

APP_DIR_NAME = "PBRAtlasGenerator"
PREFERENCES_FILE = "settings.json"
PROJECT_EXTENSION = ".pbratlas"
PROJECT_FORMAT = "pbr-atlas-project"
FORMAT_VERSION = 1
MAX_RECENT = 10


class ProjectError(Exception):
    """The project file is missing, unreadable or not a valid project."""


# --------------------------------------------------------------------------
# Locations and low-level I/O
# --------------------------------------------------------------------------

def config_dir() -> Path:
    override = os.environ.get("PBR_ATLAS_CONFIG_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / APP_DIR_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "pbr_atlas_generator"


def _write_json(path: Path, data: dict) -> None:
    """Atomic write: a crash while saving never leaves a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


# --------------------------------------------------------------------------
# (De)serialization of the building blocks
# --------------------------------------------------------------------------

def _color(value, what: str) -> tuple[int, int, int, int]:
    if not (isinstance(value, (list, tuple)) and len(value) == 4
            and all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 255 for v in value)):
        raise ValueError(f"{what} must be four integers between 0 and 255")
    return tuple(value)  # type: ignore[return-value]


def channel_to_dict(channel: Channel) -> dict:
    return {
        "key": channel.key,
        "label": channel.label,
        "file_suffix": channel.file_suffix,
        "default_color": list(channel.default_color),
        "background_color": list(channel.background_color),
        "keywords": list(channel.keywords),
        "order": channel.order,
    }


def channel_from_dict(data: dict) -> Channel:
    if not isinstance(data, dict):
        raise ValueError("channel entry is not an object")
    key, label = data.get("key"), data.get("label")
    if not (isinstance(key, str) and key.strip() and isinstance(label, str) and label.strip()):
        raise ValueError("a channel needs a key and a label")
    suffix = sanitize_suffix(str(data.get("file_suffix", "")))
    if not suffix:
        raise ValueError(f"channel '{label}' has no valid file suffix")
    keywords = data.get("keywords", [])
    if not (isinstance(keywords, list) and all(isinstance(k, str) for k in keywords)):
        raise ValueError(f"channel '{label}' has invalid keywords")
    order = data.get("order", 1000)
    return Channel(
        key=key,
        label=label.strip(),
        file_suffix=suffix,
        default_color=_color(data.get("default_color"), "default_color"),
        background_color=_color(data.get("background_color"), "background_color"),
        keywords=tuple(keywords),
        order=order if isinstance(order, int) and not isinstance(order, bool) else 1000,
    )


def settings_to_dict(s: AtlasSettings) -> dict:
    return {
        "width": s.width,
        "height": s.height,
        "padding": s.padding,
        "extrusion": s.extrusion,
        "heuristic": s.heuristic.name if s.heuristic else None,
        "max_auto_size": s.max_auto_size,
    }


def settings_from_dict(data: dict) -> AtlasSettings:
    if not isinstance(data, dict):
        raise ValueError("settings entry is not an object")
    heuristic = data.get("heuristic")
    if heuristic is not None and heuristic not in Heuristic.__members__:
        raise ValueError(f"unknown heuristic '{heuristic}'")
    try:
        return AtlasSettings(
            width=data.get("width"),
            height=data.get("height"),
            padding=data.get("padding", 2),
            extrusion=data.get("extrusion", 2),
            heuristic=Heuristic[heuristic] if heuristic else None,
            max_auto_size=data.get("max_auto_size", 8192),
        )
    except TypeError as exc:
        raise ValueError(str(exc)) from exc


def group_to_dict(g: GroupSpec) -> dict:
    return {"name": g.name, "members": list(g.members), "direction": g.direction, "align": g.align}


def group_from_dict(data: dict) -> GroupSpec:
    if not isinstance(data, dict) or not isinstance(data.get("members"), list):
        raise ValueError("invalid group entry")
    return GroupSpec(str(data.get("name", "")), tuple(str(m) for m in data["members"]),
                     str(data.get("direction", "horizontal")), str(data.get("align", "start")))


# --------------------------------------------------------------------------
# Preferences
# --------------------------------------------------------------------------

@dataclass
class Preferences:
    channels: list[Channel] = field(default_factory=list)
    settings: AtlasSettings = field(default_factory=AtlasSettings)
    export_name: str = "atlas"
    window_geometry: str = ""     # base64 of Qt's saveGeometry(); empty = default
    recent_projects: list[str] = field(default_factory=list)   # most recent first
    warn_unsaved_changes: bool = True


def add_recent(recent: list[str], path: str | Path, limit: int = MAX_RECENT) -> list[str]:
    """Put ``path`` first in the recent list (no duplicates; Windows paths compare case-insensitively)."""
    new = os.path.abspath(str(path))
    key = os.path.normcase(new)
    rest = [r for r in recent if os.path.normcase(r) != key]
    return ([new] + rest)[:limit]


def save_preferences(prefs: Preferences, path: Path | None = None) -> Path:
    path = path or config_dir() / PREFERENCES_FILE
    _write_json(path, {
        "format": "pbr-atlas-preferences",
        "version": FORMAT_VERSION,
        "channels": [channel_to_dict(c) for c in prefs.channels],
        "atlas_settings": settings_to_dict(prefs.settings),
        "export_name": prefs.export_name,
        "window_geometry": prefs.window_geometry,
        "recent_projects": prefs.recent_projects[:MAX_RECENT],
        "warn_unsaved_changes": prefs.warn_unsaved_changes,
    })
    return path


def load_preferences(path: Path | None = None) -> tuple[Preferences | None, list[str]]:
    """Returns (preferences or None, warnings). A missing file is normal; a corrupt one is set aside."""
    path = path or config_dir() / PREFERENCES_FILE
    if not path.exists():
        return None, []
    warnings: list[str] = []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("not a JSON object")
    except (OSError, ValueError) as exc:
        bad = path.with_name(path.name + ".bad")
        try:
            os.replace(path, bad)
            warnings.append(f"Settings file was unreadable ({exc}); it was moved to {bad.name}")
        except OSError:
            warnings.append(f"Settings file is unreadable ({exc}) and was ignored")
        return None, warnings

    prefs = Preferences()
    for entry in raw.get("channels", []) if isinstance(raw.get("channels"), list) else []:
        try:
            prefs.channels.append(channel_from_dict(entry))
        except ValueError as exc:
            warnings.append(f"Skipped a saved channel: {exc}")
    try:
        prefs.settings = settings_from_dict(raw.get("atlas_settings", {}))
    except ValueError as exc:
        warnings.append(f"Saved atlas settings ignored: {exc}")
    name = raw.get("export_name")
    prefs.export_name = name if isinstance(name, str) and name.strip() else "atlas"
    geometry = raw.get("window_geometry")
    prefs.window_geometry = geometry if isinstance(geometry, str) else ""
    recent = raw.get("recent_projects")
    if isinstance(recent, list):
        cleaned: list[str] = []
        for item in recent:
            if isinstance(item, str) and item.strip() and os.path.normcase(item) not in {os.path.normcase(c) for c in cleaned}:
                cleaned.append(item)
        prefs.recent_projects = cleaned[:MAX_RECENT]
    confirm = raw.get("warn_unsaved_changes")
    prefs.warn_unsaved_changes = confirm if isinstance(confirm, bool) else True
    return prefs, warnings


# --------------------------------------------------------------------------
# Projects
# --------------------------------------------------------------------------

@dataclass
class ProjectImage:
    path: Path
    material: str
    channel_key: str | None
    auto_detected: bool


@dataclass
class ProjectData:
    settings: AtlasSettings = field(default_factory=AtlasSettings)
    export_name: str = "atlas"
    channels: list[Channel] = field(default_factory=list)      # custom channels only
    images: list[ProjectImage] = field(default_factory=list)
    groups: list[GroupSpec] = field(default_factory=list)


def build_project_data(library: MaterialLibrary, settings: AtlasSettings, export_name: str) -> ProjectData:
    registry = library.registry
    return ProjectData(
        settings=settings,
        export_name=export_name,
        channels=[c for c in registry.channels if not registry.is_builtin(c)],
        images=[ProjectImage(e.path, e.material, e.channel.key if e.channel else None, e.auto_detected)
                for e in library.entries],
        groups=list(library.groups),
    )


def _relative(path: Path, base: Path) -> str | None:
    try:
        return Path(os.path.relpath(path, base)).as_posix()
    except ValueError:  # different drive on Windows
        return None


def save_project(data: ProjectData, path: str | Path) -> Path:
    path = Path(path)
    if path.suffix.lower() != PROJECT_EXTENSION:
        path = path.with_name(path.name + PROJECT_EXTENSION)
    base = path.resolve().parent
    images = []
    for img in data.images:
        item = {"path": _relative(img.path, base) or img.path.as_posix(), "abs": str(img.path),
                "material": img.material, "channel": img.channel_key, "auto": img.auto_detected}
        images.append(item)
    _write_json(path, {
        "format": PROJECT_FORMAT,
        "version": FORMAT_VERSION,
        "export_name": data.export_name,
        "atlas_settings": settings_to_dict(data.settings),
        "channels": [channel_to_dict(c) for c in data.channels],
        "images": images,
        "groups": [group_to_dict(g) for g in data.groups],
    })
    return path


def load_project(path: str | Path) -> tuple[ProjectData, list[str]]:
    """Read a project file. Raises ProjectError if it is not a valid project."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProjectError(f"Cannot read the project file: {exc}") from exc
    if not isinstance(raw, dict) or raw.get("format") != PROJECT_FORMAT:
        raise ProjectError("This file is not a PBR Atlas project")
    if not isinstance(raw.get("version"), int) or raw["version"] > FORMAT_VERSION:
        raise ProjectError("This project was saved by a newer version of the application")

    warnings: list[str] = []
    data = ProjectData()
    try:
        data.settings = settings_from_dict(raw.get("atlas_settings", {}))
    except ValueError as exc:
        warnings.append(f"Project atlas settings ignored: {exc}")
    name = raw.get("export_name")
    data.export_name = name if isinstance(name, str) and name.strip() else "atlas"
    for entry in raw.get("channels", []) if isinstance(raw.get("channels"), list) else []:
        try:
            data.channels.append(channel_from_dict(entry))
        except ValueError as exc:
            warnings.append(f"Skipped a channel of the project: {exc}")

    base = path.resolve().parent
    for entry in raw.get("images", []) if isinstance(raw.get("images"), list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("material"), str):
            warnings.append("Skipped an invalid image entry")
            continue
        relative, absolute = entry.get("path"), entry.get("abs")
        candidates = []
        if isinstance(relative, str) and relative:
            candidates.append((base / relative).resolve() if not Path(relative).is_absolute() else Path(relative))
        if isinstance(absolute, str) and absolute:
            candidates.append(Path(absolute))
        chosen = next((c for c in candidates if c.exists()), candidates[0] if candidates else None)
        if chosen is None:
            warnings.append(f"Skipped an image without a path ({entry.get('material')})")
            continue
        channel = entry.get("channel")
        data.images.append(ProjectImage(chosen, entry["material"], channel if isinstance(channel, str) else None,
                                        bool(entry.get("auto", False))))
    for entry in raw.get("groups", []) if isinstance(raw.get("groups"), list) else []:
        try:
            data.groups.append(group_from_dict(entry))
        except ValueError as exc:
            warnings.append(f"Skipped a group of the project: {exc}")
    return data, warnings


def apply_project(library: MaterialLibrary, data: ProjectData) -> list[str]:
    """Replace the library content by the project. Returns warnings (missing files, conflicts...)."""
    warnings: list[str] = []
    library.clear()
    for channel in data.channels:                 # custom channels the project uses; yours are never overwritten
        if library.registry.get(channel.key) is None:
            try:
                library.registry.add(channel)
            except ValueError as exc:
                warnings.append(f"Channel '{channel.label}' could not be added: {exc}")

    present = [img for img in data.images if img.path.exists()]
    for img in data.images:
        if not img.path.exists():
            warnings.append(f"File not found: {img.path}")
    report = library.add_paths([img.path for img in present])
    warnings.extend(f"{p.name}: {msg}" for p, msg in report.errors)

    by_path = {e.path: e for e in library.entries}
    for img in present:
        entry = by_path.get(img.path.resolve())
        if entry is None:
            continue
        channel = None
        if img.channel_key is not None:
            channel = library.registry.get(img.channel_key)
            if channel is None:
                warnings.append(f"{img.path.name}: unknown channel '{img.channel_key}', left unassigned")
        entry.channel = channel
        entry.material = img.material
        entry.auto_detected = img.auto_detected and channel is not None

    for group in data.groups:
        try:
            library.group_materials(group.members, group.name, group.direction, group.align)
        except ValueError as exc:
            warnings.append(f"Group '{group.name}' was not restored: {exc}")
    return warnings
