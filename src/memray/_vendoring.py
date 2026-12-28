"""Select the bundled Textual only in processes running a TUI."""

import sys
from pathlib import Path

from memray._errors import MemrayError


def enable_vendored_textual() -> None:
    """Prefer the bundled wheel for both imports and version lookups."""
    if "textual" in sys.modules:
        # Textual may already have been imported from the bundled copy.
        # Only reject imports from an external installation.
        origin = getattr(sys.modules["textual"], "__file__", None)
        if origin and Path(origin).resolve().match(
            "memray/_vendor/textual/__init__.py"
        ):
            return
        raise MemrayError(
            f"Textual was already imported from {origin or 'an unknown location'}. "
            "Memray requires its bundled version of Textual. "
            "Run Memray in a process where Textual has not already been imported."
        )

    sys.path.insert(0, str(Path(__file__).resolve().parent / "_vendor"))
