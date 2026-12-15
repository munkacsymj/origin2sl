"""The origin2sl window (gui.py).

Most tests use `Job` and the helper functions, which need no screen. The last
class opens the real window; it is skipped where Tk can't open one (CI's
Ubuntu machines have no display).
"""

import contextlib
import logging
import sys
import time
from pathlib import Path

import pytest
from click.testing import CliRunner

from origin2sl import cli, gui
from origin2sl.config import CONFIG_ENV
from origin2sl.record import RECORD_ENV, ConversionRecord
from origin2sl.runner import FrameUnusableError

A = "night/Target_20-43-40"


@pytest.fixture(autouse=True)
def user_files(tmp_path, monkeypatch):
    """Keep the settings file and conversion record inside the test's tmp."""
    settings = tmp_path / "settings" / "config.toml"
    record = tmp_path / "userdata" / "record.sqlite"
    monkeypatch.setenv(CONFIG_ENV, str(settings))
    monkeypatch.setenv(RECORD_ENV, str(record))
    settings.parent.mkdir()
    settings.write_text('observer = "xyz"\nelevation_m = 100\n')
    return settings, record


@pytest.fixture
def processor(monkeypatch):
    """Replace bandaid: Light0003 of each folder is unusable, the rest convert."""

    def convert(job):
        if job.light.name == "Light0003.fits":
            msg = "TooFewStarsError: clouds"
            raise FrameUnusableError(msg)
        logging.getLogger("origin2sl.photometry").info(
            "%s: site 1° N", job.folder.path, extra={"site": "42.8° N, 73.9° W"}
        )
        return f"{job.light.name}\n"

    monkeypatch.setattr(cli, "make_processor", lambda config: convert)


def folder_choices(image_root, tmp_path, **changes):
    values = {
        "from_origin": False,
        "folder": str(image_root),
        "output": str(tmp_path / "stars"),
    }
    values.update(changes)
    return gui.WindowSettings(**values)


def events_of(job):
    found = []
    while not job.events.empty():
        found.append(job.events.get_nowait())
    return found


class TestWindowSettings:
    def test_defaults_read_from_the_origin(self):
        settings = gui.WindowSettings()
        assert settings.from_origin
        assert settings.origin_address == "ftp://origin.local"
        assert not settings.save_raw

    def test_saved_and_read_back(self, tmp_path):
        path = tmp_path / "gui" / "gui.json"
        chosen = gui.WindowSettings(
            from_origin=False, folder="C:/night", output="C:/stars", save_raw=True
        )
        chosen.save(path)
        assert gui.WindowSettings.load(path) == chosen

    @pytest.mark.parametrize("text", ["not json", "[1, 2]", '{"output": 3}'])
    def test_a_bad_file_gives_the_defaults(self, tmp_path, text):
        path = tmp_path / "gui.json"
        path.write_text(text)
        assert gui.WindowSettings.load(path) == gui.WindowSettings()

    def test_missing_file_gives_the_defaults(self, tmp_path):
        assert gui.WindowSettings.load(tmp_path / "no.json") == gui.WindowSettings()

    def test_kept_next_to_the_settings_file(self, user_files):
        assert gui.settings_file() == user_files[0].parent / "gui.json"

    def test_raw_files_are_saved_only_from_the_origin(self):
        origin = gui.WindowSettings(save_raw=True, raw_folder="C:/raw")
        assert str(origin.raw).replace("\\", "/") == "C:/raw"
        folder = gui.WindowSettings(from_origin=False, save_raw=True, raw_folder="x")
        assert folder.raw is None


class TestProblems:
    def test_good_choices(self, image_root, tmp_path):
        assert gui.problems(folder_choices(image_root, tmp_path)) == []

    def test_no_output(self, image_root, tmp_path):
        found = gui.problems(folder_choices(image_root, tmp_path, output=" "))
        assert found == ["Choose a folder for the .star files."]

    def test_missing_folder(self, tmp_path):
        found = gui.problems(folder_choices(tmp_path / "nope", tmp_path))
        assert "doesn't exist" in found[0]

    def test_bad_address(self, tmp_path):
        settings = gui.WindowSettings(origin_address="http://x", output="out")
        assert "address isn't right" in gui.problems(settings)[0]

    @pytest.mark.parametrize("since", ["2026-13-01", "yesterday"])
    def test_since_must_be_a_date(self, since):
        settings = gui.WindowSettings(output="out", since=since)
        assert "isn't a date" in gui.problems(settings)[0]

    def test_since_is_optional(self):
        assert gui.WindowSettings(output="out").since_date is None
        assert str(gui.WindowSettings(since=" 2026-12-01 ").since_date) == (
            "2026-12-01"
        )

    def test_saving_raw_files_needs_a_folder(self):
        settings = gui.WindowSettings(output="out", save_raw=True)
        assert gui.problems(settings) == [
            "Choose a folder for the raw files, or untick saving them."
        ]


class TestDescribeSettings:
    def test_shows_observer_elevation_and_position_rule(self):
        text = gui.describe_settings()
        assert "Observer XYZ" in text
        assert "elevation 100 m" in text
        assert "each frame's own GPS" in text
        assert "nothing set in the settings" in text

    def test_a_missing_settings_file_is_pointed_out(self, user_files):
        user_files[0].unlink()
        text = gui.describe_settings()
        assert text.startswith("No settings file yet")
        assert "init-config --observer" in text

    def test_a_broken_settings_file_is_pointed_out(self, user_files):
        user_files[0].write_text("observer = [")
        assert "has a problem" in gui.describe_settings()


class TestJob:
    def test_converts_and_reports_progress(self, image_root, tmp_path, processor):
        job = gui.Job(folder_choices(image_root, tmp_path))
        job.run()
        events = events_of(job)
        kinds = [event[0] for event in events]
        assert ("total", 6) in events
        assert [e[1] for e in events if e[0] == "progress"] == [1, 2, 3, 4, 5, 6]
        assert ("site", "42.8° N, 73.9° W") in events
        assert kinds[-1] == "done"
        _, lines, ok = events[-1]
        assert ok
        assert lines[0] == "Converted 4 lights."
        assert lines[-1].startswith("Log: ")
        assert (tmp_path / "stars" / A / "Light0001.star").is_file()
        log = (tmp_path / "stars" / cli.LOG_NAME).read_text(encoding="utf-8")
        assert "Converted 4 lights." in log

    def test_warnings_reach_the_window(self, image_root, tmp_path, processor):
        job = gui.Job(folder_choices(image_root, tmp_path))
        job.run()
        warnings = [e[2] for e in events_of(job) if e[0] == "log" and e[1] >= 30]
        assert any("unusable, not tried again" in text for text in warnings)

    def test_dry_run_converts_nothing(self, image_root, tmp_path, processor):
        job = gui.Job(folder_choices(image_root, tmp_path), dry_run=True)
        job.run()
        events = events_of(job)
        assert not any(e[0] == "total" for e in events)
        assert events[-1][1][0] == "Dry run: 6 lights would be converted."
        assert not (tmp_path / "stars").exists()

    def test_stop_before_the_next_light(self, image_root, tmp_path, processor):
        job = gui.Job(folder_choices(image_root, tmp_path))
        job.stop()  # asked before the first light
        job.run()
        _, lines, _ok = events_of(job)[-1]
        assert lines[0] == "Converted 0 lights."
        assert "Stopped before the end" in lines[1]

    def test_since_leaves_older_sessions_alone(self, image_root, tmp_path, processor):
        job = gui.Job(folder_choices(image_root, tmp_path, since="2099-01-01"))
        job.run()
        _, lines, _ok = events_of(job)[-1]
        assert lines[0] == "Converted 0 lights."
        assert any("were left alone" in line for line in lines)

    def test_stopped_part_way_carries_on_next_run(
        self, image_root, tmp_path, processor, user_files
    ):
        job = gui.Job(folder_choices(image_root, tmp_path))
        stop_after = 2

        def put(event, _put=job.events.put):
            _put(event)
            if event == ("progress", stop_after):
                job.stop()

        job.events.put = put
        job.run()
        with ConversionRecord(user_files[1], "test") as record:
            assert record.count() == stop_after
        again = gui.Job(folder_choices(image_root, tmp_path))
        again.run()
        assert ("total", 6 - stop_after) in events_of(again)

    def test_no_observer_code(self, image_root, tmp_path, user_files):
        user_files[0].write_text("elevation_m = 100\n")
        job = gui.Job(folder_choices(image_root, tmp_path))
        job.run()
        kind, text = events_of(job)[-1]
        assert kind == "error"
        assert "no AAVSO observer code" in text

    def test_the_origin_out_of_reach(self, tmp_path):
        job = gui.Job(
            gui.WindowSettings(origin_address="ftp://127.0.0.1:9", output="out")
        )
        job.run()
        kind, text = events_of(job)[-1]
        assert kind == "error"
        assert "can't reach 127.0.0.1" in text

    def test_unexpected_failure_is_still_reported(
        self, image_root, tmp_path, monkeypatch
    ):
        def broken(*args, **kwargs):
            raise RuntimeError("boom")

        monkeypatch.setattr(gui, "run_conversion", broken)
        job = gui.Job(folder_choices(image_root, tmp_path))
        job.run()
        assert events_of(job)[-1] == (
            "error",
            "Something went wrong: RuntimeError: boom",
        )

    def test_in_a_thread(self, image_root, tmp_path, processor):
        job = gui.Job(folder_choices(image_root, tmp_path)).start()
        deadline = time.monotonic() + 30
        while job.running and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not job.running
        assert events_of(job)[-1][0] == "done"

    def test_from_the_origin_saving_raw_files(
        self, make_ftp_server, origin_ftp_root, tmp_path, processor, user_files
    ):
        server = make_ftp_server(origin_ftp_root)
        user_files[0].write_text('observer = "xyz"\n')
        settings = gui.WindowSettings(
            origin_address=f"ftp://{server.host}:{server.port}",
            output=str(tmp_path / "stars"),
            save_raw=True,
            raw_folder=str(tmp_path / "raw"),
        )
        settings.since = "2026-01-01"  # an empty record otherwise means 3 days
        job = gui.Job(settings)
        job.run()
        _, lines, _ok = events_of(job)[-1]
        assert "Converted 4 lights." in lines
        assert any(line.startswith("Saved 14 raw files") for line in lines)
        session = "Target_2026-08-29_20-43-40"
        assert (tmp_path / "raw" / session / "Light0001.fits").is_file()
        assert server.unexpected_commands() == []  # D9


@pytest.fixture
def window(tmp_path, request):
    # _tkinter is the part that talks to Tk; a tkinter folder can be left
    # behind without it, and then importing tkinter alone succeeds.
    pytest.importorskip("_tkinter")
    tk = pytest.importorskip("tkinter")
    # On Windows, Tcl often fails to start ("Can't find a usable init.tcl")
    # while pytest captures the output at file-descriptor level, and the test
    # would skip. So the capture pauses while the window is created.
    capture = request.config.pluginmanager.getplugin("capturemanager")
    try:
        with capture.global_and_fixture_disabled():
            root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display for Tk")
    root.withdraw()
    shown = gui.Window(root, tmp_path / "gui.json")
    yield shown
    with contextlib.suppress(tk.TclError):  # already closed by the test
        root.destroy()


def wait_for_end(window, seconds=30):
    deadline = time.monotonic() + seconds
    while window.job is not None and time.monotonic() < deadline:
        window.root.update()
        time.sleep(0.02)
    assert window.job is None


class TestStarting:
    def test_works_without_a_console(self, monkeypatch):
        # The origin2sl-gui launcher runs under pythonw on Windows, where
        # sys.stdout and sys.stderr are None. bandaid's first model download
        # draws a tqdm progress bar on stderr, which must not fail.
        tqdm = pytest.importorskip("tqdm")
        monkeypatch.setattr(sys, "stdout", None)
        monkeypatch.setattr(sys, "stderr", None)
        gui.give_streams()
        opened = sys.stdout, sys.stderr
        try:
            assert all(stream is not None for stream in opened)
            assert sum(tqdm.tqdm(range(3))) == 3
            print("nothing to see")
        finally:
            for stream in opened:
                stream.close()

    def test_keeps_a_console_it_has(self, monkeypatch):
        console = sys.stderr
        gui.give_streams()
        assert sys.stderr is console

    def test_a_python_without_tk_gets_a_plain_message(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "_tkinter", None)  # import fails
        result = CliRunner().invoke(cli.main, ["gui"])
        assert result.exit_code == 1
        assert "this Python has no window toolkit (Tk)" in result.output
        assert "Traceback" not in result.output

    def test_texts_use_three_dots(self):
        # The Tk that uv's Python has on Linux can't draw the one-character
        # ellipsis (U+2026) and shows garbage.
        source = Path(gui.__file__).read_text(encoding="utf-8")
        assert "\u2026" not in source


class TestWindow:
    def test_raw_files_only_offered_for_the_origin(self, window):
        window.source.set("origin")
        window._source_changed()
        assert str(window.raw_check.cget("state")) == "normal"
        window.source.set("folder")
        window._source_changed()
        assert str(window.raw_check.cget("state")) == "disabled"

    def test_problems_are_shown_and_nothing_starts(self, window):
        window.source.set("folder")
        assert window.start(dry_run=True) is None
        assert "Choose the folder the images are in." in window.messages()

    def test_summary_is_the_window_font_in_bold(self, window):
        from tkinter import font

        summary = font.Font(
            root=window.root, font=window.text.tag_cget("summary", "font")
        )
        default = font.nametofont("TkDefaultFont", root=window.root)
        assert summary.actual("family") == default.actual("family")
        assert summary.actual("weight") == "bold"

    @pytest.mark.parametrize("platform", ["win32", "linux"])
    def test_open_settings_file(self, window, user_files, monkeypatch, platform):
        opened = []
        monkeypatch.setattr(gui.sys, "platform", platform)
        monkeypatch.setattr(gui.subprocess, "Popen", lambda args: opened.append(args))
        monkeypatch.setattr(
            gui.click, "launch", lambda url, locate: opened.append((url, locate))
        )
        window._open_settings()
        path = str(user_files[0])
        if platform == "win32":
            assert opened == [["notepad.exe", path]]  # .toml has no program set
        else:
            assert opened == [(path, True)]  # its folder, with the file selected

    def test_check_then_convert(self, window, image_root, tmp_path, processor):
        window.source.set("folder")
        window.folder.set(str(image_root))
        window.output.set(str(tmp_path / "stars"))
        window.start(dry_run=True)
        wait_for_end(window)
        assert "Dry run: 6 lights would be converted." in window.messages()
        assert str(window.convert_button.cget("state")) == "normal"

        window.start(dry_run=False)
        wait_for_end(window)
        assert "Converted 4 lights." in window.messages()
        assert window.status.get() == "Done."
        assert window.site_text.get() == "Site used: 42.8° N, 73.9° W"
        assert window.bar.cget("value") == 6
        saved = gui.WindowSettings.load(window.choices_file)
        assert saved.folder == str(image_root)

    def test_closing_during_a_run_stops_it_first(
        self, window, image_root, tmp_path, processor, user_files
    ):
        window.source.set("folder")
        window.folder.set(str(image_root))
        window.output.set(str(tmp_path / "stars"))
        job = window.start(dry_run=False)
        job.stop()  # the run stops before its first light
        window.close()
        assert window.closing
        wait_for_end(window)
        with ConversionRecord(user_files[1], "test") as record:
            assert record.count() == 0
