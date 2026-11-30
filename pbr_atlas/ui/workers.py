"""Background generation so the window stays responsive on large atlases."""

from __future__ import annotations

import time
import traceback
from dataclasses import dataclass

from PySide6 import QtCore

from ..core.atlas import AtlasSet, AtlasSettings, generate_atlases
from ..core.library import MaterialLibrary
from ..core.material import Material
from ..core.verification import VerificationReport, verify_atlas_set


@dataclass
class GenerationResult:
    materials: list[Material]
    atlas: AtlasSet
    report: VerificationReport
    seconds: float


class GenerateWorker(QtCore.QThread):
    succeeded = QtCore.Signal(object)   # GenerationResult
    failed = QtCore.Signal(str)

    def __init__(self, library: MaterialLibrary, settings: AtlasSettings, parent=None):
        super().__init__(parent)
        self._library = library
        self._settings = settings

    def run(self) -> None:
        try:
            start = time.perf_counter()
            materials = self._library.build_materials()
            atlas = generate_atlases(materials, self._settings, self._library.resolved_groups(materials))
            report = verify_atlas_set(atlas, materials)
            self.succeeded.emit(GenerationResult(materials, atlas, report, time.perf_counter() - start))
        except Exception as exc:
            # Expected errors (LibraryError, PackingError) carry a readable message.
            detail = str(exc) if isinstance(exc, (ValueError, LookupError)) or exc.__class__.__name__ in (
                "LibraryError", "PackingError") else f"{exc}\n\n{traceback.format_exc()}"
            self.failed.emit(detail)
