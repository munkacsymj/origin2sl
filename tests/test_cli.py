"""The command-line program, with photometry replaced by a stand-in."""

import pytest
from click.testing import CliRunner

from origin2sl import __version__, cli
from origin2sl.config import CONFIG_ENV
from origin2sl.record import RECORD_ENV, ConversionRecord
from origin2sl.runner import FrameSkippedError, FrameUnusableError

A = "night/Target_20-43-40"


@pytest.fixture(autouse=True)
def user_files(tmp_path, monkeypatch):
    """Keep the settings file and conversion record inside the test's tmp."""
    settings = tmp_path / "settings" / "config.toml"
    record = tmp_path / "userdata" / "record.sqlite"
    monkeypatch.setenv(CONFIG_ENV, str(settings))
    monkeypatch.setenv(RECORD_ENV, str(record))
    settings.parent.mkdir()
    settings.write_text('observer = "xyz"\n')
    return settings, record


@pytest.fixture
def jobs(monkeypatch):
    """Replace bandaid with a stand-in; returns the jobs it was given."""
    seen = []

    def processor(job):
        if job.light.name == "Light0002.fits" and job.folder.name.endswith("36"):
            msg = "too few stars"
            raise FrameSkippedError(msg)
        if job.light.name == "Light0003.fits" and job.folder.name.endswith("36"):
            msg = "TooFewStarsError: clouds"
            raise FrameUnusableError(msg)
        seen.append(job)
        return f"{job.light.name}\n"

    def make(config):
        seen.append(config)
        return processor

    monkeypatch.setattr(cli, "make_processor", make)
    return seen


def invoke(*args):
    return CliRunner().invoke(cli.main, [str(arg) for arg in args])


def test_version():
    result = invoke("--version")
    assert result.exit_code == 0
    assert __version__ in result.output


def test_convert_requires_existing_root(tmp_path):
    result = invoke("convert", tmp_path / "no-such-folder", "-o", tmp_path)
    assert result.exit_code != 0
    assert "does not exist" in result.output


class TestConvert:
    def test_converts_and_reports(self, image_root, tmp_path, jobs, user_files):
        out = tmp_path / "stars"
        result = invoke("convert", image_root, "-o", out)
        assert result.exit_code == 1, result.output  # one frame failed
        config = jobs[0]
        assert config.observer == "XYZ"
        assert len(jobs) - 1 == 4
        assert (out / A / "Light0001.star").read_text() == "Light0001.fits\n"
        assert "Converted 4 lights." in result.output
        assert "1 lights were unusable" in result.output
        assert "Light0003.fits: TooFewStarsError: clouds" in result.output
        assert "1 lights couldn't be converted:" in result.output
        assert "Light0002.fits: too few stars" in result.output
        assert f"The .star files are under {out}." in result.output
        log = (out / cli.LOG_NAME).read_text()
        assert "converted (1 of 3)" in log
        assert "too few stars" in log
        with ConversionRecord(user_files[1], "test") as record:
            assert record.count() == 5
            assert record.count("unusable") == 1

    def test_second_run_converts_only_what_failed(self, image_root, tmp_path, jobs):
        out = tmp_path / "stars"
        invoke("convert", image_root, "-o", out)
        result = invoke("convert", image_root, "-o", out)
        assert "Converted 0 lights." in result.output
        assert "4 lights were converted in earlier runs." in result.output
        assert "1 lights were found unusable in earlier runs." in result.output
        assert "Light0002.fits: too few stars" in result.output
        # The log is appended to.
        assert (out / cli.LOG_NAME).read_text().count("origin2sl ") >= 2

    def test_dry_run_writes_nothing(self, image_root, tmp_path, jobs, user_files):
        out = tmp_path / "stars"
        result = invoke("convert", image_root, "-o", out, "--dry-run")
        assert result.exit_code == 0, result.output
        assert "Dry run: 6 lights would be converted." in result.output
        assert f"{A}/Light0001.fits" in result.output
        assert jobs == []
        assert not out.exists()
        assert not user_files[1].exists()

    def test_dry_run_reads_an_existing_record(self, image_root, tmp_path, jobs):
        out = tmp_path / "stars"
        invoke("convert", image_root, "-o", out)
        result = invoke("convert", image_root, "-o", out, "--dry-run")
        assert "Dry run: 1 lights would be converted." in result.output

    def test_since_leaves_older_sessions_alone(self, image_root, tmp_path, jobs):
        result = invoke(
            "convert", image_root, "-o", tmp_path / "stars", "--since", "2999-01-01"
        )
        assert result.exit_code == 0, result.output
        assert "Converted 0 lights." in result.output
        assert "2 session folders from before 2999-01-01" in result.output

    def test_bad_since_date(self, image_root, tmp_path):
        result = invoke("convert", image_root, "-o", tmp_path, "--since", "Aug 29")
        assert result.exit_code == 2
        assert "--since" in result.output

    def test_record_option_wins(self, image_root, tmp_path, jobs, user_files):
        mine = tmp_path / "elsewhere" / "mine.sqlite"
        invoke("convert", image_root, "-o", tmp_path / "stars", "--record", mine)
        assert mine.is_file()
        assert not user_files[1].exists()

    def test_record_from_settings(self, image_root, tmp_path, jobs, user_files):
        mine = tmp_path / "from-settings.sqlite"
        user_files[0].write_text(f'observer = "XYZ"\nrecord = "{mine.as_posix()}"\n')
        invoke("convert", image_root, "-o", tmp_path / "stars")
        assert mine.is_file()

    def test_log_file_option(self, image_root, tmp_path, jobs):
        log = tmp_path / "logs" / "run.log"
        result = invoke(
            "convert", image_root, "-o", tmp_path / "stars", "--log-file", log
        )
        assert f"Log: {log}" in result.output
        assert "converted (1 of 3)" in log.read_text()
        assert not (tmp_path / "stars" / cli.LOG_NAME).exists()

    def test_no_observer_code(self, image_root, tmp_path, jobs, user_files):
        user_files[0].write_text("elevation_m = 10\n")
        result = invoke("convert", image_root, "-o", tmp_path / "stars")
        assert result.exit_code == 1
        assert "no AAVSO observer code" in result.output
        assert "origin2sl init-config --observer" in result.output
        assert jobs == []

    def test_settings_mistake(self, image_root, tmp_path, jobs, user_files):
        user_files[0].write_text('obsever = "XYZ"\n')
        result = invoke("convert", image_root, "-o", tmp_path / "stars")
        assert result.exit_code == 1
        assert "unknown setting obsever" in result.output

    def test_missing_named_settings_file(self, image_root, tmp_path):
        result = invoke(
            "convert", image_root, "-o", tmp_path, "--config", tmp_path / "nope.toml"
        )
        assert result.exit_code == 1
        assert "not found" in result.output

    def test_folder_error_fails_the_run(self, image_root, tmp_path, jobs):
        (image_root / A / "flat.fits").unlink()
        result = invoke("convert", image_root, "-o", tmp_path / "stars")
        assert result.exit_code == 1
        assert "session folders couldn't be used:" in result.output
        assert "flat" in result.output


class TestInitConfig:
    def test_writes_a_template(self, tmp_path):
        where = tmp_path / "new" / "config.toml"
        result = invoke("init-config", "--observer", "abc", "--config", where)
        assert result.exit_code == 0, result.output
        assert 'observer = "ABC"' in where.read_text()
        assert f"Wrote {where}" in result.output

    def test_uses_the_usual_place(self, user_files):
        user_files[0].unlink()
        result = invoke("init-config", "--observer", "ABC")
        assert result.exit_code == 0, result.output
        assert user_files[0].is_file()

    def test_never_overwrites(self, user_files):
        result = invoke("init-config", "--observer", "ABC")
        assert result.exit_code == 1
        assert "already exists" in result.output
        assert user_files[0].read_text() == 'observer = "xyz"\n'

    def test_rejects_a_bad_code(self, tmp_path):
        result = invoke(
            "init-config", "--observer", "not a code", "--config", tmp_path / "c"
        )
        assert result.exit_code == 2
        assert "observer code" in result.output


def test_paths(image_root, tmp_path, jobs, user_files):
    result = invoke("paths")
    assert result.exit_code == 0, result.output
    assert f"Settings file:     {user_files[0]}\n" in result.output
    assert f"Conversion record: {user_files[1]} (not created yet)" in result.output
    invoke("convert", image_root, "-o", tmp_path / "stars")
    result = invoke("paths")
    assert "(4 lights converted, 1 found unusable)" in result.output


def test_tracebacks_go_to_the_log_file_only(image_root, tmp_path, monkeypatch):
    def processor(job):
        msg = "a bug"
        raise RuntimeError(msg)

    monkeypatch.setattr(cli, "make_processor", lambda config: processor)
    out = tmp_path / "stars"
    result = CliRunner().invoke(cli.main, ["convert", str(image_root), "-o", str(out)])
    assert "RuntimeError: a bug" in result.output  # in the summary
    assert "Traceback" not in result.output
    assert "Traceback" in (out / cli.LOG_NAME).read_text()


class TestConvertOverFTP:
    """ORIGIN_ROOT as an ftp:// address, against the test FTP server."""

    def url(self, server, folder=""):
        return f"ftp://{server.host}:{server.port}{folder}"

    def test_converts_from_the_origin(
        self, make_ftp_server, origin_ftp_root, tmp_path, jobs
    ):
        server = make_ftp_server(origin_ftp_root)
        out = tmp_path / "stars"
        result = invoke("convert", self.url(server), "-o", out, "--since", "2026-01-01")
        assert result.exit_code == 1, result.output  # one frame failed, as above
        assert "Converted 4 lights." in result.output
        session = "Target_2026-08-29_20-43-40"
        assert (out / session / "Light0001.star").read_text() == "Light0001.fits\n"
        log = (out / cli.LOG_NAME).read_text()
        assert f"connecting to {self.url(server)}" in log
        assert server.unexpected_commands() == []  # D9

        result = invoke("convert", self.url(server), "-o", out, "--since", "2026-01-01")
        assert "Converted 0 lights." in result.output
        assert server.unexpected_commands() == []

    def test_dry_run(self, make_ftp_server, origin_ftp_root, tmp_path, jobs):
        server = make_ftp_server(origin_ftp_root)
        out = tmp_path / "stars"
        result = invoke(
            "convert", self.url(server), "-o", out, "--since", "2026-01-01", "--dry-run"
        )
        assert result.exit_code == 0, result.output
        assert "6 lights would be converted" in result.output
        assert not out.exists()

    def test_unreachable(self, tmp_path):
        result = invoke("convert", "ftp://127.0.0.1:9", "-o", tmp_path / "stars")
        assert result.exit_code == 1
        assert "can't reach 127.0.0.1" in result.output
        assert "Traceback" not in result.output

    def test_missing_folder(self, make_ftp_server, origin_ftp_root, tmp_path):
        server = make_ftp_server(origin_ftp_root)
        result = invoke("convert", self.url(server, "/Nope"), "-o", tmp_path / "s")
        assert result.exit_code == 1
        assert "is not a folder on the FTP server" in result.output

    def test_bad_address(self, tmp_path):
        result = invoke("convert", "ftp://me:pw@origin.local", "-o", tmp_path)
        assert result.exit_code == 2
        assert "anonymous" in result.output

    def test_save_raw(self, make_ftp_server, origin_ftp_root, tmp_path, jobs):
        server = make_ftp_server(origin_ftp_root)
        out, raw = tmp_path / "stars", tmp_path / "raw"
        result = invoke(
            "convert", self.url(server), "-o", out, "--since", "2026-01-01",
            "--save-raw", raw,
        )  # fmt: skip
        assert "Converted 4 lights." in result.output
        assert f"Saved 14 raw files under {raw}." in result.output
        session = "Target_2026-08-29_20-43-40"
        assert (raw / session / "Light0001.fits").is_file()
        assert f"saving raw files under {raw}" in (out / cli.LOG_NAME).read_text()
        assert server.unexpected_commands() == []  # D9

    def test_save_raw_needs_the_origin(self, image_root, tmp_path):
        result = invoke(
            "convert", image_root, "-o", tmp_path / "s", "--save-raw", tmp_path / "r"
        )
        assert result.exit_code == 2
        assert "--save-raw only works when converting from the Origin" in (
            result.output
        )
        assert not (tmp_path / "r").exists()

    def test_save_raw_failure_stops_the_run(
        self, make_ftp_server, origin_ftp_root, tmp_path, jobs
    ):
        server = make_ftp_server(origin_ftp_root)
        raw = tmp_path / "raw"
        raw.mkdir()
        # A file stands where the first session's folder should be saved.
        (raw / "Target_2026-08-29_20-43-40").write_text("in the way")
        result = invoke(
            "convert", self.url(server), "-o", tmp_path / "stars",
            "--since", "2026-01-01", "--save-raw", raw,
        )  # fmt: skip
        assert result.exit_code == 1
        assert "couldn't save" in result.output
        assert "run the same command again" in result.output
        assert "Traceback" not in result.output

    def test_lost_contact_stops_the_run_cleanly(
        self, make_ftp_server, origin_ftp_root, tmp_path, jobs, monkeypatch, user_files
    ):
        from origin2sl import ftp_source
        from origin2sl.devtools.ftp_server import Faults

        monkeypatch.setattr(ftp_source, "RETRY_FOR", 0.3)
        monkeypatch.setattr(ftp_source, "RETRY_DELAY", 0.1)
        server = make_ftp_server(
            origin_ftp_root,
            faults=Faults(fail_after_bytes=0, files="Light0002.fits", times=999),
        )
        out = tmp_path / "stars"
        result = invoke("convert", self.url(server), "-o", out, "--since", "2026-01-01")
        assert result.exit_code == 1
        assert "lost contact with 127.0.0.1" in result.output
        assert "run the same command again" in result.output
        with ConversionRecord(user_files[1], "test") as record:
            assert record.count() == 1  # only Light0001 of the first session
