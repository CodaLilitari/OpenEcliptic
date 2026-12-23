"""MIDI music: how it becomes .ogg, and what happens on a computer that cannot do that."""

from __future__ import annotations

import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from helpers import ConversionTestCase, make_game, make_manifest, make_map
from openecliptic.assets import sndfile
from openecliptic.assets.audio import (
    AudioToolchain,
    convert_all_audio,
    detect_audio_tools,
    find_soundfont,
    is_ogg_vorbis,
    missing_midi_tools,
)
from openecliptic.intersect import build_client_config, verify_gamedata_db
from openecliptic.ir import AssetManifest, EngineFamily, EngineProfile, EngineVariant
from openecliptic.progress import Cancelled, Step

NOTHING = AudioToolchain(ffmpeg=None, fluidsynth=None, timidity=None, soundfont=None)
ALL = AudioToolchain("ffmpeg", "fluidsynth", None, Path("gm.sf2"), "libvorbis")

# One second of middle C on a piano
MIDI = (
    b"MThd\0\0\0\x06\0\0\0\x01\0\x60"  # One track, 96 ticks per quarter note
    b"MTrk\0\0\0\x10\0\xc0\0\0\x90\x3c\x64\x81\x40\x80\x3c\0\0\xff\x2f\0"
)


class TestMidi(ConversionTestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="openecliptic_music_")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.old, self.new = self.root / "Music", self.root / "resources"
        self.old.mkdir()
        (self.root / "Sound").mkdir()
        (self.old / "Town.mid").write_bytes(MIDI)

    def convert_music(self, tools: AudioToolchain, **options: Any) -> AssetManifest:
        profile = EngineProfile(
            family=EngineFamily.FAMILY_A, variant=EngineVariant.MS303, root_dir=self.root,
            music_dir=self.old, sound_dir=self.root / "Sound",
        )
        return convert_all_audio(profile, self.new, AssetManifest(), tools=tools, **options)

    def test_maps_name_their_music_even_if_it_is_still_missing(self) -> None:
        """So that the files can be added later, without converting the edited game again."""
        manifest = self.convert_music(NOTHING)
        self.assertEqual(manifest.resolve_music("Town.mid"), "town.ogg")
        self.assertEqual(manifest.unconverted_midi, ["town.mid"])
        self.assertTrue((self.new / "music_midi_unconverted" / "town.mid").is_file())
        (note,) = manifest.warnings
        self.assertIn("FluidSynth and a SoundFont", note)

        town = make_map(1, "Town", music="Town.mid")
        game = self.convert(make_game(maps=[town]), make_manifest(music=manifest.music))
        self.assertEqual(game.row("Maps", "Town")["Music"], "town.ogg")

        def complaints() -> list[str]:
            return [e for e in verify_gamedata_db(game.path, self.new).errors if "music" in e]

        self.assertEqual(complaints(), [])
        (self.new / "music_midi_unconverted" / "town.mid").unlink()
        self.assertEqual(len(complaints()), 1)  # Neither the .ogg nor the MIDI file is there

    def test_midi_can_be_left_for_later(self) -> None:
        manifest = self.convert_music(ALL, keep_midi=True)
        self.assertEqual(manifest.resolve_music("Town.mid"), "town.ogg")
        self.assertEqual(manifest.unconverted_midi, ["town.mid"])
        self.assertIn("as you asked", manifest.warnings[0])

    def test_only_what_is_missing_is_named(self) -> None:
        self.assertEqual(missing_midi_tools(ALL), [])
        no_font = AudioToolchain("ffmpeg", "fluidsynth", None, None)
        self.assertEqual(missing_midi_tools(no_font), ["a SoundFont (.sf2)"])
        self.assertEqual(missing_midi_tools(AudioToolchain("ffmpeg", None, "timidity", None)), [])

    def test_a_track_that_never_ends_does_not_stop_the_conversion(self) -> None:
        started = []

        def hang(command: list[str], **_: object) -> mock.Mock:
            Path(command[command.index("-F") + 1]).write_bytes(b"half a file")
            late = subprocess.TimeoutExpired(command, 600)
            started.append(mock.Mock(communicate=mock.Mock(side_effect=[late, ("", "")])))
            return started[-1]

        with mock.patch("subprocess.Popen", side_effect=hang):
            manifest = self.convert_music(ALL)
        self.assertTrue(started and all(program.kill.called for program in started))
        self.assertEqual(manifest.unconverted_midi, ["town.mid"])
        self.assertIn("could not be converted: it was not finished", manifest.warnings[0])
        self.assertEqual(list((self.new / "music").iterdir()), [])

    def test_cancelling_stops_the_track_that_plays(self) -> None:
        """At once, and without trying the second way through a .wav file."""
        started: list[Endless] = []

        class Endless:
            returncode = -9

            def __init__(self, *_: object, **__: object) -> None:
                self.killed = threading.Event()
                started.append(self)

            def communicate(self, timeout: float | None = None) -> tuple[str, str]:
                self.killed.wait(30)
                return "", ""

            def kill(self) -> None:
                self.killed.set()

        def cancel(step: Step, done: int, total: int) -> None:
            if started:
                raise Cancelled

        tools = AudioToolchain("ffmpeg", "fluidsynth", None, Path("gm.sf2"), "libvorbis")
        with mock.patch("subprocess.Popen", Endless), self.assertRaises(Cancelled):
            self.convert_music(tools, progress=cancel)
        self.assertEqual([program.killed.is_set() for program in started], [True])

    def test_progress_counts_the_tracks(self) -> None:
        (self.old / "Cave.mid").write_bytes(MIDI)
        seen = []
        with mock.patch("subprocess.Popen", side_effect=OSError("no such program")):
            self.convert_music(ALL, progress=lambda step, done, total: seen.append((done, total)))
        self.assertEqual(seen[-1], (2, 2))
        self.assertEqual(seen, sorted(seen))

    def test_a_recording_wins_over_midi_of_the_same_name(self) -> None:
        (self.old / "town.ogg").write_bytes(b"OggS" + b"\0" * 24 + b"\x01vorbis" + b"\0" * 32)
        manifest = self.convert_music(NOTHING)
        self.assertEqual(manifest.resolve_music("Town.mid"), "town.ogg")
        self.assertEqual((manifest.unconverted_midi, manifest.warnings), ([], []))

    def test_the_menu_plays_what_the_old_client_played(self) -> None:
        music = {"battle.mid": "battle.ogg", "banquet.mid": "banquet.ogg", "title.mid": "title.ogg"}
        manifest = make_manifest(music=music | {Path(k).stem: v for k, v in music.items()})
        self.assertEqual(build_client_config(manifest, "Banquet.mid")["MenuMusic"], "banquet.ogg")
        self.assertEqual(build_client_config(manifest)["MenuMusic"], "title.ogg")
        # Silence rather than any other track
        self.assertEqual(build_client_config(make_manifest(music={}), "x.mid")["MenuMusic"], "")

    def test_a_soundfont_that_does_not_exist_is_an_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "no SoundFont"):
            find_soundfont(self.root / "missing.sf2")

    def test_what_homebrew_installs_is_found(self) -> None:
        """Its programs are links, and the libraries lie beside the link, not beside the file."""
        program = self.root / "Cellar" / "bin" / "fluidsynth"
        link = self.root / "bin" / "fluidsynth"
        library = self.root / "lib" / "libsndfile.dylib"
        for file in (program, link, library):
            file.parent.mkdir(parents=True)
        for file in (program, library):
            file.write_bytes(b"")
        try:
            link.symlink_to(program)
        except OSError:
            self.skipTest("Windows does not let everybody make links")
        with (
            mock.patch("ctypes.util.find_library", return_value=None),
            mock.patch.object(sndfile, "SoundLibrary", side_effect=str),
        ):
            self.assertEqual(sndfile.find_sound_library(str(link)), str(library))

    def test_fluidsynth_writes_a_track_that_intersect_can_play(self) -> None:
        tools = detect_audio_tools()
        if not (tools.fluidsynth and tools.soundfont):
            self.skipTest("FluidSynth and a SoundFont are not installed")
        manifest = self.convert_music(tools)
        self.assertEqual((manifest.unconverted_midi, manifest.warnings), ([], []))
        self.assertTrue(is_ogg_vorbis(self.new / "music" / "town.ogg"))


if __name__ == "__main__":
    unittest.main()
