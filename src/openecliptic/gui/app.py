"""The window: choose the old game, look at it, convert it, read what is left to do."""

from __future__ import annotations

import subprocess
import sys
import tkinter as tk
import traceback
import webbrowser
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont
from typing import TypeVar

from PIL import ImageTk

from .. import __version__, job, play
from ..assets.audio import count_midi_tracks, detect_audio_tools, missing_midi_tools
from ..ir import ConversionReport, EngineVariant, LegacyMap, LegacyProject
from ..preview import MapPainter
from ..progress import Cancelled, Progress, Step
from .background import Background
from .drawing import ALARM, FADED, INK, PAPER, Ecliptic, emblem, empty_sheet, map_sheet
from .look import Look, prepare_system

T = TypeVar("T")
Button = tuple[str, str, Callable[[], object] | None]  # What it says, its style, what it does

_HOME_PAGE = "https://github.com/CodaLilitari/OpenEcliptic"
_HOW_TO_PLAY = f"{_HOME_PAGE}#run-the-converted-game"
_HOW_TO_GET_MUSIC = f"{_HOME_PAGE}#music"
_REPORT_A_BUG = f"{_HOME_PAGE}/issues/new"

_ENGINES = (
    "PlayerWorlds", "Mirage Source", "Konfuze", "Elysium Diamond", "Total Eclipse",
    "Eclipse Evolution", "Eclipse Stable", "Eclipse Origins", "Eclipse Worlds", "Crystalshire",
    "Skywyre",
)
_STEPS = {
    Step.PICTURES: "Converting the pictures",
    Step.SOUNDS: "Converting the sounds",
    Step.MUSIC: "Recording the music",
    Step.MAPS: "Building the maps",
    Step.CHECK: "Checking the new game",
}


class NoGameError(Exception):
    """There is nothing in this folder to convert. The argument says what to do."""


@dataclass
class Game:
    """An old game that was read, and what the window has to know about it."""

    folder: Path
    project: LegacyProject
    painter: MapPainter
    maps: list[LegacyMap]  # Those that somebody has drawn something on
    missing_tilesets: list[int]
    midi_tracks: int
    missing_music_tools: list[str]
    staff_events: int
    shown: int = field(default=0)  # Which of the maps

    @classmethod
    def read(cls, folder: Path, engine: str | None = None) -> Game:
        folder = job.find_game(folder.resolve())
        project = job.parse_legacy_project(folder, profile=job.recognise(folder, engine))
        if job.is_empty(project):
            raise NoGameError(_why_there_is_no_game(folder, project.profile.variant))
        painter = MapPainter(project)
        maps = [m for _, m in sorted(project.maps.items()) if not painter.is_blank(m)]
        missing = {m.index: painter.missing_tilesets(m) for m in maps}
        game = cls(
            folder=folder,
            project=project,
            painter=painter,
            maps=maps,
            missing_tilesets=sorted({n for numbers in missing.values() for n in numbers}),
            midi_tracks=count_midi_tracks(project.profile),
            missing_music_tools=missing_midi_tools(detect_audio_tools()),
            staff_events=job.count_staff_events(project),
        )
        # Begin where new players do, unless that map has lost its pictures
        starts = {c.spawn_map for c in project.classes.values()}
        order = sorted(
            range(len(maps)),
            key=lambda i: (bool(missing[maps[i].index]), maps[i].index not in starts, i),
        )
        game.shown = order[0] if order else 0
        return game

    @property
    def is_known(self) -> bool:
        return self.project.profile.variant != EngineVariant.UNKNOWN


def _why_there_is_no_game(folder: Path, engine: EngineVariant) -> str:
    if engine != EngineVariant.UNKNOWN:
        return (f"This is {engine.label}, but without maps, pictures or sounds. There is nothing "
                "to convert.")
    several = len(job.games_inside(folder))
    if several > 1:
        return f"There are {several} games in “{folder.name}”. Choose the folder of one of them."
    return (f"There is no game in “{folder.name or folder}”. Choose the folder that holds its "
            "Client and Server.")


class App:
    """The window and everything in it."""

    def __init__(self, root: tk.Tk, folder: Path | None = None) -> None:
        self.root = root
        self.look = Look(root)
        self.work = Background(root)
        self.game: Game | None = None
        self.output: Path | None = None
        self.report: ConversionReport | None = None
        self._pictures: dict[str, ImageTk.PhotoImage] = {}  # Tk itself does not keep them alive
        self._share = 0.0  # Where the sun is, and where it is going
        self._goal = 0.0
        self._shown_buttons: tuple[Button, ...] = ()
        self._next_button: ttk.Button | None = None  # The yellow one
        self._redraw: str | None = None  # Timers of Tk
        self._next_step: str | None = None
        self._next_look: str | None = None

        px = self.look.px
        root.title("OpenEcliptic")
        # Laptops with 768 lines are still around, and the taskbar and title bar need some of them
        room = root.winfo_screenwidth() - px(16), root.winfo_screenheight() - px(96)
        width, height = min(px(1040), room[0]), min(px(740), room[1])
        root.minsize(min(px(840), width), min(px(560), height))
        root.geometry(f"{width}x{height}+{(room[0] - width) // 2}+{(room[1] - height) // 2}")
        self._icons = [ImageTk.PhotoImage(emblem(size)) for size in (16, 32, 48, 256)]
        root.iconphoto(True, *self._icons)  # type: ignore[arg-type]
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = self._unexpected
        self._build()
        self._show_start()
        if folder is not None:
            self.open_game(folder)

    # Building ----------------------------------------------------------------------------------

    def _build(self) -> None:
        px = self.look.px
        page = ttk.Frame(self.root, padding=(px(24), px(22), px(24), px(20)))
        page.pack(fill="both", expand=True)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)

        self.chart = tk.Canvas(page, background=PAPER, highlightthickness=0, width=px(400))
        self.chart.grid(row=0, column=0, sticky="nsew")
        self.chart.bind("<Configure>", lambda _: self._redraw_soon())
        self.open_button = ttk.Button(
            self.chart, text="Choose the folder", style="Sun.TButton", command=self.choose_game
        )

        caption = ttk.Frame(page)
        caption.grid(row=1, column=0, pady=(px(8), 0))
        self.caption = caption
        self.before = ttk.Button(caption, text="‹", style="Step.TButton", width=2,
                                 command=lambda: self.turn_page(-1))
        self.after = ttk.Button(caption, text="›", style="Step.TButton", width=2,
                                command=lambda: self.turn_page(1))
        self.map_name = ttk.Label(caption, style="Name.TLabel")
        self.map_facts = ttk.Label(caption, style="Faded.TLabel")
        self.before.pack(side="left")
        self.map_name.pack(side="left", padx=(px(14), px(8)))
        self.map_facts.pack(side="left", padx=(0, px(14)))
        self.after.pack(side="left")
        self.root.bind("<Left>", lambda _: self.turn_page(-1))
        self.root.bind("<Right>", lambda _: self.turn_page(1))
        self.root.bind("<Return>", lambda _: self._go_on())

        side = ttk.Frame(page)
        side.grid(row=0, column=1, rowspan=2, sticky="nsew", padx=(px(28), 0))
        side.rowconfigure(0, weight=1)
        self._build_side(side)

        self.path = tk.Canvas(page, background=PAPER, highlightthickness=0, height=px(76))
        self.path.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(px(14), px(2)))
        self.path.bind("<Configure>", lambda _: self._draw_path(new_size=True))

        ends = ttk.Frame(page)
        ends.grid(row=3, column=0, columnspan=2, sticky="ew")
        ends.columnconfigure((0, 1), weight=1, uniform="ends")
        self.old_path, self.old_button = self._build_end(
            ends, 0, "Old game", "Choose…", self.choose_game
        )
        self.new_path, self.new_button = self._build_end(
            ends, 1, "New game", "Change…", self.choose_output
        )

        bottom = ttk.Frame(page)
        bottom.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(px(16), 0))
        bottom.columnconfigure(0, weight=1)
        self.status = ttk.Label(bottom, wraplength=px(560), justify="left")
        self.status.grid(row=0, column=0, sticky="w")
        self.buttons = ttk.Frame(bottom)
        self.buttons.grid(row=0, column=1, sticky="e")
        self._set_buttons(("Convert", "Sun.TButton", None))
        bottom.update_idletasks()
        bottom.rowconfigure(0, minsize=self.buttons.winfo_reqheight())  # The largest button

    def _build_side(self, side: ttk.Frame) -> None:
        px, look = self.look.px, self.look
        self.notes = tk.Text(
            side, width=38, height=8, wrap="word", font=look.text, background=PAPER,
            foreground=INK, borderwidth=0, highlightthickness=0, cursor="arrow",
            spacing1=px(1), spacing3=px(2), padx=0, pady=0, state="disabled", takefocus=False,
        )
        self.notes.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Scrollbar(side, command=self.notes.yview)

        def follow(first: float, last: float) -> None:
            if float(first) <= 0 and float(last) >= 1:
                bar.grid_remove()
            else:
                bar.grid(row=0, column=1, sticky="nse")
            bar.set(first, last)

        self.notes.configure(yscrollcommand=follow)
        side.columnconfigure(1, minsize=px(18))  # Room for the bar, so that nothing jumps
        column = px(46)
        self.notes.tag_configure("title", font=look.title, spacing3=px(2))
        self.notes.tag_configure("heading", font=look.number, spacing1=px(14), spacing3=px(4))
        self.notes.tag_configure("faded", foreground=FADED)
        self.notes.tag_configure("alarm", foreground=ALARM)
        self.notes.tag_configure("number", font=look.number)
        self.notes.tag_configure("strong", font=look.strong)
        self.notes.tag_configure("small", font=look.small, foreground=FADED)
        self.notes.tag_configure(
            "count", tabs=(column, "right", column + px(10), "left"), spacing1=px(2)
        )
        self.notes.tag_configure(
            "entry", tabs=(column, "right", column + px(10), "left"), spacing1=px(10),
            lmargin2=column + px(10),
        )
        self.notes.tag_configure("inset", lmargin1=column + px(10), lmargin2=column + px(10))

        self.options = ttk.Frame(side)
        self.with_music = tk.BooleanVar(value=True)
        self.music_box = ttk.Checkbutton(self.options, variable=self.with_music)
        self.music_hint = ttk.Label(
            self.options, text="How to get them", foreground=INK, cursor="hand2",
            font=look.link,
        )
        self.music_hint.bind("<Button-1>", lambda _: webbrowser.open(_HOW_TO_GET_MUSIC))
        self.music_reason = ttk.Label(self.options, style="Faded.TLabel", font=look.small,
                                      wraplength=px(290))
        self.with_staff = tk.BooleanVar(value=False)
        self.staff_box = ttk.Checkbutton(self.options, variable=self.with_staff)
        self.staff_reason = ttk.Label(
            self.options, style="Faded.TLabel", font=look.small, wraplength=px(290),
            text="Anyone who plays could become an admin.",
        )

    def _build_end(
        self, ends: ttk.Frame, column: int, title: str, action: str, command: Callable[[], None]
    ) -> tuple[ttk.Label, ttk.Button]:
        px, right = self.look.px, column == 1
        frame = ttk.Frame(ends)
        frame.grid(row=0, column=column, sticky="ew", padx=(px(12), 0) if right else (0, px(12)))
        frame.columnconfigure(0 if right else 1, weight=1)
        text = ttk.Frame(frame)
        text.grid(row=0, column=0 if right else 1, sticky="ew", padx=px(12))
        ttk.Label(text, text=title, font=self.look.strong).pack(anchor="e" if right else "w")
        # It asks for no space of its own. Otherwise, shortening the path would change the space
        # that the path is shortened to, and so on
        path = ttk.Label(text, style="Faded.TLabel", width=1, anchor="e" if right else "w")
        path.pack(fill="x")
        button = ttk.Button(frame, text=action, command=command)
        button.grid(row=0, column=1 if right else 0)
        text.bind("<Configure>", lambda _: self._fit_paths())
        return path, button

    # Showing -----------------------------------------------------------------------------------

    def _show_start(self) -> None:
        self._write(
            ("It reads games made with\n", "heading"),
            *((f"{name}\n", "") for name in _ENGINES),
            ("\nThe new game is made for the Intersect Engine, in a folder of its own. "
             "Your old game is only read, never changed.\n", "faded"),
            (f"\nOpenEcliptic {__version__}", "small"),
        )
        self.caption.grid_remove()
        self.new_button.state(["disabled"])
        self._set_buttons(("Convert", "Sun.TButton", None))
        self._say("")
        self._redraw_soon()

    def _show_game(self) -> None:
        game = self.game
        assert game is not None
        profile = game.project.profile
        name = game.project.game_name.strip() or game.folder.name
        parts: list[tuple[str, str]] = [(f"{name}\n", "title")]
        if game.is_known:
            parts.append((f"{profile.variant.label}\n\n", "faded"))
            parts += [
                (f"\t{count:,}\t".replace(",", " "), "count number") if part == 0
                else (f"{what}\n", "count")
                for count, what in self._inventory(game.project) if count
                for part in (0, 1)
            ]
            if not game.maps:
                parts.append(("\nThere are no maps in it.\n", "faded"))
            if game.missing_tilesets:
                numbers = ", ".join(str(n) for n in game.missing_tilesets)
                parts.append((
                    f"\nPictures of some maps are missing (tilesets {numbers}). Another copy of "
                    "the game may still have them.\n", "",
                ))
            self._write(*parts)
        else:
            parts.append((
                "\nThe engine of this game is unknown. Its pictures and sounds can be converted, "
                "but not its maps, items and monsters.\n\nIf you know what it was made with, "
                "choose it here:\n\n", "",
            ))
            self._write(*parts)
            self._offer_engines()
        self._show_options(game)
        self._allow_changes(True)
        self._set_buttons(("Convert", "Sun.TButton", self.convert))
        self._say("Ready." if game.is_known else "")
        self._move_sun(0.0)
        self._show_map()

    def _offer_engines(self) -> None:
        engines = {v.label: v.value for v in EngineVariant if v != EngineVariant.UNKNOWN}
        choice = ttk.Combobox(self.notes, values=sorted(engines), state="readonly", width=24)

        def choose(_: object) -> None:
            if self.game is not None:
                self.open_game(self.game.folder, engines[choice.get()])

        choice.bind("<<ComboboxSelected>>", choose)
        self.notes.window_create("end", window=choice)  # Goes away with the text

    @staticmethod
    def _inventory(project: LegacyProject) -> Iterable[tuple[int, str]]:
        def words(count: int, one: str, many: str) -> tuple[int, str]:
            return count, one if count == 1 else many

        yield words(len(project.maps), "map", "maps")
        events = sum(len(m.events) for m in project.maps.values())
        yield words(events, "story event", "story events")
        yield words(len(project.npcs), "monster or person", "monsters and people")
        yield words(len(project.items), "item", "items")
        yield words(len(project.shops), "shop", "shops")
        yield words(len(project.spells), "spell", "spells")
        yield words(len(project.resources), "thing to harvest", "things to harvest")
        yield words(len(project.classes), "class", "classes")

    def _show_options(self, game: Game) -> None:
        px = self.look.px
        for widget in self.options.pack_slaves():
            widget.pack_forget()
        inset = px(22)
        if game.midi_tracks:
            tracks = "1 track" if game.midi_tracks == 1 else f"{game.midi_tracks} tracks"
            self.music_box.configure(text=f"Convert the music ({tracks})")
            missing = " and ".join(game.missing_music_tools)
            self.with_music.set(not missing)
            self.music_box.pack(anchor="w")
            if missing:
                self.music_reason.configure(text=f"This needs {missing}.")
                self.music_reason.pack(anchor="w", padx=(inset, 0))
                self.music_hint.pack(anchor="w", padx=(inset, 0))
        if game.staff_events:
            self.staff_box.configure(
                text=f"Keep events that make players admins ({game.staff_events})"
            )
            self.with_staff.set(False)
            self.staff_box.pack(anchor="w", pady=(px(6), 0))
            self.staff_reason.pack(anchor="w", padx=(inset, 0))
        if self.options.pack_slaves():
            self.options.grid(row=2, column=0, columnspan=2, sticky="w", pady=(px(12), 0))
        else:
            self.options.grid_remove()

    def _show_map(self) -> None:
        game = self.game
        if game is not None and game.maps:
            m = game.maps[game.shown]
            self.map_name.configure(text=m.name.strip() or f"Map {m.index}")
            self.map_facts.configure(
                text=f"{m.width} × {m.height} tiles"
                + (f", {game.shown + 1} of {len(game.maps)}" if len(game.maps) > 1 else "")
            )
            for button in (self.before, self.after):
                button.state(["!disabled" if len(game.maps) > 1 else "disabled"])
            self.caption.grid()
        else:
            self.caption.grid_remove()
        self._redraw_soon()

    def _redraw_soon(self) -> None:
        if self._redraw is None:
            self._redraw = self.root.after_idle(self._draw_chart)

    def _draw_chart(self) -> None:
        self._redraw = None
        width, height = self.chart.winfo_width(), self.chart.winfo_height()
        if width < 50 or height < 50:
            return
        scale, px = self.look.scale, self.look.px
        self.chart.delete("all")
        game = self.game
        if game is not None and game.maps:
            m = game.maps[game.shown]
            sheet = map_sheet(game.painter.paint(m), m.width, m.height, width, height, scale)
        else:
            sheet = empty_sheet(width, height, scale)
        self._pictures["chart"] = ImageTk.PhotoImage(sheet)
        self.chart.create_image(width // 2, height // 2, image=self._pictures["chart"])
        if game is None and not self.work.busy:
            middle = height // 2
            self.chart.create_text(
                width // 2, middle - px(58), text="Open your old game", font=self.look.title,
                fill=INK,
            )
            self.chart.create_text(
                width // 2, middle - px(22), font=self.look.text, fill=INK, justify="center",
                text="It is the folder that holds its Client and Server.",
            )
            self.chart.create_window(width // 2, middle + px(26), window=self.open_button)

    def _draw_path(self, *, new_size: bool = False) -> None:
        width, height = self.path.winfo_width(), self.path.winfo_height()
        if width < 50:
            return
        if new_size:
            self.ecliptic = Ecliptic(width, height, self.look.scale)
        self._pictures["path"] = ImageTk.PhotoImage(self.ecliptic.picture(self._share))
        self.path.delete("all")
        self.path.create_image(0, 0, image=self._pictures["path"], anchor="nw")

    def _move_sun(self, goal: float) -> None:
        """Let the sun travel to ``goal``. Going back, it jumps."""
        self._goal = goal
        if goal < self._share:
            self._share = goal
            self._draw_path()
        elif self._next_step is None:
            self._travel()

    def _travel(self) -> None:
        self._next_step = None
        distance = self._goal - self._share
        if distance > 0:
            self._share = min(self._goal, self._share + max(0.004, distance * 0.14))
            self._draw_path()
            self._next_step = self.root.after(16, self._travel)

    def _fit_paths(self) -> None:
        """Long paths lose their middle, because their end says the most."""
        font = tkfont.Font(font=self.look.text)
        for label, path in (
            (self.old_path, self.game.folder if self.game else None), (self.new_path, self.output),
        ):
            whole = shown = str(path or "")
            room, keep = label.winfo_width() - self.look.px(4), len(whole)
            while keep > 8 and font.measure(shown) > room:
                keep -= 1
                shown = f"{whole[: keep // 3]}…{whole[-(keep - keep // 3):]}"
            label.configure(text=shown)

    def _write(self, *parts: tuple[str, str]) -> None:
        self.notes.configure(state="normal")
        self.notes.delete("1.0", "end")
        for text, tags in parts:
            self.notes.insert("end", text, tuple(tags.split()))
        self.notes.configure(state="disabled")
        self.notes.yview_moveto(0)

    def _say(self, text: str, *, alarm: bool = False) -> None:
        self.status.configure(text=text, foreground=ALARM if alarm else INK)

    def _allow_changes(self, allowed: bool) -> None:
        """Folders and options have to stay as they are while something works with them."""
        can_record = self.game is not None and not self.game.missing_music_tools
        for widget, possible in (
            (self.old_button, True), (self.new_button, True), (self.staff_box, True),
            (self.music_box, can_record),
        ):
            widget.state(["!disabled" if allowed and possible else "disabled"])

    def _go_on(self) -> None:
        """Enter presses the yellow button, wherever the focus is."""
        if self.game is None:
            self.choose_game()
        elif self._next_button is not None:
            self._next_button.invoke()

    def _set_buttons(self, *buttons: Button) -> None:
        self._shown_buttons, self._next_button = buttons, None
        for widget in self.buttons.winfo_children():
            widget.destroy()
        for text, style, command in buttons:
            button = ttk.Button(self.buttons, text=text, style=style, command=command or "")
            if command is None:
                button.state(["disabled"])
            elif style == "Sun.TButton":
                self._next_button = button
            button.pack(side="left", padx=(self.look.px(10), 0))

    # What the user does ------------------------------------------------------------------------

    def choose_game(self) -> None:
        if self.work.busy:
            return
        start = self.game.folder.parent if self.game else None
        folder = filedialog.askdirectory(
            parent=self.root, title="Choose the folder of your old game", mustexist=True,
            initialdir=start,
        )
        if folder:
            self.open_game(Path(folder))

    def open_game(self, folder: Path, engine: str | None = None) -> None:
        if self.work.busy:
            return
        before = self._shown_buttons

        def failed(error: Exception) -> None:
            """Then everything stays as it was."""
            self._set_buttons(*before)
            self.old_button.state(["!disabled"])
            if isinstance(error, NoGameError):
                self._say(str(error), alarm=True)
            else:
                self._explain(error, "This folder could not be read.")
            self._redraw_soon()

        self._say("Reading the game…")
        self._set_buttons(("Convert", "Sun.TButton", None))
        self.old_button.state(["disabled"])
        self.work.run(lambda _: Game.read(folder, engine), self._game_read, failed)
        self._redraw_soon()

    def choose_output(self) -> None:
        if self.work.busy or self.game is None or self.output is None:
            return
        folder = filedialog.askdirectory(
            parent=self.root, title="Choose a folder for the new game",
            initialdir=self.output.parent,
        )
        if folder:
            self.output = job.output_in(Path(folder), self.game.folder)
            self._fit_paths()
            if self.report is not None:
                self.report = None
                self._show_game()

    def turn_page(self, step: int) -> None:
        game = self.game
        if game is not None and len(game.maps) > 1:
            game.shown = (game.shown + step) % len(game.maps)
            self._show_map()

    def convert(self) -> None:
        game, output = self.game, self.output
        if self.work.busy or game is None or output is None:
            return
        if job.is_inside(output.resolve(), game.folder):
            messagebox.showinfo(
                "Choose another folder", parent=self.root,
                message="The new game needs a folder outside of the old one, "
                "so that the old game stays as it is.",
            )
            return
        replace = job.database_of(output).exists()
        if replace and not messagebox.askyesno(
            "Replace the converted game?", parent=self.root, icon="warning", default="no",
            message="This folder already holds a converted game.",
            detail="Converting again replaces its database, with everything that was changed in "
            "the Intersect editor since.",
        ):
            return
        self._set_buttons(("Cancel", "TButton", self.cancel))
        self._allow_changes(False)
        self._move_sun(0.0)
        keep_midi, keep_staff = not self.with_music.get(), self.with_staff.get()
        self._long_music = game.midi_tracks > 0 and not keep_midi

        def work(progress: Progress) -> ConversionReport:
            # Read again: a conversion adds to the project, and this may be the second one
            project = job.parse_legacy_project(game.folder, profile=game.project.profile)
            # Intersect's own package has the client and the editor in one folder, so the pictures
            # are not needed twice
            return job.convert(
                project, output, overwrite=replace, keep_midi=keep_midi,
                keep_staff_events=keep_staff, editor_copy=False, progress=progress,
            )

        self.work.run(work, self._converted, self._converting_failed, self._show_progress)

    def cancel(self) -> None:
        self.work.cancel()
        self._say("Stopping…")
        self._set_buttons(("Cancel", "TButton", None))

    def close(self) -> None:
        self.work.close()
        for timer in (self._redraw, self._next_step, self._next_look):
            if timer is not None:
                self.root.after_cancel(timer)
        self.root.destroy()
        self.work.wait()

    # What comes back ---------------------------------------------------------------------------

    def _game_read(self, game: Game) -> None:
        self.game = game
        self.report = None
        self.output = job.suggest_output(game.folder)
        self._fit_paths()
        self._show_game()

    def _show_progress(self, step: Step, done: int, total: int) -> None:
        weights = {
            Step.PICTURES: 3, Step.SOUNDS: 1, Step.MUSIC: 12 if self._long_music else 1,
            Step.MAPS: 3, Step.CHECK: 1,
        }
        before = sum(w for s, w in weights.items() if list(Step).index(s) < list(Step).index(step))
        share = done / total if total else 1.0
        self._move_sun((before + weights[step] * share) / sum(weights.values()))
        counting = step == Step.MUSIC and total > 1 and done < total
        self._say(_STEPS[step] + (f", track {done + 1} of {total}" if counting else "…"))

    def _converted(self, report: ConversionReport) -> None:
        self.report = report
        self._move_sun(1.0)
        parts: list[tuple[str, str]] = []
        if report.errors:
            parts.append(("Something is wrong\n", "title"))
            parts.append((
                "The new game has mistakes that Intersect may not accept. This should not happen. "
                "Please report it:\n", "",
            ))
            parts += [(f"{error}\n", "small") for error in report.errors]
        elif self.game and not self.game.is_known:
            parts.append(("Pictures and sounds only\n", "title"))
            parts.append(("Everything else is left for you to rebuild.\n", ""))
        elif report.not_converted:
            parts.append(("Left for you to rebuild\n", "title"))
            for entry in report.not_converted:
                places = "; ".join(entry["examples"][:4])
                more = " …" if entry["count"] > len(entry["examples"][:4]) else ""
                parts += [
                    (f"\t{entry['count']}\t", "entry number"),
                    (f"{entry['kind']}\n", "entry strong"),
                    (f"{entry['reason']}\n", "inset"),
                ]
                if places:
                    parts.append((f"{places}{more}\n", "inset small"))
        else:
            parts.append(("Nothing is left to do\n", "title"))
            parts.append(("Everything in the old game was carried over.\n", ""))
        if report.warnings:
            parts.append(("Worth knowing\n", "heading"))
            parts += [(f"{warning}\n\n", "") for warning in report.warnings]
        self._write(*parts)
        self.options.grid_remove()
        self._allow_changes(True)
        self._say("Done. Your game is ready for Intersect." if not report.errors else "")
        self._offer_to_play()

    def _converting_failed(self, error: Exception) -> None:
        self._allow_changes(True)
        self._move_sun(0.0)
        self._set_buttons(("Convert", "Sun.TButton", self.convert))
        if isinstance(error, Cancelled):
            self._say("Stopped. What was converted so far is still in the new folder.")
        elif (
            isinstance(error, PermissionError)
            and self.output is not None
            and not job.database_of(self.output).exists()  # Otherwise, Intersect may be using it
        ):
            self._say("OpenEcliptic may not write into this folder. Choose another one for the "
                      "new game.", alarm=True)
        else:
            self._explain(error, "The game could not be converted.")

    # Playing -----------------------------------------------------------------------------------

    def _offer_to_play(self) -> None:
        if not play.can_start_games():
            self._set_buttons(
                ("How to play it", "TButton", lambda: webbrowser.open(_HOW_TO_PLAY)),
                ("Report", "TButton", self.open_report),
                ("Open the folder", "Sun.TButton", self.open_folder),
            )
            return
        self._set_buttons(
            ("Report", "TButton", self.open_report),
            ("Open the folder", "TButton", self.open_folder),
            ("Play it", "Sun.TButton", self.play_game),
        )

    def play_game(self) -> None:
        """Start the game. The first time, it has to be put together with Intersect."""
        package, output = play.package_for_this_computer(), self.output
        if self.work.busy or package is None or output is None:
            return
        if play.has_intersect(output):
            self._put_together(None)
            return
        self._look(
            "Looking for Intersect…",
            lambda: play.find_package(package, output.parent),
            lambda found: self._put_together(found) if found else self._offer_download(package),
        )

    def _look(self, what: str, work: Callable[[], T], done: Callable[[T], None]) -> None:
        """For work that is over in a second or two, so that nobody has to be able to cancel it."""
        self._say(what)
        self._set_buttons(("Play it", "Sun.TButton", None))
        self._allow_changes(False)
        self.work.run(lambda _: work(), done, self._cannot_play)

    def _offer_download(self, package: play.Package) -> None:
        self._allow_changes(True)
        self._write(
            ("Intersect is missing\n", "title"),
            ("\nYour game runs on the Intersect Engine, a free program by Ascension Game Dev.\n\n"
             f"It is a download of {package.megabytes} MB from its own page. It stays in your "
             "Downloads folder, so your other games won't need it again.\n", ""),
        )
        self._say("")
        self._set_buttons(
            ("I have it already…", "TButton", self._choose_package),
            ("Download Intersect", "Sun.TButton", lambda: self._put_together(None)),
        )

    def _choose_package(self) -> None:
        file = filedialog.askopenfilename(
            parent=self.root, title="Choose the file you downloaded",
            initialdir=play.downloads_folder(), filetypes=[("Intersect", "intersect-*.zip")],
        )
        package = play.package_for_this_computer()
        if not file or package is None:
            return
        archive = Path(file)

        def checked(right: bool) -> None:
            if right:
                self._put_together(archive)
            else:
                self._cannot_play(play.WrongPackageError(
                    f"{archive.name} is not the right file. It has to be {package.name}."
                ))

        self._look("Checking the file…", lambda: play.is_package(package, archive), checked)

    def _put_together(self, archive: Path | None) -> None:
        """Fetch Intersect if there is no ``archive``, unpack it, add the game's files, start it."""
        package, game = play.package_for_this_computer(), self.output
        assert package is not None and game is not None

        def work(progress: Progress) -> None:
            """Until the server answers. The client needs no waiting for."""
            if not play.has_intersect(game):
                fetched = archive or play.download(package, play.downloads_folder(), progress)
                play.unpack(fetched, game, progress)
            play.put_in_place(game)
            play.start_server(game, progress)

        self._set_buttons(("Cancel", "TButton", self.cancel))
        self._allow_changes(False)
        self._move_sun(0.0)
        self._downloading = archive is None
        self._say("Getting everything ready…")
        self.work.run(work, self._ready_to_play, self._cannot_play, self._show_putting_together)

    def _show_putting_together(self, step: Step, done: int, total: int) -> None:
        share = done / total if total else 1.0
        if step == Step.DOWNLOAD:
            self._move_sun(0.7 * share)
            self._say(f"Downloading Intersect, {done / 1e6:.0f} of {total / 1e6:.0f} MB")
        elif step == Step.UNPACK:
            self._move_sun(0.7 + 0.15 * share if self._downloading else 0.85 * share)
            self._say("Unpacking Intersect…")
        else:
            self._move_sun(0.85 + 0.15 * share)
            self._say("Starting the server…")

    def _ready_to_play(self, _: None) -> None:
        self._allow_changes(True)
        self._move_sun(1.0)
        game = self.output
        assert game is not None
        self._write(
            ("Your game is running\n", "title"),
            ("\nThe black window is the server. Keep it open while you play.\n\n"
             "In the game, register an account first. The first one becomes the admin.\n\n"
             "If Windows asks whether the server may use the network, allow it only if others "
             "are going to join you.\n\n"
             "What is left to rebuild is in the report. The editor for it is in the same folder "
             "as the client.\n", ""),
        )
        self._offer_to_play()
        self._say("Have fun!")
        if self._next_look is not None:  # Of the client before this one
            self.root.after_cancel(self._next_look)
        self._watch(play.start_client(game))

    def _watch(self, client: subprocess.Popen[bytes], seconds: int = 30) -> None:
        """If the client gives up, it just disappears, and nobody would know why."""
        self._next_look = None
        if client.poll() is None:
            if seconds:
                self._next_look = self.root.after(1000, self._watch, client, seconds - 1)
        elif client.returncode and not self.work.busy:
            self._say("The client has stopped by itself. Maybe the driver of the graphics card is "
                      "too old. More is in the folder “logs” next to the client.", alarm=True)

    def _cannot_play(self, error: Exception) -> None:
        self._allow_changes(True)
        self._move_sun(1.0)
        self._offer_to_play()
        if isinstance(error, Cancelled):
            self._say("Stopped.")
        elif isinstance(error, play.WrongPackageError):
            self._say(str(error), alarm=True)
        elif isinstance(error, play.OtherServerError):
            self._say("Another game's server is still running. Close its black window and try "
                      "again.", alarm=True)
        elif isinstance(error, play.ServerStoppedError):
            self._say(f"The server has stopped by itself. The reason is in {error}.", alarm=True)
        elif isinstance(error, play.DownloadError):
            self._say("Intersect could not be downloaded. Check your internet connection and try "
                      "again.", alarm=True)
        else:
            self._explain(error, "The game could not be started.")

    def _explain(self, error: Exception, what: str) -> None:
        """Say what the user can do about it. If that is nothing, ask for a report."""
        if isinstance(error, PermissionError):
            self._say(f"{what} Another program is using {error.filename or 'one of its files'}. "
                      "Close Intersect's server and editor and try again.", alarm=True)
            return
        if isinstance(error, OSError):
            self._say(f"{what} {error}", alarm=True)
            return
        details = "".join(traceback.format_exception(error)).strip()
        self._say(f"{what} That is a mistake in OpenEcliptic, not yours.", alarm=True)
        self._write(
            ("Please report this\n", "title"),
            ("Copy the details, and paste them into a new report on GitHub.\n\n", ""),
            (f"OpenEcliptic {__version__}\n{details}\n", "small"),
        )

        def copy() -> None:
            self.root.clipboard_clear()
            self.root.clipboard_append(f"OpenEcliptic {__version__}\n{details}")

        self._set_buttons(
            ("Copy the details", "TButton", copy),
            ("Report it", "TButton", lambda: webbrowser.open(_REPORT_A_BUG)),
        )

    def _unexpected(self, _: type[BaseException], error: BaseException, __: object) -> None:
        """A mistake in the window itself. Without this, it would go to a console nobody sees."""
        if isinstance(error, Exception):
            self._explain(error, "Something went wrong.")

    def open_folder(self) -> None:
        if self.output is not None:
            _open(self.output)

    def open_report(self) -> None:
        if self.output is not None:
            _open(self.output / "CONVERSION_REPORT.md")


def _open(path: Path) -> None:
    """Show a folder, or a text in an editor."""
    if sys.platform == "win32":
        import os

        if path.is_dir():
            os.startfile(path)
        else:  # Windows knows no program for .md files
            subprocess.Popen(["notepad.exe", str(path)])
    elif sys.platform == "darwin":  # Without -t, some Macs start Xcode for an .md file
        subprocess.Popen(["open", *([] if path.is_dir() else ["-t"]), str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def main(folder: str | None = None) -> int:
    """Open the window, with the old game in ``folder`` if there is one."""
    prepare_system()
    root = tk.Tk()
    App(root, Path(folder) if folder else None)
    root.mainloop()
    return 0


def start() -> int:
    """For a double click. Dropping a folder on the program opens the game in it."""
    return main(sys.argv[1] if len(sys.argv) > 1 else None)
