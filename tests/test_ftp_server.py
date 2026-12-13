"""Tests of the local FTP server that stands in for the Origin's (milestone 6)."""

import ftplib
import io
import socket
import time

import pytest

from origin2sl.devtools.ftp_server import (
    ORIGIN_LACKS,
    READ_ONLY_COMMANDS,
    Faults,
    OriginFTPServer,
)

A = "Astrophotography/Target_2026-08-29_20-43-40"


def connect(server):
    ftp = ftplib.FTP()
    ftp.connect(server.host, server.port, timeout=10)
    ftp.login()  # anonymous
    ftp.voidcmd("TYPE I")
    return ftp


def download(ftp, path, rest=None):
    buffer = io.BytesIO()
    ftp.retrbinary(f"RETR {path}", buffer.write, rest=rest)
    return buffer.getvalue()


class TestServing:
    def test_anonymous_login_and_listing(self, ftp_server):
        ftp = connect(ftp_server)
        assert ftp.nlst() == ["Astrophotography", "Calibration"]
        names = sorted(ftp.nlst(A))
        assert names == [
            "Light0001.fits",
            "Light0002.fits",
            "Light0003.fits",
            "bias0003.fits",
            "dark0003.fits",
            "flat.fits",
            "info.json",
        ]
        ftp.quit()

    def test_list_is_unix_style(self, ftp_server):
        ftp = connect(ftp_server)
        lines = []
        ftp.retrlines(f"LIST {A}", lines.append)
        ftp.quit()
        light = next(line for line in lines if line.endswith("Light0001.fits"))
        assert light.startswith("-r")
        assert len(light.split(None, 8)) == 9  # mode links owner group size date name

    def test_lacks_what_the_origin_lacks(self, ftp_server):
        ftp = connect(ftp_server)
        features = ftp.sendcmd("FEAT")
        for cmd in ("SIZE", "MDTM", "REST"):
            assert cmd in features
        for cmd in sorted(ORIGIN_LACKS):
            assert cmd not in features
            with pytest.raises(ftplib.error_perm, match=r"^500"):
                ftp.sendcmd(f"{cmd} {A}")
        ftp.quit()

    def test_sizes_and_times_match_the_files(self, ftp_server, origin_ftp_root):
        local = origin_ftp_root / A / "Light0001.fits"
        ftp = connect(ftp_server)
        assert ftp.size(f"{A}/Light0001.fits") == local.stat().st_size
        reply = ftp.sendcmd(f"MDTM {A}/Light0001.fits")
        # UTC, as on the Origin
        expected = time.strftime("%Y%m%d%H%M%S", time.gmtime(local.stat().st_mtime))
        assert reply == f"213 {expected}"
        ftp.quit()

    def test_download_is_byte_for_byte(self, ftp_server, origin_ftp_root):
        ftp = connect(ftp_server)
        data = download(ftp, f"{A}/dark0003.fits")
        assert data == (origin_ftp_root / A / "dark0003.fits").read_bytes()
        ftp.quit()

    def test_root_must_be_a_folder(self, tmp_path):
        with pytest.raises(NotADirectoryError):
            OriginFTPServer(tmp_path / "missing")

    def test_stop_closes_the_port(self, image_root):
        server = OriginFTPServer(image_root).start()
        host, port = server.host, server.port
        server.stop()
        # Windows may time out rather than refuse.
        with pytest.raises((ConnectionRefusedError, TimeoutError)):
            socket.create_connection((host, port), 1).close()

    def test_two_servers_run_side_by_side(self, make_ftp_server, origin_ftp_root):
        # A test may start a second server while the first is running (the
        # Origin "coming back"). Sharing one pyftpdlib I/O loop, the first
        # server's thread closed the second's new socket on Linux.
        first = make_ftp_server(origin_ftp_root)
        second = make_ftp_server(origin_ftp_root)
        for server in (first, second):
            ftp = connect(server)
            assert ftp.nlst() == ["Astrophotography", "Calibration"]
            ftp.quit()

    def test_stopping_one_server_leaves_another_running(
        self, make_ftp_server, origin_ftp_root
    ):
        first = make_ftp_server(origin_ftp_root)
        second = make_ftp_server(origin_ftp_root)
        first.stop()
        ftp = connect(second)
        assert ftp.nlst() == ["Astrophotography", "Calibration"]
        ftp.quit()

    def test_url(self, ftp_server):
        assert ftp_server.url == f"ftp://127.0.0.1:{ftp_server.port}/"


class TestReadOnly:
    """D9: origin2sl must never change anything on the Origin."""

    def test_a_read_only_session_sends_only_read_only_commands(self, ftp_server):
        ftp = connect(ftp_server)
        ftp.nlst()
        ftp.retrlines(f"LIST {A}", lambda line: None)
        ftp.voidcmd("TYPE I")  # listings switch to ASCII; SIZE needs binary
        ftp.size(f"{A}/flat.fits")
        download(ftp, f"{A}/flat.fits")
        ftp.quit()
        assert ftp_server.unexpected_commands() == []
        assert {cmd for cmd, _ in ftp_server.commands} <= READ_ONLY_COMMANDS

    @pytest.mark.parametrize(
        "command",
        [
            f"DELE {A}/Light0001.fits",
            f"RMD {A}",
            "MKD newfolder",
            f"RNFR {A}/Light0001.fits",
            f"SITE CHMOD 777 {A}/Light0001.fits",
        ],
    )
    def test_changes_are_refused_and_flagged(
        self, ftp_server, origin_ftp_root, command
    ):
        before = sorted(p.name for p in (origin_ftp_root / A).iterdir())
        ftp = connect(ftp_server)
        with pytest.raises(ftplib.error_perm):
            ftp.sendcmd(command)
        ftp.quit()
        assert sorted(p.name for p in (origin_ftp_root / A).iterdir()) == before
        assert [cmd for cmd, _ in ftp_server.unexpected_commands()] == [
            command.split()[0]
        ]

    def test_uploads_are_refused(self, ftp_server, origin_ftp_root):
        ftp = connect(ftp_server)
        with pytest.raises(ftplib.error_perm):
            ftp.storbinary(f"STOR {A}/new.fits", io.BytesIO(b"x" * 100))
        ftp.quit()
        assert not (origin_ftp_root / A / "new.fits").exists()
        assert ("STOR", f"{A}/new.fits") in ftp_server.unexpected_commands()


class TestFaults:
    def test_dropout_then_resume_with_rest(self, make_ftp_server, origin_ftp_root):
        server = make_ftp_server(
            origin_ftp_root,
            faults=Faults(fail_after_bytes=3000, files="Light0002.fits"),
        )
        whole = (origin_ftp_root / A / "Light0002.fits").read_bytes()
        assert len(whole) > 3000

        ftp = connect(server)
        partial = io.BytesIO()
        with pytest.raises((ftplib.Error, OSError, EOFError)):
            ftp.retrbinary(f"RETR {A}/Light0002.fits", partial.write)
        got = partial.getvalue()
        assert 0 < len(got) <= 3000
        assert got == whole[: len(got)]
        ftp.close()

        # A new connection resumes where the first stopped.
        ftp = connect(server)
        rest = download(ftp, f"{A}/Light0002.fits", rest=len(got))
        ftp.quit()
        assert got + rest == whole

    def test_only_matching_files_fail(self, make_ftp_server, origin_ftp_root):
        server = make_ftp_server(
            origin_ftp_root, faults=Faults(fail_after_bytes=10, files="Light0002.fits")
        )
        ftp = connect(server)
        assert (
            download(ftp, f"{A}/Light0001.fits")
            == (origin_ftp_root / A / "Light0001.fits").read_bytes()
        )
        ftp.quit()

    def test_fails_the_given_number_of_times(self, make_ftp_server, origin_ftp_root):
        server = make_ftp_server(
            origin_ftp_root, faults=Faults(fail_after_bytes=1, files="*.json", times=2)
        )
        outcomes = []
        for _ in range(3):
            ftp = connect(server)
            try:
                download(ftp, f"{A}/info.json")
                outcomes.append("ok")
            except (ftplib.Error, OSError, EOFError):
                outcomes.append("failed")
            ftp.close()
        assert outcomes == ["failed", "failed", "ok"]

    def test_stall_goes_silent_like_a_switched_off_origin(
        self, make_ftp_server, origin_ftp_root
    ):
        server = make_ftp_server(
            origin_ftp_root,
            faults=Faults(
                fail_after_bytes=1000, files="Light0001.fits", stall_seconds=2
            ),
        )
        ftp = connect(server)
        ftp.timeout = 0.5  # data connections
        ftp.sock.settimeout(0.5)  # the control connection
        # A timeout, not an error reply: the client gave up while the server was
        # still silent. (Once the stall ends, the server replies with an error.)
        with pytest.raises(TimeoutError):
            download(ftp, f"{A}/Light0001.fits")
        ftp.close()
        time.sleep(2)  # the stall ends; the server answers again
        ftp = connect(server)
        assert download(ftp, f"{A}/info.json") == b"{}"
        ftp.quit()


class TestThrottle:
    def test_downloads_are_slowed(self, make_ftp_server, tmp_path):
        # pyftpdlib throttles by pausing once a second's quota is used up, so
        # the file must be several quotas long for the pause to show.
        (tmp_path / "big.bin").write_bytes(b"\0" * 150_000)
        server = make_ftp_server(tmp_path, throttle=50_000)
        ftp = connect(server)
        start = time.monotonic()
        data = download(ftp, "big.bin")
        elapsed = time.monotonic() - start
        ftp.quit()
        assert len(data) == 150_000
        assert elapsed > 0.8  # 150 kB at 50 kB/s is about 3 s
