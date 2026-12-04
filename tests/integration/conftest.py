import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent


def _build_extension(tmp_path_factory, name):
    """Build the test extension whose sources are in ``HERE / name``.

    The sources are copied to a new temporary directory and built in place,
    and that directory is returned so tests can add it to ``sys.path`` or
    ``PYTHONPATH``. It's shared by every test in the session, so tests must
    not write to it.
    """
    extension_path = tmp_path_factory.mktemp(name)
    shutil.copytree(HERE / name, extension_path, dirs_exist_ok=True)
    subprocess.run(
        [sys.executable, str(extension_path / "setup.py"), "build_ext", "--inplace"],
        check=True,
        cwd=extension_path,
        capture_output=True,
    )
    return extension_path


@pytest.fixture(scope="session")
def multithreaded_extension_path(tmp_path_factory):
    return _build_extension(tmp_path_factory, "multithreaded_extension")


@pytest.fixture(scope="session")
def misbehaving_extension_path(tmp_path_factory):
    return _build_extension(tmp_path_factory, "misbehaving_extension")


@pytest.fixture(scope="session")
def native_extension_path(tmp_path_factory):
    return _build_extension(tmp_path_factory, "native_extension")


@pytest.fixture(scope="session")
def rpath_extension_path(tmp_path_factory):
    return _build_extension(tmp_path_factory, "rpath_extension")
