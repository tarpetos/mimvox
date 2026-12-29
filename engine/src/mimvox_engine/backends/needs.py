"""What a voice model needs of a computer that only few can give it."""

from __future__ import annotations

import logging
import platform
import subprocess
import sys
from dataclasses import dataclass
from typing import NamedTuple

from .. import aio

log = logging.getLogger("mimvox.needs")


class Card(NamedTuple):
    name: str
    gb: float
    capability: str  # NVIDIA's compute capability, "9.0" for an H100


@dataclass(frozen=True)
class Needs:
    os: str
    card_gb: int
    disk_gb: int
    capability: str  # the generation its GPU code is built for: "9" is H100, H200

    def met(self) -> bool:
        """By this x86-64 computer and the card :func:`look` found."""
        here = "linux" if sys.platform.startswith("linux") else sys.platform
        if here != self.os or platform.machine().lower() not in ("x86_64", "amd64") or _FOUND[0] is None:
            return False
        return _FOUND[0].gb >= self.card_gb and _FOUND[0].capability.split(".")[0] == self.capability


_FOUND: list[Card | None] = [None]


def card() -> Card | None:
    """The first NVIDIA card, as :func:`look` found it."""
    return _FOUND[0]


def look() -> Card | None:
    """Blocks: run it on the IO pool."""
    _FOUND[0] = _first_card()
    return _FOUND[0]


def _first_card() -> Card | None:
    try:
        said = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,compute_cap", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
            stdin=subprocess.DEVNULL,
            creationflags=aio.NO_WINDOW,
        ).stdout
        name, mib, capability = (part.strip() for part in said.splitlines()[0].rsplit(",", 2))
        return Card(name, float(mib) / 1024, capability)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError) as exc:
        log.debug("no NVIDIA card found: %s", exc)
        return None
