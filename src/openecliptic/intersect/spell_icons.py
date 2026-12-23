"""Icons for spells that have none.

Mirage, Elysium and Eclipse list spells by name. Intersect shows nothing but their icons, so a
spell without one is an empty slot that nobody notices.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..ir import LegacySpell, SpellKind
from .session import BuildSession

_SIZE = 32
_HEALING = (30, 120, 60)
_MANA = (30, 80, 160)
_DAMAGE = (150, 40, 30)
_OTHER = (95, 75, 130)
_COLORS = {
    SpellKind.HEAL_HP: _HEALING, SpellKind.HEAL_MP: _MANA, SpellKind.DAMAGE_MP: _MANA,
    SpellKind.DAMAGE_HP: _DAMAGE,
}


def add_missing_spell_icons(session: BuildSession, client_resources: Path) -> None:
    """The spell's own effect, the scroll that teaches it, or its initials."""
    manifest, project = session.manifest, session.project
    folder = client_resources / "spells"
    scrolls = {item.teach_spell: item.pic for item in project.items.values() if item.teach_spell}
    users = Counter(scrolls.values())  # Many games have one picture for all scrolls
    sources: Counter[str] = Counter()
    for number, spell in sorted(project.spells.items()):
        if manifest.spell_icons.get(spell.icon):
            continue
        icon, source = _from_effect(session, spell, client_resources), "effect"
        if icon is None and users[scrolls.get(number, -1)] == 1:
            scroll = manifest.items.get(scrolls[number])
            icon, source = _load(client_resources / "items", scroll), "scroll"
        if icon is None:
            icon, source = _initials(spell), "initials"
        icon.thumbnail((_SIZE, _SIZE))
        folder.mkdir(parents=True, exist_ok=True)
        file = f"spell_{number}.png"
        icon.save(folder / file)
        session.spell_icons[number] = file
        sources[source] += 1
    if sources:
        drawn = f" {sources['initials']} show only their initials." if sources["initials"] else ""
        session.warnings.append(
            f"{sources.total()} spell(s) have no icon in the source. They got one, because "
            f"Intersect shows spells as icons only.{drawn}"
        )


def _load(folder: Path, file: str | None) -> Image.Image | None:
    path = folder / file if file else None
    if path is None or not path.is_file():
        return None
    with Image.open(path) as picture:
        return picture.convert("RGBA")


def _from_effect(
    session: BuildSession, spell: LegacySpell, client_resources: Path
) -> Image.Image | None:
    """The fullest picture of the animation that the spell shows where it hits."""
    animation = session.project.animations.get(spell.spell_anim)
    for sprite in (animation.upper_sprite, animation.lower_sprite) if animation else ():
        file = session.manifest.animations.get(sprite)
        strip = _load(client_resources / "animations", file)
        if strip is None or file is None:
            continue
        columns, rows = session.manifest.animation_grids.get(file, (1, 1))
        width, height = strip.width // columns, strip.height // rows
        frames = [
            strip.crop((x * width, y * height, (x + 1) * width, (y + 1) * height))
            for y in range(rows) for x in range(columns)
        ]
        best = max(frames, key=lambda frame: sum(frame.getchannel("A").histogram()[128:]))
        if best.getbbox() is not None:
            return best
    return None


def _initials(spell: LegacySpell) -> Image.Image:
    words = re.findall(r"\w+", spell.name) or ["?"]
    text = "".join(word[0] for word in words[:2]).upper()
    small = Image.new("RGBA", (_SIZE // 2, _SIZE // 2), _COLORS.get(spell.kind, _OTHER))
    draw = ImageDraw.Draw(small)
    font = ImageFont.load_default()
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    place = ((small.width - right - left) // 2, (small.height - bottom - top) // 2)
    draw.text(place, text, font=font, fill="white")
    return small.resize((_SIZE, _SIZE), Image.Resampling.NEAREST)
