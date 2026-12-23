"""Everything the window draws itself: the map sheet, the ecliptic and the emblem.

Only pictures come out of here, nothing depends on Tk. Sizes are in pixels, ``scale`` is 1 on a
normal screen and more on a fine one.
"""

from __future__ import annotations

import math
from functools import lru_cache

from PIL import Image, ImageDraw

# The colors of a printed star chart
PAPER = "#E4ECF2"
SHEET = "#F6F9FB"
INK = "#1C2657"
FADED = "#525E88"
LINE = "#B3C2D3"
SUN = "#F7B500"
CORONA = "#FFDD75"
UMBRA = "#0F1433"
ALARM = "#A62F1C"

_SMOOTH = 4  # Shapes are drawn this much larger and then reduced. Pillow has no smooth edges


# The map sheet ----------------------------------------------------------------------------------


def fit_map(picture: Image.Image, width: int, height: int) -> Image.Image:
    """The whole map as large as the space allows, up to twice its size, with even pixels."""
    factor = min(width / picture.width, height / picture.height, 2.0)
    size = (max(1, round(picture.width * factor)), max(1, round(picture.height * factor)))
    if factor <= 1:
        return picture.resize(size, Image.Resampling.LANCZOS)
    doubled = picture.resize((picture.width * 2, picture.height * 2), Image.Resampling.NEAREST)
    return doubled.resize(size, Image.Resampling.BOX)


def map_sheet(
    picture: Image.Image, columns: int, rows: int, width: int, height: int, scale: float = 1
) -> Image.Image:
    """A map with the graduated border of a printed one. Each field of the border is a tile."""
    border = round(9 * scale)
    line = max(1, round(scale))
    inner = fit_map(picture, width - 2 * border, height - 2 * border)
    sheet = Image.new("RGB", (inner.width + 2 * border, inner.height + 2 * border), SHEET)
    draw = ImageDraw.Draw(sheet)
    right, bottom = sheet.width - 1, sheet.height - 1
    band = (2 * line, border - 2 * line - 1)  # Where the fields lie, seen from the outer edge
    for count, length, sideways in ((columns, inner.width, True), (rows, inner.height, False)):
        step = 1
        while length / max(1, count) * step < 5 * scale:  # Too narrow to tell apart
            step += 1 if step == 1 else 5 - step % 5
        for first in range(0, count, 2 * step):
            start = border + round(length * first / count)
            end = border + round(length * min(count, first + step) / count) - 1
            if sideways:
                draw.rectangle((start, band[0], end, band[1]), INK)
                draw.rectangle((start, bottom - band[1], end, bottom - band[0]), INK)
            else:
                draw.rectangle((band[0], start, band[1], end), INK)
                draw.rectangle((right - band[1], start, right - band[0], end), INK)
    for inset in (0, border - line):
        draw.rectangle((inset, inset, right - inset, bottom - inset), outline=INK, width=line)
    sheet.paste(inner, (border, border))
    return sheet


def empty_sheet(width: int, height: int, scale: float = 1) -> Image.Image:
    """Graph paper, on which so many of these maps began."""
    tile = round(24 * scale)
    sheet = Image.new("RGB", (max(1, width), max(1, height)), SHEET)
    draw = ImageDraw.Draw(sheet)
    fine, bold = _mix(LINE, SHEET, 0.45), LINE
    for color, every in ((fine, 1), (bold, 5)):
        for x in range(0, width, tile * every):
            draw.line((x, 0, x, height), color)
        for y in range(0, height, tile * every):
            draw.line((0, y, width, y), color)
    draw.rectangle((0, 0, width - 1, height - 1), outline=INK, width=max(1, round(scale)))
    return sheet


# The ecliptic -----------------------------------------------------------------------------------


class Ecliptic:
    """The yearly path of the sun, a wave on every star chart. Here it is the progress bar.

    The sun starts on the left, eclipsed, and comes out while it travels to the right.
    """

    def __init__(self, width: int, height: int, scale: float = 1) -> None:
        self.size = (max(1, width), max(1, height))
        self._scale = scale
        self._radius = round(12 * scale)
        self._margin = round(20 * scale)  # Room for the corona
        path = [self.position(i / 2000) for i in range(2001)]
        self._ahead = self._curve(path, FADED, round(1.5 * scale), dash=6 * scale)
        self._behind = self._curve(path, SUN, round(3.5 * scale))

    def position(self, fraction: float) -> tuple[float, float]:
        """Where the sun stands."""
        width, height = self.size
        x = self._margin + (width - 2 * self._margin) * fraction
        swing = height / 2 - self._margin
        return x, height / 2 - swing * math.sin(2 * math.pi * fraction)

    def picture(self, fraction: float) -> Image.Image:
        fraction = min(1.0, max(0.0, fraction))
        x, y = self.position(fraction)
        picture = self._ahead.copy()
        picture.paste(self._behind.crop((0, 0, round(x), self.size[1])), (0, 0))
        # The curve ends at the sun, not inside the corona
        sun = emblem(self._margin * 2, fraction, self._radius)
        picture.paste(sun, (round(x) - self._margin, round(y) - self._margin), sun)
        return picture

    def _curve(
        self, path: list[tuple[float, float]], color: str, thickness: int, dash: float = 0
    ) -> Image.Image:
        width, height = self.size
        picture = Image.new("RGB", (width * _SMOOTH, height * _SMOOTH), PAPER)
        draw = ImageDraw.Draw(picture)
        points = [(x * _SMOOTH, y * _SMOOTH) for x, y in path]
        stroke = max(1, thickness) * _SMOOTH
        if not dash:
            draw.line(points, color, stroke, joint="curve")
        else:
            travelled, stretch = 0.0, points[:1]
            for before, point in zip(points, points[1:]):
                stretch.append(point)
                travelled += math.dist(before, point)
                if travelled >= dash * _SMOOTH:
                    draw.line(stretch, color, stroke, joint="curve")
                    travelled, stretch = -dash * _SMOOTH, []
                elif travelled < 0:
                    stretch = [point]
        return picture.resize(self.size, Image.Resampling.LANCZOS)


@lru_cache(maxsize=256)
def _emblem(size: int, step: int, radius: int) -> Image.Image:
    """See ``emblem``. ``step`` counts from 0 to 100."""
    big = size * _SMOOTH
    middle, r = big / 2, radius * _SMOOTH
    picture = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(picture)

    def disc(x: float, y: float, r: float, color: str) -> None:
        draw.ellipse((x - r, y - r, x + r, y + r), color)

    disc(middle, middle, r * 1.3, CORONA)
    disc(middle, middle, r, SUN)
    if step < 100:
        # The moon slides off to the upper left and takes its shadow along
        shadow = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        away = r * 2.05 * step / 100
        ImageDraw.Draw(shadow).ellipse(
            (
                middle - away * 0.92 - r * 1.02, middle - away * 0.38 - r * 1.02,
                middle - away * 0.92 + r * 1.02, middle - away * 0.38 + r * 1.02,
            ),
            UMBRA,
        )
        only_sun = Image.new("L", (big, big), 0)
        ImageDraw.Draw(only_sun).ellipse(
            (middle - r * 1.02, middle - r * 1.02, middle + r * 1.02, middle + r * 1.02), 255
        )
        picture.paste(shadow, (0, 0), Image.composite(shadow.getchannel("A"), only_sun, only_sun))
    return picture.resize((size, size), Image.Resampling.LANCZOS)


def emblem(size: int, fraction: float = 0.3, radius: int | None = None) -> Image.Image:
    """The sun behind the moon. ``fraction`` 0 is a total eclipse, 1 the whole sun."""
    return _emblem(size, round(fraction * 100), radius or max(1, round(size * 0.37)))


# Buttons ----------------------------------------------------------------------------------------


def button(fill: str, edge: str, scale: float = 1, *, focused: bool = False) -> Image.Image:
    """The background of a button. Its middle can be stretched to any size."""
    size, corner = round(24 * scale), 4 * scale
    big = size * _SMOOTH
    line = max(1, round(scale)) * _SMOOTH
    picture = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(picture)
    draw.rounded_rectangle((0, 0, big - 1, big - 1), corner * _SMOOTH, edge)
    draw.rounded_rectangle(
        (line, line, big - 1 - line, big - 1 - line), corner * _SMOOTH - line, fill
    )
    if focused:
        inset = 2 * line
        draw.rounded_rectangle(
            (inset, inset, big - 1 - inset, big - 1 - inset), corner * _SMOOTH - inset,
            outline=edge, width=line,
        )
    return picture.resize((size, size), Image.Resampling.LANCZOS)


def check_box(
    checked: bool, scale: float = 1, *, focused: bool = False, off: bool = False
) -> Image.Image:
    size = round(16 * scale)
    big = size * _SMOOTH
    unit = big / 16
    edge, fill = (LINE, PAPER) if off else (INK, SUN if checked else SHEET)
    picture = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(picture)
    draw.rounded_rectangle((0, 0, big - 1, big - 1), 3 * unit, edge)
    line = unit * (2 if focused else 1)
    draw.rounded_rectangle((line, line, big - 1 - line, big - 1 - line), 2 * unit, fill)
    if checked:
        points = [(4 * unit, 8.3 * unit), (7 * unit, 11.3 * unit), (12.2 * unit, 5 * unit)]
        draw.line(points, edge, round(1.9 * unit), joint="curve")
    return picture.resize((size, size), Image.Resampling.LANCZOS)


def _mix(one: str, other: str, share: float) -> str:
    """``share`` of the first color, the rest of the second."""
    a, b = (tuple(int(c[i : i + 2], 16) for i in (1, 3, 5)) for c in (one, other))
    return "#" + "".join(f"{round(x * share + y * (1 - share)):02X}" for x, y in zip(a, b))
