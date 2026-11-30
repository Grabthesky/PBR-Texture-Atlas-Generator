# -*- mode: python ; coding: utf-8 -*-
# PyInstaller recipe: one folder (dist/PBRAtlasGenerator) with PBRAtlasGenerator.exe inside.
# Build with:  python -m PyInstaller --noconfirm --clean pbr_atlas.spec   (build_windows.bat does it all)
from pathlib import Path

root = Path(SPECPATH)
version_file = root / "packaging" / "version_info.txt"

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    datas=[(str(root / "pbr_atlas" / "assets"), "pbr_atlas/assets")],
    hiddenimports=[],
    excludes=["tkinter", "pytest", "_pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PBRAtlasGenerator",
    console=False,                       # a windowed application (errors go to error.log, see pbr_atlas/crashlog.py)
    icon=str(root / "pbr_atlas" / "assets" / "icon.ico"),
    version=str(version_file) if version_file.exists() else None,
    upx=False,                           # UPX-packed executables trigger more antivirus false positives
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="PBRAtlasGenerator",
)
