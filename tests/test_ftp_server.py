"""Tests of the local FTP server that stands in for the Origin's (milestone 6)."""

import ftplib
import io
import socket
import time

import pytest

from origin2sl.devtools.ftp_server import (
    READ_ONLY_COMMANDS,
    Faults,
    OriginFTPServer,
)

A = "night/Target_20-43-40"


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
        assert ftp.nlst() == ["night"]
        names = sorted(name for name, _ in ftp.mlsd(A))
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

    def test_sizes_and_times_match_the_files(self, ftp_server, image_root):
        local = image_root / A / "Light0001.fits"
        ftp = connect(ftp_server)
        assert ftp.size(f"{A}/Light0001.fits") == local.stat().st_size
        reply = ftp.sendcmd(f"MDTM {A}/Light0001.fits")
        expected = time.strftime("%Y%m%d%H%M%S", time.gmtime(local.stat().st_mtime))
        assert reply == f"213 {expected}"
        ftp.quit()

    def test_download_is_byte_for_byte(self, ftp_server, image_root):
        ftp = connect(ftp_server)
        data = download(ftp, f"{A}/dark0003.fits")
        assert data == (image_root / A / "dark0003.fits").read_bytes()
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

    def test_url(self, ftp_server):
        assert ftp_server.url == f"ftp://127.0.0.1:{ftp_server.port}/"


class TestReadOnly:
    """D9: origin2sl must never change anything on the Origin."""

    def test_a_read_only_session_sends_only_read_only_commands(self, ftp_server):
        ftp = connect(ftp_server)
        ftp.nlst()
        list(ftp.mlsd(A))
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
    def test_changes_are_refused_and_flagged(self, ftp_server, image_root, command):
        before = sorted(p.name for p in (image_root / A).iterdir())
        ftp = connect(ftp_server)
        with pytest.raises(ftplib.error_perm):
            ftp.sendcmd(command)
        ftp.quit()
        assert sorted(p.name for p in (image_root / A).iterdir()) == before
        assert [cmd for cmd, _ in ftp_server.unexpected_commands()] == [
            command.split()[0]
        ]

    def test_uploads_are_refused(self, ftp_server, image_root):
        ftp = connect(ftp_server)
        with pytest.raises(ftplib.error_perm):
            ftp.storbinary(f"STOR {A}/new.fits", io.BytesIO(b"x" * 100))
        ftp.quit()
        assert not (image_root / A / "new.fits").exists()
        assert ("STOR", f"{A}/new.fits") in ftp_server.unexpected_commands()


class TestFaults:
    def test_dropout_then_resume_with_rest(self, make_ftp_server, image_root):
        server = make_ftp_server(
            image_root, faults=Faults(fail_after_bytes=3000, files="Light0002.fits")
        )
        whole = (image_root / A / "Light0002.fits").read_bytes()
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

    def test_only_matching_files_fail(self, make_ftp_server, image_root):
        server = make_ftp_server(
            image_root, faults=Faults(fail_after_bytes=10, files="Light0002.fits")
        )
        ftp = connect(server)
        assert (
            download(ftp, f"{A}/Light0001.fits")
            == (image_root / A / "Light0001.fits").read_bytes()
        )
        ftp.quit()

    def test_fails_the_given_number_of_times(self, make_ftp_server, image_root):
        server = make_ftp_server(
            image_root, faults=Faults(fail_after_bytes=1, files="*.json", times=2)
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
