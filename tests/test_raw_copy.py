"""Saving raw files during a run (--save-raw, D14)."""

from pathlib import PurePosixPath

import pytest
from test_runner import A, B, Processor, run

from origin2sl.raw_copy import RawCopyError
from origin2sl.record import RECORD_ENV, RECORD_NAME

SESSION_FILES = [
    "Light0001.fits",
    "Light0002.fits",
    "Light0003.fits",
    "bias0003.fits",
    "dark0003.fits",
    "flat.fits",
    "info.json",
]


@pytest.fixture(autouse=True)
def record_path(tmp_path, monkeypatch):
    """Keep the per-user conversion record inside the test's tmp folder."""
    path = tmp_path / "userdata" / RECORD_NAME
    monkeypatch.setenv(RECORD_ENV, str(path))
    return path


@pytest.fixture
def output(tmp_path):
    return tmp_path / "stars"


@pytest.fixture
def raw(tmp_path):
    return tmp_path / "raw"


def saved_names(raw, folder):
    return sorted(p.name for p in (raw / folder).iterdir())


class TestSaving:
    def test_saves_each_session_in_the_origins_layout(self, image_root, output, raw):
        report, _ = run(image_root, output, save_raw_to=raw)
        assert len(report.converted) == 6
        for folder in (A, B):
            assert saved_names(raw, folder) == SESSION_FILES
            for name in SESSION_FILES:
                saved = (raw / folder / name).read_bytes()
                assert saved == (image_root / folder / name).read_bytes()
        assert report.raw.saved == 14
        assert report.raw.already_there == 0
        assert not list(raw.rglob("*.partial"))

    def test_saved_files_keep_their_times(self, image_root, output, raw):
        run(image_root, output, save_raw_to=raw)
        for name in ("Light0001.fits", "dark0003.fits"):
            original = (image_root / A / name).stat().st_mtime
            assert (raw / A / name).stat().st_mtime == pytest.approx(original)

    def test_the_saved_copy_is_recognized_as_converted(self, image_root, output, raw):
        # D11: the record knows a light by camera, session folder and name, so
        # converting the saved copy later makes no second starlist.
        run(image_root, output, save_raw_to=raw)
        report, _ = run(raw, output)
        assert report.converted == []
        assert report.skipped == 6

    def test_root_pointed_at_one_session_keeps_its_name(self, image_root, output, raw):
        run(image_root / A, output, save_raw_to=raw)
        assert saved_names(raw, "Target_20-43-40") == SESSION_FILES

    def test_nothing_is_saved_without_the_option(self, image_root, output, raw):
        report, _ = run(image_root, output)
        assert report.raw is None
        assert not raw.exists()

    def test_nothing_is_saved_in_a_dry_run(self, image_root, output, raw):
        report, _ = run(image_root, output, dry_run=True, save_raw_to=raw)
        assert report.raw is None
        assert not raw.exists()

    def test_only_lights_converted_in_this_run_are_saved(self, image_root, output, raw):
        # Lights converted earlier are never read again (D11), so not saved.
        run(image_root, output)
        report, _ = run(image_root, output, save_raw_to=raw)
        assert report.converted == []
        assert report.raw.saved == 0
        assert not raw.exists()


class TestIncompleteFiles:
    def test_a_cut_short_light_is_saved_with_its_conversion(
        self, image_root, output, raw
    ):
        light = image_root / A / "Light0003.fits"
        whole = light.read_bytes()
        light.write_bytes(whole[:-2880])
        report, _ = run(image_root, output, save_raw_to=raw)
        assert report.incomplete == [PurePosixPath(A) / "Light0003.fits"]
        assert not (raw / A / "Light0003.fits").exists()

        light.write_bytes(whole)
        report, _ = run(image_root, output, save_raw_to=raw)
        assert report.converted == [PurePosixPath(A) / "Light0003.fits"]
        assert (raw / A / "Light0003.fits").read_bytes() == whole
        assert report.raw.saved == 1
        assert report.raw.already_there == 4  # A's dark, flat, bias and info.json

    def test_a_cut_short_dark_saves_nothing_of_its_folder(
        self, image_root, output, raw
    ):
        dark = image_root / A / "dark0003.fits"
        dark.write_bytes(dark.read_bytes()[:3000])
        report, _ = run(image_root, output, save_raw_to=raw)
        assert any("dark frame is cut short" in e for e in report.folder_errors)
        assert not (raw / A).exists()
        assert saved_names(raw, B) == SESSION_FILES


class TestFilesAlreadyThere:
    def test_an_identical_file_counts_as_saved(self, image_root, output, raw):
        (raw / A).mkdir(parents=True)
        light = image_root / A / "Light0001.fits"
        (raw / A / "Light0001.fits").write_bytes(light.read_bytes())
        report, _ = run(image_root, output, save_raw_to=raw)
        assert report.raw.already_there == 1
        assert report.raw.saved == 13
        assert report.raw.not_saved == []

    def test_a_different_file_is_kept_and_reported(self, image_root, output, raw):
        # Such as an unfinished FileZilla copy: never overwritten, but reported so
        # the observer keeps that session on the Origin.
        (raw / A).mkdir(parents=True)
        (raw / A / "Light0002.fits").write_bytes(b"half a light")
        report, _ = run(image_root, output, save_raw_to=raw)
        assert (raw / A / "Light0002.fits").read_bytes() == b"half a light"
        assert [p for p, _ in report.raw.not_saved] == [
            PurePosixPath("Target_20-43-40/Light0002.fits")
        ]
        assert "already saved" in report.raw.not_saved[0][1]
        assert len(report.converted) == 6  # converting goes on

    def test_a_newer_info_json_replaces_the_saved_one(self, image_root, output, raw):
        # The Origin rewrites info.json while it records.
        (raw / A).mkdir(parents=True)
        (raw / A / "info.json").write_text("{}")
        (image_root / A / "info.json").write_text('{"StackedInfo": {}}')
        report, _ = run(image_root, output, save_raw_to=raw)
        assert (raw / A / "info.json").read_text() == '{"StackedInfo": {}}'
        assert report.raw.not_saved == []


class TestSaveFails:
    def test_the_run_stops_and_the_light_is_left_for_next_run(
        self, image_root, output, raw
    ):
        # Folder B's files can't be saved: a file stands where its folder goes.
        (raw / "night").mkdir(parents=True)
        blocker = raw / "night" / "Target_21-40-36"
        blocker.write_text("in the way")
        with pytest.raises(RawCopyError, match="couldn't save"):
            run(image_root, output, save_raw_to=raw)
        assert saved_names(raw, A) == SESSION_FILES
        assert not (output / B).exists()

        blocker.unlink()
        report, _ = run(image_root, output, save_raw_to=raw)
        assert {p.parent for p in report.converted} == {PurePosixPath(B)}
        assert saved_names(raw, B) == SESSION_FILES

    def test_an_unusable_light_is_saved_too(self, image_root, output, raw):
        # Saving happens before photometry: the raw file is the observer's data,
        # whatever bandaid makes of it.
        report, _ = run(
            image_root, output, Processor(fail_on={"Light0002.fits"}), save_raw_to=raw
        )
        assert len(report.failed) == 2
        assert (raw / A / "Light0002.fits").exists()
