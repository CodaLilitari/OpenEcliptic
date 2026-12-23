"""Work that takes a while, done beside the window so that it never freezes."""

from __future__ import annotations

import gc
import queue
import threading
import tkinter as tk
from collections.abc import Callable
from typing import Any, TypeVar

from ..progress import Cancelled, Progress, Step, silent

T = TypeVar("T")

_EVERY_MS = 30
_PATIENCE = 5  # Seconds


class Background:
    """Runs one piece of work at a time. What it says and returns arrives in the window's thread.

    While it works, Python's garbage collector is off: it would run in the thread of the work, and
    Tk crashes if parts of a window are deleted there.
    """

    def __init__(self, root: tk.Misc) -> None:
        self._root = root
        self._inbox: queue.SimpleQueue[tuple[Callable[..., None], tuple[Any, ...]]]
        self._inbox = queue.SimpleQueue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._timer = ""
        self.busy = False
        self._collect()

    def run(
        self,
        work: Callable[[Progress], T],
        done: Callable[[T], None],
        failed: Callable[[Exception], None],
        show_progress: Progress = silent,
    ) -> None:
        """Do ``work``, which gets a progress function. The others run in the window's thread."""
        assert not self.busy
        self.busy = True
        self._stop = stop = threading.Event()
        gc.disable()

        def report(step: Step, done: int, total: int) -> None:
            if stop.is_set():
                raise Cancelled
            self._inbox.put((show_progress, (step, done, total)))

        def go() -> None:
            try:
                result = work(report)
            except Exception as error:  # Whatever it is, the user has to hear about it
                self._inbox.put((self._finish, (failed, error)))
            else:
                self._inbox.put((self._finish, (done, result)))

        self._thread = threading.Thread(target=go, name="openecliptic-work", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        self._stop.set()

    def close(self) -> None:
        """The window is about to go. Nothing arrives in it any more."""
        self.cancel()
        self._root.after_cancel(self._timer)

    def wait(self) -> None:
        """Give cancelled work a moment to end. It may have to stop other programs first."""
        if self._thread is not None:
            self._thread.join(_PATIENCE)
        gc.enable()

    def _finish(self, call: Callable[[Any], None], value: Any) -> None:
        self.busy = False
        gc.enable()
        gc.collect()
        call(value)

    def _collect(self) -> None:
        while True:
            try:
                call, values = self._inbox.get_nowait()
            except queue.Empty:
                break
            call(*values)
        self._timer = self._root.after(_EVERY_MS, self._collect)
