"""Names the pictures and sounds a game refers to but does not contain."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping

from ..ir import AssetManifest, EventCommandKind, LegacyProject

_SHOWN = 12  # Names per kind of file


def missing_files(project: LegacyProject, manifest: AssetManifest) -> list[str]:
    """One line for each kind of file. Without it, an invisible monster is a riddle."""
    npcs, items = project.npcs.values(), project.items.values()
    classes, resources = project.classes.values(), project.resources.values()
    animations, maps = project.animations.values(), project.maps.values()
    spells = project.spells.values()
    pictures: tuple[tuple[str, Mapping[int, str], Iterable[int]], ...] = (
        ("pictures of characters", manifest.sprites, [
            *(n.sprite for n in npcs if not n.big_sprite),
            *(sprite for c in classes for sprite in (*c.male_sprites, *c.female_sprites)),
        ]),
        ("large pictures of characters", manifest.big_sprites, [
            n.sprite for n in npcs if n.big_sprite and n.sprite not in manifest.sprites
        ]),
        ("pictures of items", manifest.items, [i.pic for i in items]),
        ("pictures of worn items", manifest.paperdolls, [i.paperdoll for i in items]),
        ("pictures of resources", manifest.resources, [
            image for r in resources for image in (r.alive_image, r.exhausted_image)
        ]),
        ("pictures of animations", manifest.animations, [
            picture for a in animations for picture in (a.lower_sprite, a.upper_sprite)
        ]),
        ("spell icons", manifest.spell_icons, [s.icon for s in spells]),
        ("pictures of fog", manifest.fogs, [m.fog for m in maps]),
    )
    lines = [
        _line(what, [str(n) for n in sorted(set(wanted)) if n > 0 and n not in found])
        for what, found, wanted in pictures
    ]
    if manifest.has_audio:
        commands = [
            command for m in maps for event in m.events for page in event.pages
            for commands in page.lists.values() for command in commands
        ]
        sounds = [
            *(a.sound for a in animations),
            *(n.sound for n in npcs),
            *(r.sound for r in resources),
            *(i.sound for i in items),
            *(s.sound for s in spells),
            *(m.bgs for m in maps),
            *(tile.attr.sound_file for m in maps for tile in m.tiles),
            *(c.text[0] for c in commands if c.kind == EventCommandKind.PLAY_SOUND),
        ]
        music = [
            project.menu_music,
            *(m.music for m in maps),
            *(c.text[0] for c in commands if c.kind == EventCommandKind.PLAY_BGM),
        ]
        lines += [
            _line("sounds", _unknown(sounds, manifest.resolve_sound)),
            _line("music", _unknown(music, manifest.resolve_music)),
        ]
    return [line for line in lines if line]


def _unknown(names: Iterable[str], resolve: Callable[[str], str]) -> list[str]:
    asked = {name.strip().lower() for name in names} - {"", "none", "none.", "0"}
    return sorted(name for name in asked if not resolve(name))


def _line(what: str, missing: list[str]) -> str:
    if not missing:
        return ""
    names = ", ".join(missing[:_SHOWN]) + (" ..." if len(missing) > _SHOWN else "")
    return f"The game uses {what} that are not in its folders ({len(missing)}): {names}"
