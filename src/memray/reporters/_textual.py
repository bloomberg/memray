"""Key binding helpers for Textual reporters."""

import dataclasses
from typing import Dict

from textual.binding import ActiveBinding


def update_key_description(
    bindings: Dict[str, ActiveBinding], key: str, description: str
) -> None:
    active = bindings[key]
    bindings[key] = active._replace(
        binding=dataclasses.replace(active.binding, description=description)
    )
