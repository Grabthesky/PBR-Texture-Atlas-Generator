"""Packaging inputs: icon, version info, spec, installer script, build script, crash log, self-test."""

import ast
import json
import re
import sys
from pathlib import Path

import pytest
from PIL import Image

from pbr_atlas import __version__
from pbr_atlas.crashlog import LOG_NAME, install_excepthook, log_exception
from pbr_atlas.resources import asset_path
from pbr_atlas.selftest import run_core_checks, run_selftest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packaging"))


# ---- assets -----------------------------------------------------------------------------------------

def test_icon_assets_exist_and_are_valid():
    png = Image.open(asset_path("icon.png"))
    assert png.size == (256, 256) and png.mode == "RGBA"
    ico = Image.open(asset_path("icon.ico"))
    sizes = ico.info.get("sizes") or ico.ico.sizes()
    assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= set(sizes)      # Windows needs several sizes


def test_icon_generator_matches_the_committed_icon(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("generate_icon", ROOT / "generate_icon.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fresh = module.draw_icon()
    import numpy as np
    assert np.array_equal(np.asarray(fresh), np.asarray(Image.open(asset_path("icon.png")).convert("RGBA")))


# ---- version info ------------------------------------------------------------------------------------

def test_version_info_text_is_valid_and_carries_the_version():
    import make_version_info
    text = make_version_info.render("1.2.3")
    assert "filevers=(1, 2, 3, 0)" in text and "StringStruct('ProductVersion', '1.2.3.0')" in text
    compile(text, "version_info", "eval")                              # PyInstaller evaluates this file
    assert "PBRAtlasGenerator.exe" in text
    assert make_version_info.render().count(__version__) >= 2


def test_version_is_a_plain_major_minor_patch():
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)


# ---- spec / installer / build script ----------------------------------------------------------------------

def test_spec_is_valid_python_and_bundles_the_assets():
    text = (ROOT / "pbr_atlas.spec").read_text()
    ast.parse(text)
    assert 'console=False' in text and 'pbr_atlas/assets' in text and 'upx=False' in text
    assert (ROOT / "main.py").exists()


def test_installer_registers_the_project_extension_and_matches_the_app():
    iss = (ROOT / "installer" / "PBRAtlasGenerator.iss").read_text()
    from pbr_atlas.core.persistence import PROJECT_EXTENSION
    assert f"Software\\Classes\\{PROJECT_EXTENSION}" in iss
    assert '"""{app}\\{#MyAppExe}"" ""%1"""' in iss                      # the path of the file is passed as argument
    assert "ChangesAssociations=yes" in iss and "PrivilegesRequired=lowest" in iss
    assert "PBRAtlasGenerator.exe" in iss
    guid = re.search(r"AppId=\{\{([0-9A-F-]{36})\}", iss)
    assert guid, "the installer needs a fixed AppId"
    assert (ROOT / "pbr_atlas" / "assets" / "icon.ico").exists()


def test_build_script_runs_the_selftest_and_stops_on_errors():
    bat = (ROOT / "build_windows.bat").read_bytes()
    assert b"\r\n" in bat and b"\\x27" not in bat                       # Windows line endings, no leftover escapes
    text = bat.decode()
    for needle in ("pytest", "PyInstaller", "--selftest", "start /wait", "iscc", ":fail", "--skip-tests",
                   "make_version_info.py", "PBRAtlasGenerator.iss"):
        assert needle in text or needle.lower() in text.lower()
    assert text.count("|| goto :fail") >= 5


def test_requirements_files():
    build = (ROOT / "requirements-build.txt").read_text()
    assert "-r requirements.txt" in build and "pyinstaller" in build.lower()
    runtime = (ROOT / "requirements.txt").read_text().lower()
    assert "pyinstaller" not in runtime and "pyside6" in runtime


# ---- crash log ----------------------------------------------------------------------------------------------

def _raise_and_catch():
    try:
        raise ValueError("boom 123")
    except ValueError:
        return sys.exc_info()


def test_log_exception_writes_a_readable_report(tmp_path):
    path = log_exception(*_raise_and_catch(), directory=tmp_path)
    assert path == tmp_path / LOG_NAME
    text = path.read_text()
    assert "boom 123" in text and "ValueError" in text and __version__ in text and "Python" in text
    log_exception(*_raise_and_catch(), directory=tmp_path)             # appends
    assert path.read_text().count("=== ") == 2                         # two reports, one header line each


def test_log_is_trimmed_when_it_grows_too_big(tmp_path):
    from pbr_atlas import crashlog
    (tmp_path / LOG_NAME).write_text("x" * (crashlog.MAX_LOG_BYTES * 3))
    log_exception(*_raise_and_catch(), directory=tmp_path)
    assert crashlog.MAX_LOG_BYTES <= (tmp_path / LOG_NAME).stat().st_size < crashlog.MAX_LOG_BYTES + 5000


def test_excepthook_logs_and_shows_a_dialog_without_ever_raising(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)             # restored by monkeypatch afterwards
    shown = []
    install_excepthook(lambda text, path: shown.append((text, path)))
    sys.excepthook(*_raise_and_catch())
    (text, path), = shown
    assert "boom 123" in text and path.name == LOG_NAME and path.exists()

    def broken_dialog(text, path):
        raise RuntimeError("the dialog itself failed")
    install_excepthook(broken_dialog)
    sys.excepthook(*_raise_and_catch())                                # must not raise
    install_excepthook()                                               # log only
    sys.excepthook(*_raise_and_catch())


def test_keyboard_interrupt_is_not_swallowed(monkeypatch, capsys):
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    install_excepthook()
    try:
        raise KeyboardInterrupt
    except KeyboardInterrupt:
        sys.excepthook(*sys.exc_info())                                # goes to the default handler, no log


# ---- self-test ------------------------------------------------------------------------------------------------

def test_core_selftest_passes(tmp_path):
    log = run_core_checks(tmp_path)
    assert log and all(line.startswith("ok") for line in log)
    assert any("synchronization" in line for line in log)


def test_full_selftest_writes_a_log_and_does_not_touch_user_settings(tmp_path, monkeypatch):
    from pbr_atlas.core.persistence import config_dir
    from PySide6 import QtWidgets

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    assert app is not None
    real = config_dir()
    assert run_selftest() == 0
    log = (real / "selftest.log").read_text()
    assert "RESULT: PASS" in log and "background generation finished" in log
    assert not (real / "settings.json").exists()                       # the test ran in its own config folder


def test_selftest_reports_failures_with_a_nonzero_exit_code(tmp_path, monkeypatch, capsys):
    import pbr_atlas.selftest as st
    from pbr_atlas.core.persistence import config_dir

    def broken(*args, **kwargs):
        raise AssertionError("simulated failure")

    monkeypatch.setattr(st, "run_core_checks", broken)
    assert st.run_selftest(with_gui=False) == 1
    assert "RESULT: FAIL" in (config_dir() / "selftest.log").read_text()
    assert "simulated failure" in capsys.readouterr().out
