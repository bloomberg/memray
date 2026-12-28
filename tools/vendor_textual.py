"""Refresh Memray's private copy of Textual from its unmodified PyPI wheel."""

import hashlib
import io
import shutil
import urllib.request
import zipfile
from pathlib import Path

WHEEL = (
    "https://files.pythonhosted.org/packages/47/34/"
    "4f1bad936ac3ad94c8576b15660d4ce434f7dbd372baa53566a490bcdce3/"
    "textual-6.8.0-py3-none-any.whl"
)
SHA256 = "074d389ba8c6c98c74e2a4fe1493ea3a38f3ee5008697e98f71daa2cf8ab8fda"
VENDOR = Path(__file__).resolve().parents[1] / "src" / "memray" / "_vendor"


def main() -> None:
    with urllib.request.urlopen(WHEEL, timeout=60) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit("Unexpected Textual wheel checksum")

    with zipfile.ZipFile(io.BytesIO(data)) as wheel:
        if (VENDOR / "textual").exists():
            shutil.rmtree(VENDOR / "textual")
        for name in wheel.namelist():
            if name.startswith("textual/"):
                wheel.extract(name, VENDOR)

        # Textual looks up __version__ through importlib.metadata, and our
        # tests use the same metadata to check its runtime dependencies.
        # Use .egg-info because scikit-build-core strips nested .dist-info
        # directories when building Memray's wheel.
        (dist_info,) = (
            path
            for path in zipfile.Path(wheel).iterdir()
            if path.name.endswith(".dist-info")
        )
        metadata = VENDOR / "textual.egg-info"
        metadata.mkdir(exist_ok=True)
        (metadata / "PKG-INFO").write_bytes((dist_info / "METADATA").read_bytes())
        (metadata / "LICENSE").write_bytes((dist_info / "LICENSE").read_bytes())


if __name__ == "__main__":
    main()
