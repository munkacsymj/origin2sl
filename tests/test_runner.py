import logging
import os
import sqlite3
from datetime import date
from pathlib import PurePosixPath

import numpy as np
import pytest
from conftest import SKY, make_session, write_fits

from origin2sl import runner
from origin2sl.record import (
    RECORD_ENV,
    RECORD_NAME,
    ConversionRecord,
    default_record_path,
    resolve_record_path,
)
from origin2sl.runner import convert_tree, write_atomically
from origin2sl.sources import LocalSource

A = "night/Target_20-43-40"
B = "night/Target_21-40-36"


class Processor:
    """A stand-in for photometry: records each job and writes a summary."""

    def __init__(self, fail_on=()):
        self.jobs = []
        self.fail_on = set(fail_on)

    def __call__(self, job):
        if job.light.name in self.fail_on:
            msg = "no stars found"
            raise RuntimeError(msg)
        self.jobs.append(job)
        return f"{job.light.name} ceiling={job.frame.ceiling}\n"


def run(image_root, output, processor=None, **kwargs):
    processor = processor or Processor()
    report = convert_tree(LocalSource(image_root), output, processor, **kwargs)
    return report, processor


@pytest.fixture
def output(tmp_path):
    return tmp_path / "stars"


@pytest.fixture(autouse=True)
def record_path(tmp_path, monkeypatch):
    """Keep the per-user conversion record inside the test's tmp folder."""
    path = tmp_path / "userdata" / RECORD_NAME
    monkeypatch.setenv(RECORD_ENV, str(path))
    return path


KEY_A1 = "Origin678C-test/Target_20-43-40/Light0001.fits"


def converted_names(report):
    return sorted(str(p) for p in report.converted)


class TestConvertTree:
    def test_converts_every_light_into_a_mirrored_tree(self, image_root, output):
        report, _ = run(image_root, output)
        assert report.ok
        assert len(report.converted) == 6
        for folder in (A, B):
            for n in (1, 2, 3):
                star = output / folder / f"Light{n:04d}.star"
                assert star.read_text().startswith(f"Light{n:04d}.fits ceiling=")
        assert not list(output.rglob("*.partial"))

    def test_each_folder_uses_its_own_dark(self, image_root, output):
        # Folder A's hot pixel is at (2, 3), B's at (5, 7). With the right
        # dark each calibrates to exactly SKY; with the other folder's dark
        # one pixel would be off by hundreds of ADU.
        _, processor = run(image_root, output)
        for job in processor.jobs:
            np.testing.assert_allclose(job.frame.data, SKY)

    def test_record_traces_each_frame(self, image_root, output, record_path):
        run(image_root, output)
        assert not (output / RECORD_NAME).exists()  # per user, not per output
        with ConversionRecord(record_path, "test") as record:
            row = record.lookup(KEY_A1)
        assert row["camera"] == "Origin678C-test"
        assert row["light"] == f"{A}/Light0001.fits"
        assert row["dark"] == f"{A}/dark0003.fits"
        assert row["flat"] == f"{A}/flat.fits"
        assert row["bias"] == f"{A}/bias0003.fits"
        assert len(row["dark_sha256"]) == 64
        assert row["output"] == str(output / A / "Light0001.star")

    def test_second_run_is_a_no_op(self, image_root, output):
        run(image_root, output)
        report, processor = run(image_root, output)
        assert report.converted == []
        assert report.skipped == 6
        assert processor.jobs == []

    def test_second_run_reads_only_one_header_per_folder(
        self, image_root, output, monkeypatch
    ):
        run(image_root, output)

        def refuse(self, path):
            raise AssertionError(f"read {path}")

        heads = []
        original = LocalSource.read_head

        def counting(self, path, size):
            heads.append(path)
            return original(self, path, size)

        monkeypatch.setattr(LocalSource, "read_bytes", refuse)
        monkeypatch.setattr(LocalSource, "read_head", counting)
        report, _ = run(image_root, output)
        assert report.ok
        assert len(heads) == 2

    # The record exists to stop duplicate uploads: once converted, a light is
    # never converted again, whatever happens afterwards.

    def test_uploaded_and_deleted_star_files_are_not_made_again(
        self, image_root, output
    ):
        run(image_root, output)
        for star in output.rglob("*.star"):
            star.unlink()
        report, _ = run(image_root, output)
        assert report.converted == []
        assert report.skipped == 6
        assert list(output.rglob("*.star")) == []

    def test_new_dark_is_noted_but_not_redone(self, image_root, output):
        run(image_root, output)
        dark = image_root / A / "dark0003.fits"
        dark.unlink()
        write_fits(dark, np.full((8, 12), 5000), IMAGETYP="DARK", ISOSPEED=500)
        report, _ = run(image_root, output)
        assert report.converted == []
        notes = [w for w in report.warnings if "other calibration files" in w]
        assert len(notes) == 1
        assert notes[0].startswith(f"{A}: 3 lights")

    def test_recopied_light_is_not_redone(self, image_root, output):
        run(image_root, output)
        light = image_root / B / "Light0003.fits"
        stat = light.stat()
        os.utime(light, (stat.st_atime, stat.st_mtime + 60))
        report, _ = run(image_root, output)
        assert report.converted == []
        assert not report.warnings or all(
            "other calibration" not in w for w in report.warnings
        )

    def test_a_second_copy_elsewhere_is_not_redone(self, image_root, tmp_path):
        run(image_root, tmp_path / "out1")
        copy = tmp_path / "copy" / "deeper" / "still"
        copy.parent.mkdir(parents=True)
        image_root.joinpath("night").rename(copy)
        report, _ = run(copy.parent, tmp_path / "out2")
        assert report.converted == []
        assert report.skipped == 6

    def test_root_pointed_at_one_session_folder(self, image_root, output):
        run(image_root / A, output)
        assert (output / "Target_20-43-40" / "Light0001.star").is_file()
        report, _ = run(image_root, output)
        assert converted_names(report) == [
            f"{B}/Light0001.fits",
            f"{B}/Light0002.fits",
            f"{B}/Light0003.fits",
        ]

    def test_light_still_being_copied_is_left_for_next_run(self, image_root, output):
        light = image_root / A / "Light0003.fits"
        whole = light.read_bytes()
        light.write_bytes(whole[:-2880])
        report, _ = run(image_root, output)
        assert report.incomplete == [PurePosixPath(A) / "Light0003.fits"]
        assert not (output / A / "Light0003.star").exists()
        assert len(report.converted) == 5

        light.write_bytes(whole)
        report, _ = run(image_root, output)
        assert report.converted == [PurePosixPath(A) / "Light0003.fits"]

    def test_bad_folder_doesnt_stop_the_others(self, image_root, output):
        make_session(image_root / "night" / "NoFlat", flat=False)
        report, _ = run(image_root, output)
        assert not report.ok
        assert len(report.folder_errors) == 1
        assert "NoFlat" in report.folder_errors[0]
        assert "flat" in report.folder_errors[0]
        assert len(report.converted) == 6

    def test_mismatched_calibration_is_a_folder_error(self, image_root, output):
        flat = image_root / A / "flat.fits"
        flat.unlink()
        write_fits(flat, np.full((8, 12), 25000), IMAGETYP="FLAT", CAMERA="Other")
        report, _ = run(image_root, output)
        assert len(report.folder_errors) == 1
        assert report.folder_errors[0].startswith(A)
        assert "CAMERA" in report.folder_errors[0]
        assert {p.parent for p in report.converted} == {PurePosixPath(B)}

    def test_failed_frame_is_reported_and_retried(self, image_root, output):
        report, _ = run(image_root, output, Processor(fail_on={"Light0002.fits"}))
        assert [p.name for p, _ in report.failed] == ["Light0002.fits"] * 2
        assert "no stars found" in report.failed[0][1]
        assert len(report.converted) == 4
        assert not (output / A / "Light0002.star").exists()

        report, _ = run(image_root, output)
        assert len(report.converted) == 2

    def test_cut_short_dark_is_a_folder_error(self, image_root, output):
        dark = image_root / A / "dark0003.fits"
        dark.write_bytes(dark.read_bytes()[:3000])
        report, _ = run(image_root, output)
        assert any("dark frame is cut short" in e for e in report.folder_errors)

    def test_iso_warnings_are_logged_once_per_folder(self, image_root, output, caplog):
        with caplog.at_level(logging.WARNING, logger="origin2sl.runner"):
            report, _ = run(image_root, output)
        scaled = [w for w in report.warnings if "dark scaled from ISO 500" in w]
        assert len(scaled) == 2  # one per folder, not one per frame
        assert len([r for r in caplog.records if "dark scaled from" in r.message]) == 2

    def test_identical_masters_are_built_once(self, tmp_path, output, monkeypatch):
        root = tmp_path / "origin"
        make_session(root / "a")
        make_session(root / "b")  # same calibration files
        calls = []
        original = runner.build_masters

        def counting(**kwargs):
            calls.append(1)
            return original(**kwargs)

        monkeypatch.setattr(runner, "build_masters", counting)
        report, _ = run(root, output)
        assert len(report.converted) == 6
        assert len(calls) == 1

    def test_default_record_is_used_and_closed(self, image_root, output, record_path):
        run(image_root, output)
        assert record_path.is_file()
        with ConversionRecord(record_path, "test") as record:
            key = "Origin678C-test/Target_21-40-36/Light0003.fits"
            assert record.lookup(key) is not None

    def test_no_session_folders(self, tmp_path, output, caplog):
        (tmp_path / "empty").mkdir()
        with caplog.at_level(logging.WARNING):
            report, _ = run(tmp_path / "empty", output)
        assert report.ok
        assert report.converted == []
        assert "no session folders" in caplog.text


class TestCameras:
    def test_two_telescopes_with_the_same_folder_names_stay_apart(
        self, tmp_path, output
    ):
        # Two Origins started on the same target in the same second.
        scope1 = make_session(tmp_path / "scope1" / "T_2026-11-29_21-00-00")
        scope2 = make_session(
            tmp_path / "scope2" / "T_2026-11-29_21-00-00", camera="Origin678C-other"
        )
        today = date(2026, 11, 30)
        report, _ = run(scope1.parent, output / "1", today=today)
        assert len(report.converted) == 3
        report, _ = run(scope2.parent, output / "2", today=today)
        assert len(report.converted) == 3

    def test_unreadable_header_waits_for_next_run(self, image_root, output):
        for light in (image_root / A).glob("Light*.fits"):
            light.write_bytes(light.read_bytes()[:100])
        report, _ = run(image_root, output)
        assert len(report.incomplete) == 3
        assert {p.parent for p in report.converted} == {PurePosixPath(B)}


class TestFirstRun:
    TODAY = date(2026, 11, 30)

    @pytest.fixture
    def dated_root(self, tmp_path):
        root = tmp_path / "origin"
        for name in (
            "T_2026-08-29_20-43-40",
            "T_2026-11-26_21-00-00",
            "T_2026-11-27_21-00-00",
            "T_2026-11-29_21-00-00",
        ):
            make_session(root / name, lights=1)
        return root

    def converted_folders(self, report):
        return sorted(p.parent.name for p in report.converted)

    def test_first_run_converts_only_recent_sessions(self, dated_root, output):
        report, _ = run(dated_root, output, today=self.TODAY)
        assert report.since == date(2026, 11, 27)
        assert self.converted_folders(report) == [
            "T_2026-11-27_21-00-00",
            "T_2026-11-29_21-00-00",
        ]
        assert [p.name for p in report.too_old] == [
            "T_2026-08-29_20-43-40",
            "T_2026-11-26_21-00-00",
        ]
        assert any("first run" in w and "--since" in w for w in report.warnings)

    def test_since_converts_older_sessions(self, dated_root, output):
        report, _ = run(dated_root, output, today=self.TODAY, since=date(2026, 1, 1))
        assert len(report.converted) == 4
        assert not any("first run" in w for w in report.warnings)

    def test_later_runs_have_no_cutoff(self, dated_root, output):
        run(dated_root, output, today=self.TODAY)
        report, _ = run(dated_root, output, today=self.TODAY)
        assert report.since is None
        assert self.converted_folders(report) == [
            "T_2026-08-29_20-43-40",
            "T_2026-11-26_21-00-00",
        ]


class TestWriteAtomically:
    def test_writes_and_leaves_no_partial(self, tmp_path):
        path = tmp_path / "deep" / "x.star"
        write_atomically(path, "hello\n")
        assert path.read_text() == "hello\n"
        assert list(tmp_path.rglob("*.partial")) == []

    def test_overwrites_a_leftover_partial(self, tmp_path):
        path = tmp_path / "x.star"
        (tmp_path / "x.star.partial").write_text("half")
        write_atomically(path, "whole\n")
        assert path.read_text() == "whole\n"
        assert not (tmp_path / "x.star.partial").exists()


class TestConversionRecord:
    def test_refuses_an_unknown_format(self, tmp_path):
        path = tmp_path / RECORD_NAME
        ConversionRecord(path, "test").close()
        with sqlite3.connect(path) as db:
            db.execute("UPDATE meta SET value = '99' WHERE key = 'schema_version'")
        with pytest.raises(ValueError, match="format 99"):
            ConversionRecord(path, "test")

    def test_upgrades_a_format_1_record(self, tmp_path):
        # A format 1 record: no outcome column; every row a converted light.
        path = tmp_path / RECORD_NAME
        ConversionRecord(path, "test").close()
        with sqlite3.connect(path) as db:
            db.executescript(
                "ALTER TABLE frames DROP COLUMN outcome;"
                "ALTER TABLE frames DROP COLUMN reason;"
                "UPDATE meta SET value = '1' WHERE key = 'schema_version';"
                "INSERT INTO frames VALUES ('c/f/L1.fits', 'c', 'f/L1.fits', 1, 0,"
                " 'd', 1, 0, 'x', 'f', 1, 0, 'y', NULL, NULL, NULL, NULL,"
                " 'out.star', '2026-12-01', '0.0.1');"
            )
        with ConversionRecord(path, "test") as record:
            row = record.lookup("c/f/L1.fits")
            assert row["outcome"] == "converted"
            assert row["reason"] is None
            assert record.count("converted") == 1
        with sqlite3.connect(path) as db:
            version = db.execute("SELECT value FROM meta").fetchone()[0]
        assert version == "2"

    def test_a_frame_is_recorded_only_once(self, tmp_path):
        from origin2sl.record import CalibrationSet
        from origin2sl.sources import FileInfo

        info = FileInfo(PurePosixPath("f/Light1.fits"), 1, 0.0)
        calibration = CalibrationSet(info, info, None, {"dark": "x", "flat": "y"})
        with ConversionRecord(tmp_path / RECORD_NAME, "test") as record:
            record.mark_done("c/f/Light1.fits", "c", info, calibration, "out.star")
            with pytest.raises(sqlite3.IntegrityError):
                record.mark_done("c/f/Light1.fits", "c", info, calibration, "o.star")


class TestRecordPath:
    def test_explicit_beats_environment(self, tmp_path, monkeypatch):
        monkeypatch.setenv(RECORD_ENV, str(tmp_path / "env.sqlite"))
        chosen = tmp_path / "chosen.sqlite"
        assert resolve_record_path(chosen) == chosen
        assert resolve_record_path() == tmp_path / "env.sqlite"

    def test_default_without_either(self, monkeypatch):
        monkeypatch.delenv(RECORD_ENV)
        assert resolve_record_path() == default_record_path()

    def test_linux_uses_xdg_data_home(self, monkeypatch, tmp_path):
        monkeypatch.setattr("sys.platform", "linux")
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
        assert default_record_path() == tmp_path / "origin2sl" / RECORD_NAME

    def test_windows_uses_localappdata(self, monkeypatch, tmp_path):
        monkeypatch.setattr("sys.platform", "win32")
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        assert default_record_path() == tmp_path / "origin2sl" / RECORD_NAME


class TestDryRun:
    def test_lists_and_touches_nothing(self, image_root, output, monkeypatch):
        def refuse(self, path):
            raise AssertionError(f"read {path}")

        monkeypatch.setattr(LocalSource, "read_bytes", refuse)
        with ConversionRecord(":memory:", "test") as record:
            report, processor = run(image_root, output, record=record, dry_run=True)
            assert record.is_empty()
        assert len(report.would_convert) == 6
        assert report.converted == []
        assert processor.jobs == []
        assert not output.exists()

    def test_leaves_out_what_was_converted(self, image_root, output):
        run(image_root, output)
        report, _ = run(image_root, output, dry_run=True)
        assert report.would_convert == []
        assert report.skipped == 6


class TestSessionInfo:
    def test_jobs_carry_the_folders_info_json(self, image_root, output):
        (image_root / A / "info.json").write_text(
            '{"StackedInfo": {"dateTime": "2026-08-29T20:43:40-0400",'
            ' "gps": {"latitude": 42.8, "longitude": -73.9}}}'
        )
        _, processor = run(image_root, output)
        by_folder = {str(job.folder.path): job.session for job in processor.jobs}
        assert by_folder[A].utc_offset_hours == -4.0
        assert by_folder[A].latitude == 42.8
        assert by_folder[B].utc_offset_hours is None  # its info.json is "{}"

    def test_missing_info_json(self, image_root, output):
        (image_root / A / "info.json").unlink()
        report, processor = run(image_root, output)
        assert report.ok
        assert processor.jobs[0].session == runner.SessionInfo()


def test_a_skipped_frame_is_logged_without_a_traceback(image_root, output, caplog):
    def processor(job):
        msg = "too few stars"
        raise runner.FrameSkippedError(msg)

    report, _ = run(image_root, output, processor)
    assert len(report.failed) == 6
    assert report.failed[0][1] == "too few stars"
    assert all(record.exc_info is None for record in caplog.records)
    assert "not converted: too few stars" in caplog.text


class TestUnusable:
    """A light photometry finds unusable is recorded, and not tried again."""

    @staticmethod
    def clouded(names):
        def processor(job):
            if job.light.name in names:
                msg = "TooFewStarsError: only 3 stars"
                raise runner.FrameUnusableError(msg)
            return "stars\n"

        return processor

    def test_is_recorded_with_its_reason(self, image_root, output, record_path):
        report, _ = run(image_root, output, self.clouded({"Light0001.fits"}))
        assert report.ok  # clouds are not a failure
        assert len(report.converted) == 4
        assert [str(path) for path, _ in report.unusable] == [
            f"{A}/Light0001.fits",
            f"{B}/Light0001.fits",
        ]
        assert not (output / A / "Light0001.star").exists()
        with ConversionRecord(record_path, "test") as record:
            row = record.lookup(KEY_A1)
            assert row["outcome"] == "unusable"
            assert row["reason"] == "TooFewStarsError: only 3 stars"
            assert row["output"] == ""
            assert len(row["dark_sha256"]) == 64
            assert record.count("converted") == 4
            assert record.count("unusable") == 2

    def test_is_not_tried_again(self, image_root, output):
        run(image_root, output, self.clouded({"Light0001.fits"}))
        report, processor = run(image_root, output)
        assert processor.jobs == []
        assert report.skipped == 4
        assert report.skipped_unusable == 2

    def test_a_retryable_failure_is_not_recorded(self, image_root, output):
        def offline(job):
            msg = "no network"
            raise runner.FrameSkippedError(msg)

        report, _ = run(image_root, output, offline)
        assert not report.ok
        assert report.unusable == []
        report, processor = run(image_root, output)
        assert len(processor.jobs) == 6

    def test_new_calibration_note_counts_only_converted_lights(
        self, image_root, output, caplog
    ):
        run(image_root, output, self.clouded({"Light0001.fits"}))
        dark = image_root / A / "dark0003.fits"
        os.utime(dark, (1e9, 1e9))
        run(image_root, output)
        assert "2 lights were converted with other calibration files" in caplog.text
