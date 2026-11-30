"""Write packaging/version_info.txt (the Windows 'Details' tab of the .exe) from pbr_atlas.__version__."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pbr_atlas import __version__  # noqa: E402

TEMPLATE = """VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({a}, {b}, {c}, 0),
    prodvers=({a}, {b}, {c}, 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', ''),
        StringStruct('FileDescription', 'PBR Texture Atlas Generator'),
        StringStruct('FileVersion', '{v}'),
        StringStruct('InternalName', 'PBRAtlasGenerator'),
        StringStruct('OriginalFilename', 'PBRAtlasGenerator.exe'),
        StringStruct('ProductName', 'PBR Texture Atlas Generator'),
        StringStruct('ProductVersion', '{v}')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def render(version: str = __version__) -> str:
    parts = [int(p) for p in version.split(".")[:3]] + [0, 0, 0]
    return TEMPLATE.format(a=parts[0], b=parts[1], c=parts[2], v=f"{parts[0]}.{parts[1]}.{parts[2]}.0")


if __name__ == "__main__":
    target = ROOT / "packaging" / "version_info.txt"
    target.write_text(render(), encoding="utf-8")
    print(f"Wrote {target} for version {__version__}")
