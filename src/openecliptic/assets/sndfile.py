"""Turns sound files into .ogg or .wav with libsndfile, a library that comes with FluidSynth.

It reads .mp3, .flac, .ogg and nearly every kind of .wav, so ffmpeg is only needed for .wma.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import re
import sys
import tempfile
from pathlib import Path

_READ, _WRITE = 0x10, 0x20
_FORMATS = {".ogg": 0x200000 | 0x0060, ".wav": 0x010000 | 0x0002}  # Vorbis, and plain 16 bit
_CLIP = 0x10C0  # Loud passages end at the limit, instead of turning over
# Eleven set bits, then a valid version, layer 3, a bit rate and a sample rate
_MP3_FRAME = re.compile(rb"\xff[\xe2\xe3\xf2\xf3\xfa\xfb][\x10-\xeb]")
_BLOCK = 4096  # Frames at once. The Vorbis encoder cannot take a whole song


class _Info(ctypes.Structure):
    _fields_ = [
        ("frames", ctypes.c_int64), ("samplerate", ctypes.c_int), ("channels", ctypes.c_int),
        ("format", ctypes.c_int), ("sections", ctypes.c_int), ("seekable", ctypes.c_int),
    ]


class SoundLibrary:
    """libsndfile, loaded from ``name``. Raises OSError if that does not work."""

    def __init__(self, name: str) -> None:
        self._lib = lib = ctypes.CDLL(name)
        if sys.platform == "win32":
            self._open_file, name_type = lib.sf_wchar_open, ctypes.c_wchar_p
        else:
            self._open_file, name_type = lib.sf_open, ctypes.c_char_p
        self._open_file.argtypes = [name_type, ctypes.c_int, ctypes.POINTER(_Info)]
        self._open_file.restype = ctypes.c_void_p
        for function in (lib.sf_readf_float, lib.sf_writef_float):
            function.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_float), ctypes.c_int64]
            function.restype = ctypes.c_int64
        lib.sf_command.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
        lib.sf_close.argtypes = [ctypes.c_void_p]
        lib.sf_strerror.argtypes = [ctypes.c_void_p]
        lib.sf_strerror.restype = ctypes.c_char_p

    def convert(self, source: Path, target: Path) -> str:
        """The ending of ``target`` decides the format. Returns what went wrong, or nothing."""
        error = self._convert(source, target)
        hidden = _hidden_mp3(source) if error else None
        if hidden is None:
            return error
        with tempfile.TemporaryDirectory(prefix="openecliptic_sound_") as folder:
            unpacked = Path(folder) / "sound.mp3"
            unpacked.write_bytes(hidden)
            return self._convert(unpacked, target)

    def _convert(self, source: Path, target: Path) -> str:
        info = _Info()
        reader = self._open(source, _READ, info)
        if not reader:
            return self._error(None)
        try:
            output = _Info(
                samplerate=info.samplerate, channels=info.channels,
                format=_FORMATS[target.suffix.lower()],
            )
            writer = self._open(target, _WRITE, output)
            if not writer:
                return self._error(None)
            self._lib.sf_command(writer, _CLIP, None, 1)
            error, copied = "", 0
            buffer = (ctypes.c_float * (_BLOCK * info.channels))()
            while frames := self._lib.sf_readf_float(reader, buffer, _BLOCK):
                if self._lib.sf_writef_float(writer, buffer, frames) != frames:
                    error = self._error(writer)
                    break
                copied += frames
            self._lib.sf_close(writer)
            if not error and not copied:
                error = "there is no sound in it"
        finally:
            self._lib.sf_close(reader)
        if error:
            target.unlink(missing_ok=True)  # Half a file is worse than none
        return error

    def _open(self, path: Path, mode: int, info: _Info) -> int | None:
        name = str(path) if sys.platform == "win32" else os.fsencode(path)
        handle: int | None = self._open_file(name, mode, ctypes.byref(info))
        return handle

    def _error(self, handle: int | None) -> str:
        text: bytes = self._lib.sf_strerror(handle)
        return text.decode("utf-8", "replace").strip()


def _hidden_mp3(path: Path) -> bytes | None:
    """The MP3 data of a file that calls itself .wav.

    Many games use a sound collection in which every file is an MP3 behind the words "BMU V1.0".
    """
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if data[:4] == b"RIFF" and b"data" in data[:4096]:  # A real .wav that holds an MP3
        return data[data.index(b"data") + 8 :]
    start = _MP3_FRAME.search(data, 0, 4096)
    return data[start.start() :] if start else None


def find_sound_library(beside: str | None) -> SoundLibrary | None:
    """The copy that came with the FluidSynth program ``beside``, or the one of the system."""
    names = []
    if beside:
        folder = Path(beside).resolve().parent
        names += [str(folder / name) for name in ("sndfile.dll", "libsndfile-1.dll")]
        # Homebrew: /opt/homebrew/bin/fluidsynth, where ctypes does not look by itself
        names.append(str(Path(beside).parent.parent / "lib" / "libsndfile.dylib"))
    names.append(ctypes.util.find_library("sndfile") or "")
    for name in names:
        if name and (os.sep not in name or os.path.isfile(name)):
            try:
                return SoundLibrary(name)
            except (OSError, AttributeError):  # Not a library, or not this one
                continue
    return None
