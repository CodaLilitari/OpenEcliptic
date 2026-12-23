"""How the window looks: fonts, colors and buttons."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Any

from PIL import ImageTk

from .drawing import CORONA, FADED, INK, LINE, PAPER, SHEET, SUN, button, check_box

# Georgia is what Eclipse Origins wrote its names in. The others stand in for it on other systems.
_BOOK_FONTS = ("Georgia", "Gelasio", "Noto Serif", "DejaVu Serif")
_PLAIN_FONTS = ("Segoe UI", "Helvetica Neue", "Open Sans", "Noto Sans", "DejaVu Sans")


class Look:
    """Fonts and styles for one window."""

    def __init__(self, root: tk.Tk) -> None:
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96)
        families = set(tkfont.families(root))
        usual = tkfont.nametofont("TkDefaultFont", root).actual("family")
        book = next((f for f in _BOOK_FONTS if f in families), usual)
        plain = next((f for f in _PLAIN_FONTS if f in families), usual)
        # A negative size means pixels. Points would make everything smaller on macOS
        self.title = (book, -self.px(27))
        self.name = (book, -self.px(17), "italic")  # Places are in italics on maps
        self.number = (book, -self.px(19))
        self.text = (plain, -self.px(13))
        self.small = (plain, -self.px(12))
        self.link = (plain, -self.px(12), "underline")
        self.strong = (plain, -self.px(13), "bold")
        self._images: list[ImageTk.PhotoImage] = []  # Tk itself does not keep them alive
        root.configure(background=PAPER)
        root.bind_class("TButton", "<Return>", _press)
        self._styles(root)

    def px(self, size: float) -> int:
        return round(size * self.scale)

    def _styles(self, root: tk.Tk) -> None:
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", background=PAPER, foreground=INK, font=self.text)
        style.configure("Faded.TLabel", foreground=FADED)
        style.configure("Name.TLabel", font=self.name)
        self._button(style, "TButton", SHEET, "#FFFFFF", LINE, self.text, (12, 5))
        self._button(style, "Sun.TButton", SUN, CORONA, "#E0A400", self.strong, (26, 9))
        self._button(style, "Step.TButton", PAPER, SHEET, LINE, self.number, (2, 0))
        self._check_box(style)
        style.configure("TCombobox", fieldbackground=SHEET, background=SHEET, bordercolor=INK,
                        arrowcolor=INK, selectbackground=SHEET, selectforeground=INK,
                        padding=self.px(4))
        style.map("TCombobox", fieldbackground=[("readonly", SHEET)])
        style.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {
            "sticky": "ns", "children": [("Vertical.Scrollbar.thumb", {"sticky": "nsew"})]})])
        style.configure("Vertical.TScrollbar", background=LINE, troughcolor=PAPER,
                        bordercolor=PAPER, lightcolor=LINE, darkcolor=LINE, gripcount=0,
                        arrowsize=self.px(9))
        style.map("Vertical.TScrollbar", background=[("active", FADED)])

    def _button(
        self, style: ttk.Style, name: str, fill: str, hover: str, pressed: str,
        font: tuple[str, int] | tuple[str, int, str], padding: tuple[int, int],
    ) -> None:
        def image(color: str, edge: str = INK, *, focused: bool = False) -> ImageTk.PhotoImage:
            self._images.append(
                ImageTk.PhotoImage(button(color, edge, self.scale, focused=focused))
            )
            return self._images[-1]

        element = f"{name}.background"
        # The first state that fits wins
        style.element_create(
            element, "image", image(fill),
            ("disabled", image(PAPER, LINE)),
            ("pressed", image(pressed)),
            ("focus", "active", image(hover, focused=True)),
            ("focus", image(fill, focused=True)),
            ("active", image(hover)),
            border=self.px(8), sticky="nsew",
        )
        style.layout(name, [(element, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [
                ("Button.label", {"sticky": "nsew"})]})]})])
        style.configure(name, font=font, padding=tuple(self.px(p) for p in padding),
                        anchor="center", background=PAPER)
        style.map(name, foreground=[("disabled", LINE)], background=[("active", PAPER)])

    def _check_box(self, style: ttk.Style) -> None:
        def image(checked: bool, **how: bool) -> ImageTk.PhotoImage:
            self._images.append(ImageTk.PhotoImage(check_box(checked, self.scale, **how)))
            return self._images[-1]

        style.element_create(
            "Box.indicator", "image", image(False),
            ("disabled", "selected", image(True, off=True)),
            ("disabled", image(False, off=True)),
            ("focus", "selected", image(True, focused=True)),
            ("selected", image(True)),
            ("focus", image(False, focused=True)),
            width=self.px(24), sticky="w",
        )
        style.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nsew", "children": [
            ("Box.indicator", {"side": "left", "sticky": ""}),
            ("Checkbutton.label", {"side": "left", "sticky": "nsew"})]})])
        style.configure("TCheckbutton", padding=(0, self.px(2)))
        style.map("TCheckbutton", background=[("active", PAPER)],
                  foreground=[("disabled", FADED)])


def _press(event: tk.Event[Any]) -> str:
    """Tk only knows the space bar."""
    event.widget.invoke()
    return "break"  # The window has another idea of what Enter means


def prepare_system() -> None:
    """Windows has to be told to draw sharply on fine screens, and to show our icon below."""
    if sys.platform == "win32":
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CodaLilitari.OpenEcliptic")
        except (AttributeError, OSError):  # Windows 7 and older
            pass
