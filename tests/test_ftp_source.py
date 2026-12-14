"""The FTP image source, against the local test FTP server (Phase 2, task 4)."""

import os
import socket
import time
from datetime import date
from pathlib import PurePosixPath
from types import SimpleNamespace

import pytest
from conftest import SHAPE

from origin2sl import ftp_source
from origin2sl.devtools.ftp_server import Faults
from origin2sl.folders import find_session_folders
from origin2sl.ftp_source import (
    DEFAULT_FOLDER,
    ForbiddenCommandError,
    FTPSource,
    _duration,
    parse_ftp_url,
    parse_list_line,
    parse_mdtm,
)
from origin2sl.record import ConversionRecord
from origin2sl.runner import convert_tree
from origin2sl.sources import ROOT, LocalSource, SourceUnavailableError, walk

SESSION = PurePosixPath("Target_2026-08-29_20-43-40")
LIGHT = SESSION / "Light0002.fits"
#: Where the synthetic lights' pixels end: one 2880-byte header block, then
#: 16-bit pixels. The rest of the file is FITS padding.
PIXELS_END = 2880 + SHAPE[0] * SHAPE[1] * 2


@pytest.fixture
def serve(make_ftp_server, origin_ftp_root):
    """Start test servers for `origin_ftp_root`; afterwards check D9 on each."""
    servers = []

    def start(**options):
        server = make_ftp_server(origin_ftp_root, **options)
        servers.append(server)
        return server

    yield start
    for server in servers:
        assert server.unexpected_commands() == []  # D9: only read-only commands


@pytest.fixture
def photos(origin_ftp_root):
    """The local folder the test server shows as /Astrophotography."""
    return origin_ftp_root / "Astrophotography"


def open_source(server, folder=DEFAULT_FOLDER, **options):
    options = {"timeout": 2, "retry_for": 5, "retry_delay": 0.1, **options}
    return FTPSource(server.host, folder, server.port, **options)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class TestListing:
    def test_lists_like_a_local_copy(self, serve, photos):
        local = LocalSource(photos)
        with open_source(serve()) as source:
            for folder in (ROOT, SESSION):
                ftp_folders, ftp_files = source.list_folder(folder)
                local_folders, local_files = local.list_folder(folder)
                assert ftp_folders == local_folders
                # LocalSource's order depends on the OS (Windows ignores case).
                ftp_files = sorted(ftp_files)
                local_files = sorted(local_files)
                assert [(f.path, f.size) for f in ftp_files] == [
                    (f.path, f.size) for f in local_files
                ]
                for ftp_file, local_file in zip(ftp_files, local_files, strict=True):
                    # MDTM is in whole seconds, UTC
                    assert abs(ftp_file.mtime - local_file.mtime) < 1

    def test_finds_the_session_folders(self, serve):
        with open_source(serve()) as source:
            folders, errors = find_session_folders(source)
        assert errors == []
        assert [str(f.path) for f in folders] == [
            "Target_2026-08-29_20-43-40",
            "Target_2026-08-29_21-40-36",
        ]

    def test_root_folder_name(self, serve):
        with open_source(serve(), f"{DEFAULT_FOLDER}/{SESSION}") as source:
            assert source.root_name() == str(SESSION)
            folders, _ = find_session_folders(source)
        assert [f.name for f in folders] == [str(SESSION)]

    def test_describe(self, serve):
        server = serve()
        with open_source(server) as source:
            assert source.describe() == (
                f"ftp://{server.host}:{server.port}/Astrophotography"
            )

    def test_missing_folder(self, serve):
        with open_source(serve()) as source, pytest.raises(FileNotFoundError):
            source.list_folder(PurePosixPath("Nope"))

    def test_missing_root(self, serve):
        with pytest.raises(NotADirectoryError):
            open_source(serve(), "/Nope")

    def test_walk_skips_a_folder_that_vanished(self, serve, photos):
        with open_source(serve()) as source:
            _, _ = source.list_folder(ROOT)  # warm up the connection
            visited = []
            for folder, _ in walk(source):
                visited.append(str(folder))
                if folder == ROOT:
                    for path in (photos / "Target_2026-08-29_21-40-36").iterdir():
                        path.unlink()
                    (photos / "Target_2026-08-29_21-40-36").rmdir()
        assert visited == [".", str(SESSION)]


class TestReading:
    def test_read_bytes_is_byte_for_byte(self, serve, photos):
        with open_source(serve()) as source:
            assert source.read_bytes(LIGHT) == (photos / LIGHT).read_bytes()

    def test_read_head_then_keep_going(self, serve, photos):
        whole = (photos / LIGHT).read_bytes()
        with open_source(serve()) as source:
            assert source.read_head(LIGHT, 2880) == whole[:2880]
            # The cut-short transfer left the connection usable.
            assert source.read_head(LIGHT, 100) == whole[:100]
            assert source.read_bytes(LIGHT) == whole

    def test_read_head_of_a_short_file(self, serve):
        with open_source(serve()) as source:
            assert source.read_head(SESSION / "info.json", 2880) == b"{}"

    def test_missing_file(self, serve):
        with open_source(serve()) as source:
            with pytest.raises(FileNotFoundError):
                source.read_bytes(SESSION / "Light9999.fits")
            with pytest.raises(FileNotFoundError):
                source.read_head(SESSION / "Light9999.fits", 10)
            # still usable afterwards
            assert source.read_head(SESSION / "info.json", 10) == b"{}"


class TestDropouts:
    def test_a_broken_download_resumes(self, serve, photos):
        server = serve(faults=Faults(fail_after_bytes=1500, files=LIGHT.name, times=2))
        with open_source(server) as source:
            assert source.read_bytes(LIGHT) == (photos / LIGHT).read_bytes()
        rests = [int(arg) for cmd, arg in server.commands if cmd == "REST"]
        assert rests
        assert all(rest > 0 for rest in rests)

    def test_rides_out_a_silent_stall(self, serve, photos):
        # Like an Origin switched off and on: silence, then it answers again.
        server = serve(
            faults=Faults(fail_after_bytes=1000, files=LIGHT.name, stall_seconds=2)
        )
        with open_source(server, timeout=0.5) as source:
            start = time.monotonic()
            assert source.read_bytes(LIGHT) == (photos / LIGHT).read_bytes()
        assert time.monotonic() - start > 1.5

    def test_gives_up_when_the_server_is_gone(self, serve):
        server = serve()
        source = open_source(server, timeout=0.5, retry_for=1)
        source.list_folder(ROOT)
        server.stop()
        start = time.monotonic()
        with pytest.raises(SourceUnavailableError, match="lost contact"):
            source.read_bytes(LIGHT)
        assert time.monotonic() - start < 10
        source.close()

    def test_no_progress_at_all_gives_up(self, serve):
        server = serve(faults=Faults(fail_after_bytes=0, files=LIGHT.name, times=99))
        with (
            open_source(server, retry_for=0.5) as source,
            pytest.raises(SourceUnavailableError),
        ):
            source.read_bytes(LIGHT)

    def test_a_long_outage_is_reported_now_and_then(self, serve, monkeypatch, caplog):
        # A pretend clock, so a 10-minute outage takes no real time and the
        # result doesn't depend on how busy the computer is.
        clock = [0.0]

        def sleep(seconds):
            clock[0] += seconds

        fake_time = SimpleNamespace(
            monotonic=lambda: clock[0], sleep=sleep, strptime=time.strptime
        )
        source = open_source(serve(), retry_for=600, retry_delay=10)
        source.list_folder(ROOT)
        monkeypatch.setattr(ftp_source, "time", fake_time)
        tries = []

        def refuse():
            tries.append(clock[0])
            msg = "Origin restarting"
            raise ConnectionRefusedError(msg)

        monkeypatch.setattr(source, "_connect", refuse)
        source._drop()  # the Origin goes away
        with (
            caplog.at_level("WARNING", logger="origin2sl.ftp_source"),
            pytest.raises(SourceUnavailableError, match="within 10 min"),
        ):
            source.read_bytes(LIGHT)
        warnings = [r.getMessage() for r in caplog.records]
        assert tries == [10.0 * n for n in range(61)]  # every 10 s for 10 min
        assert warnings[0].endswith(
            "connection lost (Origin restarting); trying again every 10 s "
            "for up to 10 min"
        )
        # Then one line a minute, not one per try.
        assert warnings[1:] == [
            f"still can't reach 127.0.0.1 (Origin restarting); giving up in {m} min"
            for m in range(9, 0, -1)
        ]

    def test_unreachable_is_reported_at_once(self):
        start = time.monotonic()
        with pytest.raises(SourceUnavailableError, match="can't reach"):
            FTPSource("127.0.0.1", port=free_port(), timeout=2, retry_for=60)
        assert time.monotonic() - start < 5


class TestReadOnly:
    """D9: origin2sl must never change anything on the Origin."""

    @pytest.mark.parametrize(
        "command", ["DELE x", "STOR x", "RNFR x", "MKD x", "RMD x", "SITE CHMOD 1 x"]
    )
    def test_changing_commands_are_never_sent(self, make_ftp_server, photos, command):
        server = make_ftp_server(photos.parent)
        with open_source(server) as source:
            with pytest.raises(ForbiddenCommandError):
                source._ftp.sendcmd(command)
            source.list_folder(ROOT)  # the connection is still fine
        assert server.unexpected_commands() == []


class TestParsing:
    @pytest.mark.parametrize(
        ("seconds", "expected"),
        [(600, "10 min"), (120, "2 min"), (45, "45 s"), (10, "10 s"), (0.3, "0.3 s")],
    )
    def test_durations_read_well(self, seconds, expected):
        # Short waits (only in tests) show a decimal, not "0 s".
        assert _duration(seconds) == expected

    @pytest.mark.parametrize(
        ("url", "expected"),
        [
            ("ftp://origin.local", ("origin.local", 21, "/Astrophotography")),
            ("ftp://origin.local/", ("origin.local", 21, "/Astrophotography")),
            (
                "FTP://127.0.0.1:2121/Astrophotography/A_B",
                ("127.0.0.1", 2121, "/Astrophotography/A_B"),
            ),
            (
                "ftp://origin.local/Astrophotography/Stephan's%20Quintet/",
                ("origin.local", 21, "/Astrophotography/Stephan's Quintet"),
            ),
        ],
    )
    def test_urls(self, url, expected):
        assert parse_ftp_url(url) == expected

    @pytest.mark.parametrize(
        "url",
        ["http://origin.local", "origin.local", "ftp://", "ftp://me:pw@origin.local"],
    )
    def test_bad_urls(self, url):
        with pytest.raises(ValueError):  # noqa: PT011
            parse_ftp_url(url)

    @pytest.mark.parametrize(
        ("line", "expected"),
        [
            (
                "-rw-rw-r--    1 1000     1001     16819200 Jun 17 01:39 "
                "Light0001.fits",
                ("-", "Light0001.fits", 16819200),
            ),
            (
                "drwxrwsr-x    2 1000     1001         4096 Oct 16  2024 Collimation",
                ("d", "Collimation", 4096),
            ),
            (
                "drwxr-xr-x    2 1000     1001         4096 Oct 16  2024 "
                "Stephan's Quintet",
                ("d", "Stephan's Quintet", 4096),
            ),
            ("lrwxrwxrwx    1 0 0 7 Oct 16  2024 link -> target", None),
            ("total 12", None),
            ("drwxr-xr-x    2 1000     1001         4096 Oct 16  2024 ..", None),
        ],
    )
    def test_list_lines(self, line, expected):
        assert parse_list_line(line) == expected

    def test_mdtm(self):
        assert parse_mdtm("213 20260617013929") == 1781660369
        assert parse_mdtm("213 20260617013929.5") == 1781660369.5


class TestConvertingOverFTP:
    def processor(self, job):
        return f"{job.light.name}\n"

    def run(self, source, output, record_path, **options):
        with ConversionRecord(record_path, "test") as record:
            return convert_tree(
                source,
                output,
                self.processor,
                record=record,
                since=date(2026, 1, 1),
                **options,
            )

    def test_saves_the_raw_files_it_downloads(self, serve, photos, tmp_path):
        # --save-raw (D14): what the run downloads is saved in the Origin's layout,
        # and still only list and download commands are sent (the fixture checks).
        record = tmp_path / "record.sqlite"
        raw = tmp_path / "raw"
        recorded = time.time() - 30 * 86400  # files from a month ago
        for path in (photos / SESSION).iterdir():
            os.utime(path, (recorded, recorded))
        with open_source(serve()) as source:
            report = self.run(source, tmp_path / "stars", record, save_raw_to=raw)
        assert len(report.converted) == 6
        saved = sorted(p.relative_to(raw).as_posix() for p in raw.rglob("*.*"))
        lights = sorted(p.relative_to(photos).as_posix() for p in photos.rglob("L*"))
        assert set(lights) <= set(saved)
        assert f"{SESSION}/info.json" in saved
        for name in saved:
            assert (raw / name).read_bytes() == (photos / name).read_bytes()
            if name.startswith(f"{SESSION}/"):
                # The Origin's file time, info.json too (MDTM is to the second).
                origin_time = (photos / name).stat().st_mtime
                assert abs((raw / name).stat().st_mtime - origin_time) < 1, name
        # The saved copy converts nothing a second time (D11).
        again = self.run(LocalSource(raw), tmp_path / "stars2", record)
        assert again.converted == []

    def test_converts_once_and_a_filezilla_copy_is_recognized(
        self, serve, photos, tmp_path
    ):
        record = tmp_path / "record.sqlite"
        output = tmp_path / "stars"
        with open_source(serve()) as source:
            first = self.run(source, output, record)
            assert len(first.converted) == 6
            assert first.ok
            assert (output / SESSION / "Light0001.star").read_text() == (
                "Light0001.fits\n"
            )
            second = self.run(source, output, record)
            assert second.converted == []
        # The same files copied by FileZilla: already converted (D11).
        copied = self.run(LocalSource(photos), tmp_path / "stars2", record)
        assert copied.converted == []

    @pytest.mark.parametrize(
        "written", ["all but the last pixel byte", "header only", "nothing"]
    )
    def test_a_light_still_being_written_is_left_for_the_next_run(
        self, serve, photos, tmp_path, written
    ):
        # A recording Origin writes each light in place over a few seconds, so
        # a download can catch it part-written: on a live session, 2 of 33
        # lights were read short, one by only 5,120 bytes (docs/origin-data.md).
        record = tmp_path / "record.sqlite"
        output = tmp_path / "stars"
        whole = (photos / LIGHT).read_bytes()
        keep = {
            "all but the last pixel byte": PIXELS_END - 1,
            "header only": 2880,
            "nothing": 0,
        }
        (photos / LIGHT).write_bytes(whole[: keep[written]])
        with open_source(serve()) as source:
            first = self.run(source, output, record)
            assert first.incomplete == [LIGHT]
            assert first.ok  # not a failure: it is tried again
            assert not (output / LIGHT.with_suffix(".star")).exists()
            with ConversionRecord(record, "test") as opened:
                assert opened.lookup(f"Origin678C-test/{LIGHT}") is None
            (photos / LIGHT).write_bytes(whole)  # the Origin finishes writing it
            second = self.run(source, output, record)
        assert second.converted == [LIGHT]
        assert (output / LIGHT.with_suffix(".star")).read_text() == f"{LIGHT.name}\n"

    @pytest.mark.filterwarnings("ignore:File may have been truncated")
    def test_a_light_missing_only_padding_is_converted(self, serve, photos, tmp_path):
        # FITS pads its last 2880-byte block after the final pixel. A file cut in
        # that padding has every pixel, so it converts (astropy only warns).
        whole = (photos / LIGHT).read_bytes()
        assert len(whole) > PIXELS_END
        (photos / LIGHT).write_bytes(whole[:PIXELS_END])
        with open_source(serve()) as source:
            report = self.run(source, tmp_path / "stars", tmp_path / "r.sqlite")
        assert report.incomplete == []
        assert LIGHT in report.converted

    def test_lost_contact_records_nothing_more(self, serve, tmp_path, monkeypatch):
        # Light0002 of the first session can never be downloaded.
        server = serve(faults=Faults(fail_after_bytes=0, files=LIGHT.name, times=999))
        record = tmp_path / "record.sqlite"
        with (
            open_source(server, retry_for=0.3) as source,
            pytest.raises(SourceUnavailableError),
        ):
            self.run(source, tmp_path / "stars", record)
        with ConversionRecord(record, "test") as opened:
            assert opened.count() == 1
            assert opened.lookup(f"Origin678C-test/{SESSION}/Light0001.fits")
        # Back in reach: the next run carries on where it stopped.
        with open_source(serve()) as source:
            report = self.run(source, tmp_path / "stars", record)
        assert len(report.converted) == 5


def test_module_defaults_suit_a_restarting_origin():
    # A switched-off Origin has taken from 75 s to more than 3 minutes to
    # serve files again (docs/ftp-test-server.md).
    assert ftp_source.RETRY_FOR >= 300
    assert ftp_source.TIMEOUT <= 60
