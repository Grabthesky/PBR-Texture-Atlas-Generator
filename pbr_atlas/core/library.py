"""MaterialLibrary: the imported images, their material/channel assignment, and Material building."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from concurrent.futures import ThreadPoolExecutor

from PIL import Image

from .atlas import GroupSpec
from .channels import Channel, ChannelRegistry, sort_channels
from .imageio import is_supported_image, load_rgba
from .material import Material
from .parallel import max_workers

THUMBNAIL_SIZE = 64


class LibraryError(Exception):
    """The library cannot produce materials (conflicts, nothing assigned, unreadable file)."""


@dataclass(eq=False)
class ImageEntry:
    path: Path
    material: str
    channel: Channel | None
    width: int
    height: int
    thumbnail: Image.Image
    auto_detected: bool
    notes: list[str] = field(default_factory=list)


@dataclass
class ImportReport:
    added: list[ImageEntry] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)
    errors: list[tuple[Path, str]] = field(default_factory=list)


@dataclass
class MaterialOverview:
    name: str
    channels: dict[Channel, list[ImageEntry]]

    @property
    def reference_size(self) -> tuple[int, int]:
        base = self.channels.get(Channel.BASE_COLOR)
        if base:
            return base[0].width, base[0].height
        best = max((e for es in self.channels.values() for e in es), key=lambda e: e.width * e.height)
        return best.width, best.height


class MaterialLibrary:
    def __init__(self) -> None:
        self.entries: list[ImageEntry] = []
        self.registry = ChannelRegistry()
        self.groups: list[GroupSpec] = []

    # -- importing ------------------------------------------------------------

    def add_paths(self, paths: Iterable[str | Path]) -> ImportReport:
        """Import files and/or folders (folders are searched recursively)."""
        report = ImportReport()
        files: list[Path] = []
        for raw in paths:
            p = Path(raw)
            if p.is_dir():
                files.extend(sorted(f for f in p.rglob("*") if f.is_file() and is_supported_image(f)))
            elif p.is_file():
                if is_supported_image(p):
                    files.append(p)
                else:
                    report.errors.append((p, "Unsupported file type"))
            else:
                report.errors.append((p, "File not found"))

        known = {e.path for e in self.entries}
        todo: list[tuple[Path, Path]] = []
        for file in files:
            resolved = file.resolve()
            if resolved in known:
                report.skipped.append(file)
                continue
            known.add(resolved)
            todo.append((file, resolved))

        def build(item: tuple[Path, Path]):
            try:
                return self._make_entry(item[1], self.registry), None
            except Exception as exc:  # unreadable / corrupt image
                return None, str(exc)

        if todo:  # decoding images releases the GIL, so threads give a real speed-up
            with ThreadPoolExecutor(max_workers=max_workers(len(todo))) as pool:
                results = list(pool.map(build, todo))
            for (file, _), (entry, error) in zip(todo, results):
                if entry is None:
                    report.errors.append((file, error))
                else:
                    self.entries.append(entry)
                    report.added.append(entry)
        return report

    @staticmethod
    def _make_entry(path: Path, registry: ChannelRegistry) -> ImageEntry:
        detection = registry.detect(path.name)
        pixels, warnings = load_rgba(path)
        height, width = pixels.shape[:2]
        thumb = Image.fromarray(pixels)
        thumb.thumbnail((THUMBNAIL_SIZE, THUMBNAIL_SIZE))
        material = detection.material or path.parent.name or "material"
        return ImageEntry(
            path=path,
            material=material,
            channel=detection.channel,
            width=width,
            height=height,
            thumbnail=thumb,
            auto_detected=detection.channel is not None,
            notes=warnings,
        )

    # -- channels ----------------------------------------------------------------

    def add_channel(self, channel: Channel) -> Channel:
        """Register a custom channel and re-run detection on the still-unassigned images."""
        stored = self.registry.add(channel)
        self.redetect_unassigned()
        return stored

    def update_channel(self, old: Channel, new: Channel) -> Channel:
        """Edit a channel (keywords, colours, name...). Images keep their assignment; images still
        unassigned are re-checked against the new keywords."""
        stored = self.registry.update(old, new)
        for e in self.entries:
            if e.channel == stored:
                e.channel = stored
        self.redetect_unassigned()
        return stored

    def remove_channel(self, channel: Channel) -> None:
        """Unregister a custom channel; images assigned to it become unassigned."""
        self.registry.remove(channel)
        for e in self.entries:
            if e.channel == channel:
                e.channel = None
                e.auto_detected = False

    def redetect_unassigned(self) -> int:
        """Try to detect a channel for images that have none. Returns how many were assigned."""
        count = 0
        for e in self.entries:
            if e.channel is None:
                detection = self.registry.detect(e.path.name)
                if detection.channel is not None:
                    e.channel = detection.channel
                    e.material = detection.material or e.path.parent.name or "material"
                    e.auto_detected = True
                    count += 1
        return count

    # -- editing ---------------------------------------------------------------

    def remove(self, entries: Iterable[ImageEntry]) -> None:
        doomed = {id(e) for e in entries}
        self.entries = [e for e in self.entries if id(e) not in doomed]
        self.prune_groups()

    def clear(self) -> None:
        self.entries.clear()
        self.groups.clear()

    def set_channel(self, entry: ImageEntry, channel: Channel | None) -> None:
        entry.channel = channel
        entry.auto_detected = False

    def set_material(self, entry: ImageEntry, name: str) -> None:
        name = name.strip()
        if not name:
            raise ValueError("Material name cannot be empty")
        old = entry.material
        entry.material = name
        if old != name and all(e.material != old for e in self.entries):
            self._rename_in_groups(old, name)   # the whole material was renamed: keep its group

    # -- groups ------------------------------------------------------------------

    def group_of(self, material: str) -> GroupSpec | None:
        return next((g for g in self.groups if material in g.members), None)

    def next_group_name(self) -> str:
        taken = {g.name for g in self.groups}
        n = 1
        while f"Group {n}" in taken:
            n += 1
        return f"Group {n}"

    def group_materials(
        self,
        members: Iterable[str],
        name: str | None = None,
        direction: str = "horizontal",
        align: str = "start",
    ) -> GroupSpec:
        """Keep ``members`` adjacent. A material belongs to one group at a time: it leaves its old one."""
        members = tuple(members)
        known = {e.material for e in self.entries}
        missing = [m for m in members if m not in known]
        if missing:
            raise ValueError(f"Unknown material(s): {', '.join(missing)}")
        name = (name or self.next_group_name()).strip()
        if any(g.name == name for g in self.groups):
            raise ValueError(f"A group named '{name}' already exists")
        spec = GroupSpec(name, members, direction, align)   # validates size, duplicates, options
        self._remove_members(set(members))
        self.groups.append(spec)
        return spec

    def update_group(self, old_name: str, spec: GroupSpec) -> GroupSpec:
        """Replace the group ``old_name`` by ``spec`` (new name, members, order, direction, alignment).

        The group keeps its position in the list. Materials taken from other groups leave them.
        """
        index = next((i for i, g in enumerate(self.groups) if g.name == old_name), None)
        if index is None:
            raise ValueError(f"Unknown group '{old_name}'")
        if spec.name != old_name and any(g.name == spec.name for g in self.groups):
            raise ValueError(f"A group named '{spec.name}' already exists")
        known = {e.material for e in self.entries}
        missing = [m for m in spec.members if m not in known]
        if missing:
            raise ValueError(f"Unknown material(s): {', '.join(missing)}")
        self.groups = [g for g in self.groups if g.name != old_name]
        self._remove_members(set(spec.members))
        self.groups.insert(min(index, len(self.groups)), spec)
        return spec

    def ungroup(self, name: str) -> None:
        self.groups = [g for g in self.groups if g.name != name]

    def _remove_members(self, names: set[str]) -> None:
        rebuilt = []
        for g in self.groups:
            kept = tuple(m for m in g.members if m not in names)
            if len(kept) >= 2:
                rebuilt.append(GroupSpec(g.name, kept, g.direction, g.align))
        self.groups = rebuilt

    def _rename_in_groups(self, old: str, new: str) -> None:
        rebuilt = []
        for g in self.groups:
            if old in g.members:
                members = tuple(dict.fromkeys(new if m == old else m for m in g.members))
                if len(members) < 2:
                    continue
                g = GroupSpec(g.name, members, g.direction, g.align)
            rebuilt.append(g)
        self.groups = rebuilt

    def prune_groups(self) -> None:
        """Drop members that no longer exist; groups left with fewer than two materials disappear."""
        known = {e.material for e in self.entries}
        self._remove_members({m for g in self.groups for m in g.members if m not in known})

    def resolved_groups(self, materials) -> list[GroupSpec]:
        """The groups to pack with these built materials (members without maps are left out)."""
        available = {m.name for m in materials}
        out = []
        for g in self.groups:
            kept = tuple(m for m in g.members if m in available)
            if len(kept) >= 2:
                out.append(GroupSpec(g.name, kept, g.direction, g.align))
        return out

    # -- queries ---------------------------------------------------------------

    def material_names(self) -> list[str]:
        seen: dict[str, None] = {}
        for e in self.entries:
            seen.setdefault(e.material, None)
        return list(seen)

    def conflicts(self) -> dict[tuple[str, Channel], list[ImageEntry]]:
        """(material, channel) pairs claimed by more than one image."""
        groups: dict[tuple[str, Channel], list[ImageEntry]] = {}
        for e in self.entries:
            if e.channel is not None:
                groups.setdefault((e.material, e.channel), []).append(e)
        return {k: v for k, v in groups.items() if len(v) > 1}

    def overview(self) -> list[MaterialOverview]:
        groups: dict[str, dict[Channel, list[ImageEntry]]] = {}
        for e in self.entries:
            if e.channel is None:
                continue
            groups.setdefault(e.material, {}).setdefault(e.channel, []).append(e)
        return [MaterialOverview(name, chans) for name, chans in groups.items()]

    # -- building ------------------------------------------------------------------

    def build_materials(self) -> list[Material]:
        """Load the pixels and build one Material per name (all maps at one resolution)."""
        conflicts = self.conflicts()
        if conflicts:
            lines = [
                f"{mat}/{ch.label}: " + ", ".join(e.path.name for e in entries)
                for (mat, ch), entries in conflicts.items()
            ]
            raise LibraryError("Several images are assigned to the same material and channel:\n" + "\n".join(lines))
        overviews = self.overview()
        if not overviews:
            raise LibraryError("No images are assigned to a channel. Import images and assign their channels first.")

        def load(entry: ImageEntry):
            try:
                return load_rgba(entry.path)
            except Exception as exc:
                raise LibraryError(f"Could not read {entry.path}: {exc}") from exc

        jobs = [(ov, channel, ov.channels[channel][0]) for ov in overviews for channel in sort_channels(ov.channels)]
        with ThreadPoolExecutor(max_workers=max_workers(len(jobs))) as pool:
            loaded = list(pool.map(lambda job: load(job[2]), jobs))

        materials: list[Material] = []
        for ov in overviews:
            maps, sources, warnings = {}, {}, []
            for (job_ov, channel, entry), (pixels, load_warnings) in zip(jobs, loaded):
                if job_ov is ov:
                    maps[channel] = pixels
                    sources[channel] = entry.path
                    warnings.extend(load_warnings)
            materials.append(Material.from_maps(ov.name, maps, sources, warnings))
        return materials
