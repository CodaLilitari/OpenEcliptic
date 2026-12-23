"""Audio modernization pipeline: legacy VB6 music/SFX -> Intersect Engine .ogg / .wav."""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
import tempfile
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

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
SOUNDFONT_FOLDERS: tuple[Path, ...] = (
    Path("/usr/share/sounds/sf2"), Path("/usr/share/soundfonts"),  # Linux
    Path("/usr/local/share/soundfonts"), Path("/opt/homebrew/share/soundfonts"),  # macOS
    Path("C:/soundfonts"), Path("C:/ProgramData/soundfonts"),  # Windows
)

# FluidSynth's own setting is 0.2, which leaves old tracks far below recorded music. With this one,
# nine out of ten of the corpus still stay clear of clipping
_FLUIDSYNTH_GAIN = "0.35"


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
    if explicit_soundfont is not None:
        if not explicit_soundfont.is_file():
            raise ValueError(f"There is no SoundFont at {explicit_soundfont}")
        return explicit_soundfont
    for candidate in DEFAULT_SOUNDFONT_PATHS:
        if candidate.exists() and candidate.is_file():
            return candidate
    for search_dir in SOUNDFONT_FOLDERS:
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


def missing_midi_tools(tools: AudioToolchain) -> list[str]:
    """What has to be installed before MIDI music can be converted."""
    if tools.timidity and tools.ffmpeg:
        return []
    needed = (("FluidSynth", tools.fluidsynth), ("a SoundFont (.sf2)", tools.soundfont))
    return [name for name, found in needed if not found]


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


def _run(command: list[str], result: Path, *, timeout: int = 600) -> str:
    """Run a program that writes ``result``. Returns what went wrong, or an empty string."""
    try:
        done = subprocess.run(
            command, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
            errors="replace", timeout=timeout, check=False,
        )
        error = done.stderr.strip() or f"exit code {done.returncode}"
        if done.returncode == 0 and result.is_file() and result.stat().st_size > 0:
            return ""
    except subprocess.TimeoutExpired:
        error = f"it was not finished after {timeout} seconds"
    except OSError as exc:
        error = str(exc)
    result.unlink(missing_ok=True)  # Half a file is worse than none
    return error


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
    error = _run(cmd, dst)
    return not error, error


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
    error = _run(cmd, dst)
    return not error, error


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
) -> tuple[str, bool, str]:
    """Play a MIDI file into an ``.ogg``, or keep a copy of it in ``out_unconverted_dir``.

    Returns ``(name of the .ogg, converted, error)``. Without the tools there is no error, and the
    name is the one the file is going to have.
    """
    out_music_dir.mkdir(parents=True, exist_ok=True)
    out_name = f"{_sanitize_stem(src.name)}.ogg"
    error = ""
    if not missing_midi_tools(tools):
        error = _play_midi(src, out_music_dir / out_name, tools)
        if not error:
            return out_name, True, ""
    out_unconverted_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, out_unconverted_dir / src.name.lower())
    return out_name, False, error


def _play_midi(src: Path, dst: Path, tools: AudioToolchain) -> str:
    """Returns what went wrong, or an empty string."""
    error = ""
    use_fluidsynth = bool(tools.fluidsynth and tools.soundfont)
    fluidsynth = [str(tools.fluidsynth), "-ni", "-g", _FLUIDSYNTH_GAIN, "-r", "44100"]
    tracks = [str(tools.soundfont), str(src)]
    if use_fluidsynth:
        error = _run([*fluidsynth, "-T", "oga", "-F", str(dst), *tracks], dst)
        if not error:
            return ""
    if not tools.ffmpeg:
        return error
    # A FluidSynth without libsndfile, or TiMidity: through a .wav file
    with tempfile.TemporaryDirectory(prefix="openecliptic_midi_") as folder:
        wav = Path(folder) / "track.wav"
        if use_fluidsynth:
            error = _run([*fluidsynth, "-F", str(wav), *tracks], wav)
        else:
            error = _run([str(tools.timidity), str(src), "-Ow", "-o", str(wav)], wav)
        if not error:
            _, error = _run_ffmpeg_to_ogg(tools.ffmpeg, wav, dst, encoder=tools.vorbis_encoder)
    return error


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
    keep_midi: bool = False,
    progress: Callable[[str], None] = lambda message: None,
) -> AssetManifest:
    """Convert legacy music (-> .ogg) and sounds (-> .wav) into `out_resources_dir`.

    ``keep_midi`` leaves MIDI music for later. ``progress`` is told about work that takes long.
    """
    out_music_dir = out_resources_dir / "music"
    out_sounds_dir = out_resources_dir / "sounds"
    out_midi_dir = out_resources_dir / "music_midi_unconverted"
    out_music_dir.mkdir(parents=True, exist_ok=True)
    out_sounds_dir.mkdir(parents=True, exist_ok=True)

    toolchain = tools if tools is not None else detect_audio_tools(soundfont=soundfont)
    if keep_midi:
        toolchain = replace(toolchain, fluidsynth=None, timidity=None)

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

        with ThreadPoolExecutor(os.cpu_count()) as pool:  # Every track is a program of its own
            recorded = pool.map(
                lambda src: convert_music_file(src, out_music_dir, toolchain), non_midi
            )
            for src, (out_name, warn) in zip(non_midi, recorded, strict=True):
                if warn:
                    manifest.warnings.append(warn)
                if out_name:
                    _add_music(manifest, src, out_name)

            # A track that also exists as a recording needs no second version
            midi_files = [p for p in midi_files if p.stem.lower() not in manifest.music]
            missing = missing_midi_tools(toolchain)
            if midi_files and not missing:
                progress(f"Converting {len(midi_files)} MIDI track(s) to .ogg ...")
            played = pool.map(
                lambda src: convert_midi_file(src, out_music_dir, out_midi_dir, toolchain),
                midi_files,
            )
            for src, (ogg_name, converted, error) in zip(midi_files, played, strict=True):
                # Maps get the name in any case. The file can be added later
                _add_music(manifest, src, ogg_name)
                if not converted:
                    manifest.unconverted_midi.append(src.name.lower())
                if error:
                    manifest.warnings.append(
                        f"The MIDI track '{src.name}' could not be converted: {error}"
                    )
        if missing and manifest.unconverted_midi:
            count = f"{len(manifest.unconverted_midi)} MIDI track(s) were"
            manifest.warnings.append(
                f"{count} left as they are, as you asked." if keep_midi else
                f"{count} not converted. Missing on this computer: {' and '.join(missing)}."
            )
            manifest.warnings[-1] += (
                " Intersect plays only .ogg. The maps already name the .ogg files, so the music "
                "can be added later. The README says how."
            )

    return manifest


def _add_music(manifest: AssetManifest, src: Path, out_name: str) -> None:
    """Old maps name a track with or without its extension."""
    manifest.music[src.name.lower()] = out_name
    manifest.music.setdefault(src.stem.lower(), out_name)
