"""Regenerate the synthetic test materials into ./test_textures (or a folder given as argument)."""

import sys
from pathlib import Path

from pbr_atlas.core.testdata import generate_test_materials

if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "test_textures"
    files = generate_test_materials(target)
    print(f"Wrote {len(files)} textures to {target}")
