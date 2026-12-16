"""Audio modernization pipeline: legacy VB6 music/SFX -> Intersect Engine .ogg / .wav."""

from __future__ import annotations

import shutil
import struct
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from openecliptic.assets.graphics import find_child_ci, find_path_ci
from openecliptic.ir import AssetManifest, EngineProfile

MUSIC_AUDIO_EXTS: tuple[str, ...] = (".ogg", ".mp3", ".wav", ".wma", ".flac", ".mp2", ".asf")
MIDI_EXTS: tuple[str, ...] = (".mid", ".midi")
SOUND_EXTS: tuple[str, ...] = (".wav", ".mp3", ".ogg", ".wma", ".flac")

DEFAULT_SOUNDFONT_PATHS: tuple[Path, ...] = (
    Path("/usr/share/sounds/sf2/FluidR3_GM.sf2"),
    Path("/usr/share/sounds/sf2/default-GM.sf2"),
    Path("/usr/share/sounds/sf2/TimGM6mb.sf2"),
    Path("/usr/share/soundfonts/FluidR3_GM.sf2"),
    Path("/usr/share/soundfonts/default.sf2"),
    Path("/usr/share/soundfonts/freepats-general-midi.sf2"),
)


@dataclass(frozen=True)
class AudioToolchain:
    """Detected system audio conversion binaries and MIDI soundfont."""

    ffmpeg: str | None
    fluidsynth: str | None
    timidity: str | None
    soundfont: Path | None
    vorbis_encoder: str | None = None  # "libvorbis" or "vorbis"


def find_soundfont(explicit_soundfont: Path | None = None) -> Path | None:
    """Locate an installed `.sf2` General MIDI soundfont if available."""
    if explicit_soundfont is not None and explicit_soundfont.exists():
        return explicit_soundfont
    for candidate in DEFAULT_SOUNDFONT_PATHS:
        if candidate.exists() and candidate.is_file():
            return candidate
    for search_dir in (Path("/usr/share/sounds/sf2"), Path("/usr/share/soundfonts")):
        if search_dir.exists() and search_dir.is_dir():
            for sf in sorted(search_dir.iterdir()):
                if sf.is_file() and sf.suffix.lower() == ".sf2":
                    return sf
    return None


def _detect_vorbis_encoder(ffmpeg_bin: str | None) -> str | None:
    if not ffmpeg_bin:
        return None
    try:
        proc = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        out = proc.stdout + "\n" + proc.stderr
        if "libvorbis" in out:
            return "libvorbis"
        if " vorbis " in out:
            return "vorbis"
    except Exception:
        return None
    return "libvorbis"


def detect_audio_tools(soundfont: Path | None = None) -> AudioToolchain:
    """Detect available ffmpeg, fluidsynth, timidity, and GM soundfont at runtime."""
    ffmpeg = shutil.which("ffmpeg")
    fluidsynth = shutil.which("fluidsynth")
    timidity = shutil.which("timidity")
    sf = find_soundfont(soundfont)
    enc = _detect_vorbis_encoder(ffmpeg)
    return AudioToolchain(
        ffmpeg=ffmpeg,
        fluidsynth=fluidsynth,
        timidity=timidity,
        soundfont=sf,
        vorbis_encoder=enc,
    )


def is_pcm_wav(path: Path) -> bool:
    """Return True if `path` is a valid uncompressed PCM (or IEEE float) RIFF/WAVE file."""
    try:
        with open(path, "rb") as f:
            header = f.read(12)
            if len(header) < 12 or header[0:4] != b"RIFF" or header[8:12] != b"WAVE":
                return False
            # Scan chunks until 'fmt '
            for _ in range(16):
                ch = f.read(8)
                if len(ch) < 8:
                    return False
                cid, csize = ch[0:4], struct.unpack("<I", ch[4:8])[0]
                if cid == b"fmt ":
                    fmt = f.read(min(csize, 16))
                    if len(fmt) < 2:
                        return False
                    audio_fmt = struct.unpack("<H", fmt[0:2])[0]
                    return audio_fmt in (1, 3)  # PCM or IEEE float
                f.seek(csize + (csize & 1), 1)
    except Exception:
        return False
    return False


def is_ogg_vorbis(path: Path) -> bool:
    """Return True if `path` starts with an OggS container containing a Vorbis stream."""
    try:
        with open(path, "rb") as f:
            head = f.read(128)
        return head.startswith(b"OggS") and b"vorbis" in head
    except Exception:
        return False


def _sanitize_stem(name: str) -> str:
    """Return a clean lowercase filename stem safe for Linux/Windows Intersect paths."""
    stem = Path(name).stem.strip().lower()
    return stem or "audio"


def _run_ffmpeg_to_wav(ffmpeg_bin: str, src: Path, dst: Path) -> tuple[bool, str]:
    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(src),
        "-vn",
        "-c:a",
        "pcm_s16le",
        str(dst),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    if proc.returncode == 0 and dst.exists() and dst.stat().st_size > 0:
        return True, ""
    return False, (proc.stderr or f"ffmpeg exited {proc.returncode}").strip()


def _run_ffmpeg_to_ogg(
    ffmpeg_bin: str,
    src: Path,
    dst: Path,
    encoder: str | None = "libvorbis",
) -> tuple[bool, str]:
    enc = encoder or "libvorbis"
    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(src),
        "-vn",
        "-c:a",
        enc,
    ]
    if enc == "libvorbis":
        cmd.extend(["-q:a", "4"])
    else:
        cmd.extend(["-strict", "-2", "-q:a", "4"])
    cmd.append(str(dst))
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    if proc.returncode == 0 and dst.exists() and dst.stat().st_size > 0:
        return True, ""
    return False, (proc.stderr or f"ffmpeg exited {proc.returncode}").strip()


def convert_sound_file(
    src: Path,
    out_sounds_dir: Path,
    tools: AudioToolchain,
) -> tuple[str | None, str | None]:
    """Convert a single SFX file into `out_sounds_dir/<lower_stem>.wav`.

    Returns ``(output_filename, warning_or_none)``.
    """
    out_sounds_dir.mkdir(parents=True, exist_ok=True)
    out_name = f"{_sanitize_stem(src.name)}.wav"
    dst = out_sounds_dir / out_name

    if src.suffix.lower() == ".wav" and is_pcm_wav(src):
        shutil.copy2(src, dst)
        return out_name, None

    if not tools.ffmpeg:
        return None, f"Cannot transcode sound '{src.name}' to .wav: ffmpeg not found."

    ok, err = _run_ffmpeg_to_wav(tools.ffmpeg, src, dst)
    if not ok:
        return None, f"Failed to transcode sound '{src.name}' to .wav: {err}"
    return out_name, None


def convert_music_file(
    src: Path,
    out_music_dir: Path,
    tools: AudioToolchain,
) -> tuple[str | None, str | None]:
    """Convert a non-MIDI music file (.mp3/.ogg/.wav/.wma) into `out_music_dir/<lower_stem>.ogg`."""
    out_music_dir.mkdir(parents=True, exist_ok=True)
    out_name = f"{_sanitize_stem(src.name)}.ogg"
    dst = out_music_dir / out_name

    if src.suffix.lower() == ".ogg" and is_ogg_vorbis(src):
        shutil.copy2(src, dst)
        return out_name, None

    if not tools.ffmpeg:
        return None, f"Cannot transcode music '{src.name}' to .ogg: ffmpeg not found."

    ok, err = _run_ffmpeg_to_ogg(tools.ffmpeg, src, dst, encoder=tools.vorbis_encoder)
    if not ok:
        return None, f"Failed to transcode music '{src.name}' to .ogg: {err}"
    return out_name, None


def convert_midi_file(
    src: Path,
    out_music_dir: Path,
    out_unconverted_dir: Path,
    tools: AudioToolchain,
) -> tuple[str | None, bool, str | None]:
    """Synthesize a `.mid`/`.midi` track to `.ogg` when fluidsynth/timidity is present,
    or preserve it in `music_midi_unconverted/` otherwise.

    Returns ``(output_ogg_name_or_none, preserved_as_unconverted_midi, error_or_none)``.
    """
    out_music_dir.mkdir(parents=True, exist_ok=True)
    out_name = f"{_sanitize_stem(src.name)}.ogg"
    dst = out_music_dir / out_name

    can_fluidsynth = bool(tools.fluidsynth and tools.soundfont and tools.ffmpeg)
    can_timidity = bool(tools.timidity and tools.ffmpeg)

    if can_fluidsynth or can_timidity:
        with tempfile.TemporaryDirectory(prefix="openecliptic_midi_") as tmp:
            tmp_wav = Path(tmp) / "synth.wav"
            if can_fluidsynth:
                proc = subprocess.run(
                    [
                        tools.fluidsynth,
                        "-ni",
                        "-F",
                        str(tmp_wav),
                        "-r",
                        "44100",
                        str(tools.soundfont),
                        str(src),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=120,
                    check=False,
                )
            else:
                proc = subprocess.run(
                    [tools.timidity, str(src), "-Ow", "-o", str(tmp_wav)],
                    capture_output=True,
                    text=True,
                    timeout=120,
                    check=False,
                )
            if proc.returncode == 0 and tmp_wav.exists() and tmp_wav.stat().st_size > 0:
                ok, err = _run_ffmpeg_to_ogg(
                    tools.ffmpeg or "ffmpeg",
                    tmp_wav,
                    dst,
                    encoder=tools.vorbis_encoder,
                )
                if ok:
                    return out_name, False, None
                return None, False, f"MIDI synthesized but ogg encode failed for '{src.name}': {err}"

    # Preserve unconverted MIDI safely without dropping or crashing
    out_unconverted_dir.mkdir(parents=True, exist_ok=True)
    preserved_name = src.name.lower()
    shutil.copy2(src, out_unconverted_dir / preserved_name)
    return None, True, None


# ---------------------------------------------------------------------------
# Directory discovery & batch audio pipeline
# ---------------------------------------------------------------------------


def resolve_music_dir(profile: EngineProfile) -> Path | None:
    """Locate the legacy music directory for an EngineProfile."""
    if profile.music_dir is not None and profile.music_dir.exists():
        return profile.music_dir
    roots = [r for r in (profile.client_dir, profile.root_dir) if r is not None and r.exists()]
    candidates = (
        "data files/music",
        "data files/default/music",
        "core files/music",
        "music",
        "client/data files/music",
        "client/data files/default/music",
        "client/core files/music",
        "client/music",
    )
    for root in roots:
        found = find_path_ci(root, *candidates)
        if found is not None and found.is_dir():
            return found
        df = find_path_ci(root, "data files", "client/data files")
        if df is not None and df.is_dir():
            for child in sorted(df.iterdir(), key=lambda p: p.name.lower()):
                if child.is_dir():
                    mus = find_child_ci(child, "music")
                    if mus is not None and mus.is_dir():
                        return mus
    # MS 3.0.3 keeps music1.mid.. directly in client root
    for root in roots:
        if any(p.is_file() and p.suffix.lower() in MIDI_EXTS for p in root.iterdir()):
            return root
    return None


def resolve_sound_dir(profile: EngineProfile) -> Path | None:
    """Locate the legacy SFX / sound directory for an EngineProfile."""
    if profile.sound_dir is not None and profile.sound_dir.exists():
        return profile.sound_dir
    roots = [r for r in (profile.client_dir, profile.root_dir) if r is not None and r.exists()]
    candidates = (
        "data files/sound",
        "data files/sounds",
        "data files/default/sound",
        "data files/default/sounds",
        "core files/sfx",
        "core files/sound",
        "sfx",
        "sound",
        "sounds",
        "client/data files/sound",
        "client/data files/sounds",
        "client/data files/default/sound",
        "client/sfx",
        "client/sound",
        "client/sounds",
    )
    for root in roots:
        found = find_path_ci(root, *candidates)
        if found is not None and found.is_dir():
            return found
        df = find_path_ci(root, "data files", "client/data files")
        if df is not None and df.is_dir():
            for child in sorted(df.iterdir(), key=lambda p: p.name.lower()):
                if child.is_dir():
                    snd = find_child_ci(child, "sound", "sounds", "sfx")
                    if snd is not None and snd.is_dir():
                        return snd
    return None


def _list_audio_files(directory: Path | None, exts: Iterable[str]) -> list[Path]:
    if directory is None or not directory.exists() or not directory.is_dir():
        return []
    allowed = {e.lower() for e in exts}
    files = [p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in allowed]
    files.sort(key=lambda p: p.name.lower())
    return files


def convert_all_audio(
    profile: EngineProfile,
    out_resources_dir: Path,
    manifest: AssetManifest,
    *,
    max_assets: int | None = None,
    soundfont: Path | None = None,
    tools: AudioToolchain | None = None,
) -> AssetManifest:
    """Convert legacy music (-> .ogg) and sounds (-> .wav) into `out_resources_dir`."""
    out_music_dir = out_resources_dir / "music"
    out_sounds_dir = out_resources_dir / "sounds"
    out_midi_dir = out_resources_dir / "music_midi_unconverted"
    out_music_dir.mkdir(parents=True, exist_ok=True)
    out_sounds_dir.mkdir(parents=True, exist_ok=True)

    toolchain = tools if tools is not None else detect_audio_tools(soundfont=soundfont)

    # 1. Sound effects (-> sounds/*.wav)
    sound_dir = resolve_sound_dir(profile)
    if sound_dir is not None:
        snd_files = _list_audio_files(sound_dir, SOUND_EXTS)
        if max_assets is not None:
            snd_files = snd_files[:max_assets]
        for src in snd_files:
            out_name, warn = convert_sound_file(src, out_sounds_dir, toolchain)
            if warn:
                manifest.warnings.append(warn)
            if out_name:
                manifest.sounds[src.name.lower()] = out_name
                manifest.sounds.setdefault(src.stem.lower(), out_name)

    # 2. Music (-> music/*.ogg or preserved music_midi_unconverted/*.mid)
    music_dir = resolve_music_dir(profile)
    if music_dir is not None:
        non_midi = _list_audio_files(music_dir, MUSIC_AUDIO_EXTS)
        midi_files = _list_audio_files(music_dir, MIDI_EXTS)
        if max_assets is not None:
            non_midi = non_midi[:max_assets]
            remaining = max(0, max_assets - len(non_midi))
            midi_files = midi_files[:remaining]

        for src in non_midi:
            out_name, warn = convert_music_file(src, out_music_dir, toolchain)
            if warn:
                manifest.warnings.append(warn)
            if out_name:
                manifest.music[src.name.lower()] = out_name
                manifest.music.setdefault(src.stem.lower(), out_name)

        midi_unconverted_count = 0
        for src in midi_files:
            out_name, preserved, warn = convert_midi_file(
                src, out_music_dir, out_midi_dir, toolchain
            )
            if warn:
                manifest.warnings.append(warn)
            if out_name:
                manifest.music[src.name.lower()] = out_name
                manifest.music.setdefault(src.stem.lower(), out_name)
            elif preserved:
                midi_unconverted_count += 1
                manifest.unconverted_midi.append(src.name.lower())

        if midi_unconverted_count > 0:
            manifest.warnings.append(
                f"Preserved {midi_unconverted_count} legacy MIDI track(s) in "
                f"'music_midi_unconverted/' (neither fluidsynth+sf2 nor timidity was found for .ogg synthesis)."
            )

    return manifest
