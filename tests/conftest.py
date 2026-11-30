import os

import pytest

# Headless Qt for every test module, however they are selected or ordered.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pbr_atlas.core.library import MaterialLibrary
from pbr_atlas.core.testdata import generate_test_materials


@pytest.fixture(autouse=True)
def isolated_config_dir(tmp_path, monkeypatch):
    """Tests must never read or write the real user configuration."""
    monkeypatch.setenv("PBR_ATLAS_CONFIG_DIR", str(tmp_path / "config"))


@pytest.fixture(scope="session")
def sample_dir(tmp_path_factory):
    folder = tmp_path_factory.mktemp("samples")
    generate_test_materials(folder)
    return folder


@pytest.fixture(scope="session")
def materials(sample_dir):
    library = MaterialLibrary()
    report = library.add_paths([sample_dir])
    assert not report.errors
    return library.build_materials()
