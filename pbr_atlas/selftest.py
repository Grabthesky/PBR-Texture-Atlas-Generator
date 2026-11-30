"""Self-test of an installed/packaged application: ``PBRAtlasGenerator.exe --selftest``.

It exercises the whole pipeline (sample textures, import, groups, packing, verification, export, project
save/load, Qt window, background thread) in a temporary folder and a temporary configuration folder, so it
never touches your own settings. Exit code 0 = everything works. A log is written to ``selftest.log``.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import traceback
from pathlib import Path

import numpy as np
from PIL import Image

from . import __version__
from .core.atlas import AtlasSettings, generate_atlases
from .core.channels import CHANNELS, Channel
from .core.export import export_atlases
from .core.library import MaterialLibrary
from .core.persistence import apply_project, build_project_data, config_dir, load_project, save_project
from .core.testdata import generate_test_materials
from .core.verification import verify_atlas_set


def _check(condition: bool, message: str, log: list[str]) -> None:
    log.append(("ok    " if condition else "FAIL  ") + message)
    if not condition:
        raise AssertionError(message)


def run_core_checks(work: Path, log: list[str] | None = None) -> list[str]:
    """Everything that does not need Qt. Raises AssertionError on the first failed check."""
    log = [] if log is None else log
    samples = work / "samples"
    generate_test_materials(samples)

    library = MaterialLibrary()
    report = library.add_paths([samples])
    _check(len(report.added) == 16 and not report.errors, "imported the 16 sample textures", log)
    _check(len(library.overview()) == 4 and all(len(o.channels) == 4 for o in library.overview()),
           "detected 4 materials x 4 channels from the file names", log)

    a, b, c, d = library.material_names()
    library.group_materials([a, b], name="pair", direction="horizontal")
    materials = library.build_materials()
    atlas = generate_atlases(materials, AtlasSettings(padding=2, extrusion=2), library.resolved_groups(materials))
    _check(set(atlas.images) == set(CHANNELS), "generated one atlas per channel", log)
    verification = verify_atlas_set(atlas, materials)
    _check(verification.ok, "all synchronization checks pass (" + str(len(verification.checks)) + " checks)", log)

    out = export_atlases(atlas, work / "export", "selftest")
    pngs = [p for p in out if p.suffix == ".png"]
    _check(len(pngs) == 4 and any(p.suffix == ".json" for p in out), "exported 4 PNG atlases and the JSON", log)
    for channel in CHANNELS:
        loaded = np.asarray(Image.open(work / "export" / f"selftest_{channel.file_suffix}.png").convert("RGBA"))
        _check(np.array_equal(loaded, atlas.images[channel]), f"{channel.label} PNG round-trips losslessly", log)

    project = save_project(build_project_data(library, AtlasSettings(), "selftest"), work / "project")
    fresh = MaterialLibrary()
    warnings = apply_project(fresh, load_project(project)[0])
    _check(not warnings and len(fresh.entries) == 16 and len(fresh.groups) == 1,
           "project file saved and restored (images, assignments, group)", log)
    return log


def run_gui_checks(work: Path, log: list[str]) -> None:
    """Window, preview, background thread. Needs a QApplication."""
    from PySide6 import QtCore, QtWidgets

    from .ui.main_window import MainWindow

    window = MainWindow()
    try:
        window.import_paths([work / "samples"])
        _check(len(window.library.entries) == 16, "window imported the samples", log)
        loop = QtCore.QEventLoop()
        outcome: list[bool] = []
        window.generation_finished.connect(lambda ok: (outcome.append(ok), loop.quit()))
        QtCore.QTimer.singleShot(60_000, loop.quit)
        window.generate()
        loop.exec()
        _check(bool(outcome and outcome[0]) and window.result is not None and window.result.report.ok,
               "background generation finished and verified", log)
        for channel in window.library.registry.channels:
            window.preview.select_channel(channel)
        _check(window._pixmap_available(), "preview renders the atlas", log)
        _check(not window.grab().isNull(), "window renders", log)
        _check(not window.windowIcon().isNull(), "application icon loaded", log)
    finally:
        window.warn_unsaved_changes = False
        window.close()
        QtWidgets.QApplication.processEvents()


def run_selftest(with_gui: bool = True) -> int:
    """Run everything, write ``selftest.log`` next to the user's settings. Returns the exit code."""
    real_config = config_dir()                       # where the log goes (computed before isolating)
    work = Path(tempfile.mkdtemp(prefix="pbr_atlas_selftest_"))
    previous = os.environ.get("PBR_ATLAS_CONFIG_DIR")
    os.environ["PBR_ATLAS_CONFIG_DIR"] = str(work / "config")     # never touch the user's settings
    log = [f"PBR Texture Atlas Generator {__version__} self-test"]
    code = 0
    try:
        run_core_checks(work, log)
        if with_gui:
            run_gui_checks(work, log)
        log.append("RESULT: PASS")
    except Exception:
        code = 1
        log.append("RESULT: FAIL")
        log.append(traceback.format_exc())
    finally:
        if previous is None:
            os.environ.pop("PBR_ATLAS_CONFIG_DIR", None)
        else:
            os.environ["PBR_ATLAS_CONFIG_DIR"] = previous
        shutil.rmtree(work, ignore_errors=True)
        try:
            real_config.mkdir(parents=True, exist_ok=True)
            (real_config / "selftest.log").write_text("\n".join(log) + "\n", encoding="utf-8")
        except OSError:
            pass
    print("\n".join(log))
    return code
