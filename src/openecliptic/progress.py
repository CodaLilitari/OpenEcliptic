"""How a conversion tells whoever started it how far it is."""

from __future__ import annotations

from collections.abc import Callable
from enum import Enum


class Step(str, Enum):
    """The parts of a conversion, in their order. Of the first five, only the music takes long."""

    PICTURES = "pictures"
    SOUNDS = "sounds"
    MUSIC = "music"
    MAPS = "maps"
    CHECK = "check"
    # Putting a converted game and Intersect together, see play.py. The download counts bytes
    DOWNLOAD = "download"
    UNPACK = "unpack"
    START = "start"


# Called with a step, how much of it is done, and how much there is. It may raise Cancelled.
Progress = Callable[[Step, int, int], None]


class Cancelled(Exception):
    """Raised by a Progress function to stop the conversion where it is."""


def silent(step: Step, done: int, total: int) -> None:
    """For callers who don't want to know."""
