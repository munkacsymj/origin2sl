"""The origin2sl window: convert without typing commands (task 5, D2).

A small `tkinter` window (tkinter comes with Python). The observer chooses where
the images come from (the Origin, or a folder such as a FileZilla copy), where
the ``.star`` files go, and, when reading from the Origin, whether to save the
raw files too (D14). It shows the observer code, elevation and site position
that will be used, the progress, the messages, and the summary at the end.

It converts exactly as the command line does: `Job` calls
`origin2sl.cli.run_conversion`, which calls `origin2sl.runner.convert_tree`.
The conversion runs in a background thread so the window stays responsive; the
thread sends what happens (`Job.events`) to the window, which picks it up
every `POLL_MS` milliseconds. Tk may only be used from the thread that created
it, so the background thread never touches a widget.

Stop asks the run to stop before its next light. Every light handled so far is
recorded, so the next run carries on with the rest (D11). Closing the window
during a run does the same, then closes.

The window remembers its last choices in ``gui.json``, next to the settings
file (`settings_file`).

Start it with ``origin2sl gui``, or ``origin2sl-gui`` (no console window on
Windows).
"""

from __future__ import annotations

import json
import logging
import os
import queue
import subprocess
import sys
import threading
from dataclasses import asdict, dataclass, fields
from datetime import date
from pathlib import Path
from typing import Any

import click

from origin2sl.cli import (
    LOG_NAME,
    SUMMARY_LOGGER,
    ConsoleFilter,
    ConsoleFormatter,
    check_observer,
    log_to,
    run_conversion,
    summary_lines,
)
from origin2sl.config import ConfigError, load_config, resolve_config_path
from origin2sl.ftp_source import parse_ftp_url
from origin2sl.record import resolve_record_path

logger = logging.getLogger(__name__)

#: The file, next to the settings file, where the window keeps its choices.
SETTINGS_NAME = "gui.json"

#: The Origin's address, when the observer hasn't typed another.
DEFAULT_ORIGIN = "ftp://origin.local"

#: How often the window picks up news from the conversion thread.
POLL_MS = 100


@dataclass
class WindowSettings:
    """What the observer chose in the window, kept between sessions.

    Attributes
    ----------
    from_origin : bool
        Read the images from the Origin (True) or from a folder (False).
    origin_address : str
        The Origin's ``ftp://`` address.
    folder : str
        The folder of images, when not reading from the Origin.
    output : str
        Where the ``.star`` files go.
    save_raw : bool
        Also save the raw files (only when reading from the Origin).
    raw_folder : str
        Where to save them.
    since : str
        Only convert sessions from this date on (``YYYY-MM-DD``), like
        ``--since``; empty for no limit after the first run.
    """

    from_origin: bool = True
    origin_address: str = DEFAULT_ORIGIN
    folder: str = ""
    output: str = ""
    save_raw: bool = False
    raw_folder: str = ""
    since: str = ""

    @classmethod
    def load(cls, path: Path) -> WindowSettings:
        """Read the choices saved in `path`; the defaults if there are none.

        Parameters
        ----------
        path : Path
            The ``gui.json`` file.

        Returns
        -------
        WindowSettings
            The saved choices. A missing or unreadable file, or a value of the
            wrong type, gives the default for it.
        """
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(saved, dict):
            return cls()
        settings = cls()
        for item in fields(cls):
            value = saved.get(item.name)
            if isinstance(value, type(getattr(settings, item.name))):
                setattr(settings, item.name, value)
        return settings

    def save(self, path: Path) -> None:
        """Write the choices to `path`, creating its folder if needed.

        Parameters
        ----------
        path : Path
            The ``gui.json`` file.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    @property
    def images(self) -> Path | str:
        """Where the images come from: the address, or the folder."""
        return self.origin_address.strip() if self.from_origin else Path(self.folder)

    @property
    def since_date(self) -> date | None:
        """The `since` date, or None if it is empty.

        Raises
        ------
        ValueError
            If it isn't a ``YYYY-MM-DD`` date.
        """
        text = self.since.strip()
        return date.fromisoformat(text) if text else None

    @property
    def raw(self) -> Path | None:
        """Where to save the raw files, or None if they aren't saved."""
        if self.from_origin and self.save_raw:
            return Path(self.raw_folder)
        return None


def settings_file() -> Path:
    """Return where the window keeps its choices: next to the settings file."""
    return resolve_config_path().parent / SETTINGS_NAME


def problems(settings: WindowSettings) -> list[str]:
    """Return what must be fixed before a run, in plain words.

    Parameters
    ----------
    settings : WindowSettings
        The observer's choices.

    Returns
    -------
    list of str
        Empty if the run can start.
    """
    found = []
    if settings.from_origin:
        try:
            parse_ftp_url(settings.origin_address.strip())
        except ValueError as error:
            found.append(f"The Origin's address isn't right: {error}.")
    elif not settings.folder.strip():
        found.append("Choose the folder the images are in.")
    elif not Path(settings.folder).is_dir():
        found.append(f"The images folder {settings.folder} doesn't exist.")
    if not settings.output.strip():
        found.append("Choose a folder for the .star files.")
    if settings.from_origin and settings.save_raw and not settings.raw_folder.strip():
        found.append("Choose a folder for the raw files, or untick saving them.")
    try:
        settings.since_date  # noqa: B018 (checking it parses)
    except ValueError:
        found.append(
            f"'{settings.since}' isn't a date: write it as YYYY-MM-DD, or leave it "
            "empty."
        )
    return found


def describe_settings() -> str:
    """Say which observer code, elevation and position the settings give.

    Returns
    -------
    str
        One or two lines for the window, or what is wrong with the settings.
    """
    path = resolve_config_path()
    if not path.is_file():
        return (
            f"No settings file yet ({path}). Create it with:\n"
            "    uv run origin2sl init-config --observer XYZ  (your AAVSO code)"
        )
    try:
        config = load_config()
    except ConfigError as error:
        return f"The settings file has a problem: {error}"
    observer = config.observer or "not set (add it to the settings file)"
    if config.source is None:
        elevation = f"{config.elevation_m:g} m (default: set elevation_m!)"
    else:
        elevation = f"{config.elevation_m:g} m"
    if config.latitude is not None and config.longitude is not None:
        fallback = f"the settings' {config.latitude:g}, {config.longitude:g}"
    else:
        fallback = "nothing set in the settings, so it isn't converted"
    return (
        f"Observer {observer}   ·   elevation {elevation}\n"
        f"Position: each frame's own GPS (for a frame without GPS: {fallback})"
    )


class _ToWindow(logging.Handler):
    """Passes log messages to the window, as the console would show them."""

    def __init__(self, events: queue.Queue) -> None:
        super().__init__()
        self.events = events
        self.setFormatter(ConsoleFormatter("%(message)s"))
        self.addFilter(ConsoleFilter(verbose=False))

    def emit(self, record: logging.LogRecord) -> None:
        site = getattr(record, "site", None)
        if site is not None:
            self.events.put(("site", site))
        self.events.put(("log", record.levelno, self.format(record)))


class Job:
    """One conversion, run in a background thread.

    Parameters
    ----------
    settings : WindowSettings
        The observer's choices; check them with `problems` first.
    dry_run : bool
        Only list what would be converted.

    Attributes
    ----------
    events : queue.Queue
        What happens, for the window, as tuples:
        ``("log", level, text)``, ``("site", text)``, ``("total", n)``,
        ``("progress", n)``, ``("done", summary_lines, ok)`` or
        ``("error", text)``. The last event is always ``done`` or ``error``.
    """

    def __init__(self, settings: WindowSettings, *, dry_run: bool = False) -> None:
        self.settings = settings
        self.dry_run = dry_run
        self.events: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> Job:
        """Start the conversion in a background thread."""
        self._thread = threading.Thread(target=self.run, name="origin2sl-run")
        self._thread.daemon = True
        self._thread.start()
        return self

    def stop(self) -> None:
        """Ask the run to stop before its next light."""
        self._stop.set()

    @property
    def running(self) -> bool:
        """Whether the background thread is still working."""
        return self._thread is not None and self._thread.is_alive()

    def run(self) -> None:
        """Run the conversion here (`start` calls this in a thread)."""
        try:
            self._run()
        except click.ClickException as error:
            self.events.put(("error", error.format_message()))
        except Exception as error:  # the window must always hear the end
            logger.exception("the run failed")
            self.events.put(
                ("error", f"Something went wrong: {type(error).__name__}: {error}")
            )

    def _run(self) -> None:
        try:
            config = load_config()
        except ConfigError as error:
            raise click.ClickException(str(error)) from error
        if not self.dry_run:
            check_observer(config, None)
        record_file = resolve_record_path(config.record)
        images, output = self.settings.images, Path(self.settings.output)
        since = self.settings.since_date

        if not self.dry_run:
            # Count first, so the progress bar knows the total. Quietly: the
            # run itself says what it does, folder by folder. Three side
            # effects: over FTP the Origin's folder tree is listed twice; a
            # message from the count never reaches the window (the log handler
            # is added below), but the real run repeats it; and closing the
            # window during the count waits until the count is done, because
            # Stop is only checked between lights.
            plan = run_conversion(
                images, output, config, record_file, since=since, dry_run=True
            )
            self.events.put(("total", len(plan.would_convert)))

        done = 0

        def progress(_light: object) -> None:
            nonlocal done
            done += 1
            self.events.put(("progress", done))

        log_file = None if self.dry_run else output / LOG_NAME
        with log_to(log_file, console=False, extra=(_ToWindow(self.events),)):
            report = run_conversion(
                images,
                output,
                config,
                record_file,
                since=since,
                dry_run=self.dry_run,
                save_raw=self.settings.raw,
                progress=progress,
                should_stop=self._stop.is_set,
            )
            lines = summary_lines(report, output, self.dry_run)
            for line in lines:
                logging.getLogger(SUMMARY_LOGGER).info("%s", line.strip())
        if log_file is not None:
            lines.append(f"Log: {log_file}")
        self.events.put(("done", lines, report.ok))


class Window:
    """The origin2sl window.

    Parameters
    ----------
    root : tkinter.Tk
        The Tk root to build the window in.
    choices_file : Path
        Where the window keeps its choices (`settings_file` normally).
    """

    def __init__(self, root: Any, choices_file: Path) -> None:
        import tkinter as tk
        from tkinter import font, ttk

        self.tk, self.ttk = tk, ttk
        self.root = root
        self.choices_file = choices_file
        self.job: Job | None = None
        self.total: int | None = None
        self.closing = False
        saved = WindowSettings.load(choices_file)

        root.title("origin2sl: Origin images to AAVSO starlists")
        if root.tk.call("tk", "windowingsystem") == "x11":
            # Linux: the default ttk theme looks dated; clam is built in.
            ttk.Style(root).theme_use("clam")
        root.minsize(720, 520)
        root.protocol("WM_DELETE_WINDOW", self.close)
        frame = ttk.Frame(root, padding=10)
        frame.grid(sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        frame.columnconfigure(1, weight=1)

        # Where the images come from.
        self.source = tk.StringVar(value="origin" if saved.from_origin else "folder")
        self.address = tk.StringVar(value=saved.origin_address)
        self.folder = tk.StringVar(value=saved.folder)
        ttk.Label(frame, text="Images from:").grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(
            frame,
            text="The Origin, over Wi-Fi",
            variable=self.source,
            value="origin",
            command=self._source_changed,
        ).grid(row=0, column=1, sticky="w")
        ttk.Entry(frame, textvariable=self.address).grid(
            row=1, column=1, sticky="ew", padx=(20, 0)
        )
        ttk.Radiobutton(
            frame,
            text="A folder on this computer (such as a FileZilla copy)",
            variable=self.source,
            value="folder",
            command=self._source_changed,
        ).grid(row=2, column=1, sticky="w", pady=(6, 0))
        self.folder_entry = ttk.Entry(frame, textvariable=self.folder)
        self.folder_entry.grid(row=3, column=1, sticky="ew", padx=(20, 0))
        self.folder_button = ttk.Button(
            frame, text="Browse...", command=lambda: self._browse(self.folder)
        )
        self.folder_button.grid(row=3, column=2, padx=(6, 0))

        # Where the .star files go.
        self.output = tk.StringVar(value=saved.output)
        ttk.Label(frame, text="Star files to:").grid(
            row=4, column=0, sticky="w", pady=(10, 0)
        )
        ttk.Entry(frame, textvariable=self.output).grid(
            row=4, column=1, sticky="ew", pady=(10, 0)
        )
        ttk.Button(
            frame, text="Browse...", command=lambda: self._browse(self.output)
        ).grid(row=4, column=2, padx=(6, 0), pady=(10, 0))

        # Saving the raw files (D14).
        self.save_raw = tk.BooleanVar(value=saved.save_raw)
        self.raw_folder = tk.StringVar(value=saved.raw_folder)
        self.raw_check = ttk.Checkbutton(
            frame,
            text="Also save the raw files to (about 0.5 GB per session):",
            variable=self.save_raw,
            command=self._source_changed,
        )
        self.raw_check.grid(row=5, column=1, sticky="w", pady=(10, 0))
        self.raw_entry = ttk.Entry(frame, textvariable=self.raw_folder)
        self.raw_entry.grid(row=6, column=1, sticky="ew", padx=(20, 0))
        self.raw_button = ttk.Button(
            frame, text="Browse...", command=lambda: self._browse(self.raw_folder)
        )
        self.raw_button.grid(row=6, column=2, padx=(6, 0))

        # Which sessions.
        self.since = tk.StringVar(value=saved.since)
        ttk.Label(frame, text="Only sessions from:").grid(
            row=7, column=0, sticky="w", pady=(10, 0)
        )
        since_row = ttk.Frame(frame)
        since_row.grid(row=7, column=1, sticky="w", pady=(10, 0))
        ttk.Entry(since_row, textvariable=self.since, width=12).pack(side="left")
        ttk.Label(
            since_row,
            text="YYYY-MM-DD, optional (the command line's --since). Without "
            "it, a first run converts only the last 3 days.",
            wraplength=420,
        ).pack(side="left", padx=(6, 0))

        # The settings that will be used.
        box = ttk.LabelFrame(frame, text="Settings used", padding=6)
        box.grid(row=8, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        box.columnconfigure(0, weight=1)
        self.settings_text = tk.StringVar(value=describe_settings())
        self.site_text = tk.StringVar(value="Site used: shown once a frame is done")
        ttk.Label(box, textvariable=self.settings_text).grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(box, textvariable=self.site_text).grid(row=1, column=0, sticky="w")
        ttk.Button(box, text="Open settings file", command=self._open_settings).grid(
            row=0, column=1, rowspan=2, padx=(6, 0)
        )

        # Buttons and progress.
        buttons = ttk.Frame(frame)
        buttons.grid(row=9, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        self.check_button = ttk.Button(
            buttons,
            text="Check what would be converted",
            command=lambda: self.start(dry_run=True),
        )
        self.check_button.pack(side="left")
        self.convert_button = ttk.Button(
            buttons, text="Convert", command=lambda: self.start(dry_run=False)
        )
        self.convert_button.pack(side="left", padx=6)
        self.stop_button = ttk.Button(
            buttons, text="Stop", command=self.stop, state="disabled"
        )
        self.stop_button.pack(side="left")
        self.status = tk.StringVar(value="Ready.")
        ttk.Label(buttons, textvariable=self.status).pack(side="left", padx=10)
        self.bar = ttk.Progressbar(frame, mode="determinate")
        self.bar.grid(row=10, column=0, columnspan=3, sticky="ew", pady=(6, 0))

        # Messages.
        messages = ttk.Frame(frame)
        messages.grid(row=11, column=0, columnspan=3, sticky="nsew", pady=(6, 0))
        frame.rowconfigure(11, weight=1)
        messages.columnconfigure(0, weight=1)
        messages.rowconfigure(0, weight=1)
        self.text = tk.Text(messages, height=14, wrap="word", state="disabled")
        scroll = ttk.Scrollbar(messages, command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.text.tag_configure("warning", foreground="#9a5b00")
        self.text.tag_configure("error", foreground="#b00020")
        # The window's own font, in bold. A ("TkDefaultFont", 10, "bold") tuple
        # would name a font family that doesn't exist, and each computer would
        # pick its own fallback. Kept on self, or Tk forgets the font.
        self.bold = font.nametofont("TkDefaultFont", root=root).copy()
        self.bold.configure(weight="bold")
        self.text.tag_configure("summary", font=self.bold)

        self._source_changed()

    # --- choices -------------------------------------------------------------

    def choices(self) -> WindowSettings:
        """Return what is chosen in the window now."""
        return WindowSettings(
            from_origin=self.source.get() == "origin",
            origin_address=self.address.get(),
            folder=self.folder.get(),
            output=self.output.get(),
            save_raw=self.save_raw.get(),
            raw_folder=self.raw_folder.get(),
            since=self.since.get(),
        )

    def _source_changed(self) -> None:
        from_origin = self.source.get() == "origin"
        folder_state = "disabled" if from_origin else "normal"
        self.folder_entry.configure(state=folder_state)
        self.folder_button.configure(state=folder_state)
        # Saving raw files only makes sense for the Origin: a folder's files
        # are already on this computer.
        self.raw_check.configure(state="normal" if from_origin else "disabled")
        raw_state = "normal" if from_origin and self.save_raw.get() else "disabled"
        self.raw_entry.configure(state=raw_state)
        self.raw_button.configure(state=raw_state)

    def _browse(self, variable: Any) -> None:
        from tkinter import filedialog

        chosen = filedialog.askdirectory(initialdir=variable.get() or None)
        if chosen:
            variable.set(str(Path(chosen)))

    def _open_settings(self) -> None:
        path = resolve_config_path()
        if not path.is_file():
            self._message(
                f"There is no settings file yet. Create it with: origin2sl "
                f"init-config --observer XYZ (it will be {path})",
                "error",
            )
            return
        if sys.platform == "win32":
            # Windows usually has no program set for .toml files, and would ask
            # which one to use.
            subprocess.Popen(["notepad.exe", str(path)])
        else:
            click.launch(str(path), locate=True)  # its folder, file selected

    # --- running -------------------------------------------------------------

    def start(self, *, dry_run: bool) -> Job | None:
        """Start a conversion (or a dry run) with the window's choices.

        Parameters
        ----------
        dry_run : bool
            Only list what would be converted.

        Returns
        -------
        Job or None
            The job started, or None if something must be fixed first (it is
            shown in the message area).
        """
        if self.job is not None:
            return None
        settings = self.choices()
        self._clear()
        found = problems(settings)
        if found:
            for text in found:
                self._message(text, "error")
            return None
        settings.save(self.choices_file)
        self.settings_text.set(describe_settings())
        self.total = None
        self.bar.configure(mode="indeterminate", value=0)
        self.bar.start(15)
        self.status.set(
            "Checking..." if dry_run else "Counting the lights to convert..."
        )
        self._set_running(True)
        self.job = Job(settings, dry_run=dry_run).start()
        self.root.after(POLL_MS, self._poll)
        return self.job

    def stop(self) -> None:
        """Ask the running conversion to stop before its next light."""
        if self.job is not None:
            self.job.stop()
            self.status.set("Stopping after the current light...")
            self.stop_button.configure(state="disabled")

    def close(self) -> None:
        """Close the window; during a run, stop it safely first."""
        if self.job is None:
            self.root.destroy()
            return
        self.closing = True
        self.stop()
        self.status.set("Stopping after the current light, then closing...")

    def _set_running(self, running: bool) -> None:
        idle = "disabled" if running else "normal"
        self.check_button.configure(state=idle)
        self.convert_button.configure(state=idle)
        self.stop_button.configure(state="normal" if running else "disabled")

    def _poll(self) -> None:
        job = self.job
        if job is None:
            return
        while True:
            try:
                event = job.events.get_nowait()
            except queue.Empty:
                break
            self._handle(event)
            if self.job is None:
                return
        self.root.after(POLL_MS, self._poll)

    def _handle(self, event: tuple) -> None:
        kind = event[0]
        if kind == "log":
            _, level, text = event
            tag = None
            if level >= logging.ERROR:
                tag = "error"
            elif level >= logging.WARNING:
                tag = "warning"
            self._message(text, tag)
        elif kind == "site":
            self.site_text.set(f"Site used: {event[1]}")
        elif kind == "total":
            self.total = event[1]
            self.bar.stop()  # end the "counting" movement
            self.bar.configure(mode="determinate", maximum=max(self.total, 1), value=0)
            self.status.set(f"0 of {self.total} lights")
        elif kind == "progress":
            self.bar.configure(value=event[1])
            if self.total is not None:
                self.status.set(f"{event[1]} of {self.total} lights")
        elif kind in ("done", "error"):
            self._finish(event)

    def _finish(self, event: tuple) -> None:
        if str(self.bar.cget("mode")) == "indeterminate":
            self.bar.stop()  # this also empties the bar, so only when moving
            self.bar.configure(mode="determinate")
        if event[0] == "done":
            _, lines, ok = event
            self._message("")
            for line in lines:
                self._message(line, "summary" if not line.startswith(" ") else None)
            self.status.set("Done." if ok else "Done, with problems: see below.")
        else:
            self._message(event[1], "error")
            self.status.set("Stopped: see the message below.")
        self.job = None
        self._set_running(False)
        if self.closing:
            self.root.destroy()

    # --- messages ------------------------------------------------------------

    def _clear(self) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")

    def _message(self, text: str, tag: str | None = None) -> None:
        self.text.configure(state="normal")
        self.text.insert("end", text + "\n", (tag,) if tag else ())
        self.text.see("end")
        self.text.configure(state="disabled")

    def messages(self) -> str:
        """Return the message area's text (for tests)."""
        return self.text.get("1.0", "end")


def give_streams() -> None:
    """Give Python somewhere to write when it has no console.

    The ``origin2sl-gui`` launcher runs under ``pythonw`` on Windows, which
    opens no console: `sys.stdout` and `sys.stderr` are None, and anything that
    writes to them fails. bandaid's first run on a computer downloads its
    centroiding model with a progress bar on stderr, which would fail every
    light. Writing to the null device instead loses nothing: the window and the
    log file get the messages.
    """
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, Path(os.devnull).open("w", encoding="utf-8"))  # noqa: SIM115


def import_tk() -> Any:
    """Import tkinter, or explain plainly that this Python has no Tk.

    Returns
    -------
    module
        The `tkinter` module.

    Raises
    ------
    click.ClickException
        If this Python has no Tk. ``_tkinter`` is the part that talks to Tk:
        a ``tkinter`` folder can be left behind without it.
    """
    try:
        import _tkinter  # noqa: F401
        import tkinter
    except ImportError as error:
        raise click.ClickException(
            "this Python has no window toolkit (Tk). See docs/troubleshooting.md, "
            "'The window'."
        ) from error
    return tkinter


def main() -> None:
    """Open the origin2sl window."""
    give_streams()
    try:
        tk = import_tk()
    except click.ClickException as error:
        error.show()
        sys.exit(error.exit_code)

    root = tk.Tk()
    Window(root, settings_file())
    root.mainloop()
