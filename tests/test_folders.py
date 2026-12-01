from datetime import date
from pathlib import PurePosixPath

import pytest
from conftest import make_session

from origin2sl.folders import (
    FolderError,
    find_session_folders,
    fits_is_complete,
    read_header_cards,
    session_folder,
)
from origin2sl.sources import ROOT, FileInfo, LocalSource, walk


def info(name, folder="f"):
    return FileInfo(PurePosixPath(folder) / name, 100, 0.0)


def infos(*names):
    return [info(n) for n in names]


class TestLocalSource:
    def test_lists_folders_and_files_sorted(self, image_root):
        source = LocalSource(image_root)
        folders, files = source.list_folder(ROOT)
        assert folders == [PurePosixPath("night")]
        assert files == []
        folders, _ = source.list_folder(PurePosixPath("night"))
        assert [f.name for f in folders] == ["Target_20-43-40", "Target_21-40-36"]

    def test_file_identity(self, image_root):
        source = LocalSource(image_root)
        folder = PurePosixPath("night/Target_20-43-40")
        _, files = source.list_folder(folder)
        light = next(f for f in files if f.name == "Light0001.fits")
        local = image_root / "night" / "Target_20-43-40" / "Light0001.fits"
        assert light.path == folder / "Light0001.fits"
        assert light.size == local.stat().st_size
        assert light.mtime == local.stat().st_mtime
        assert source.read_bytes(light.path) == local.read_bytes()

    def test_root_must_exist(self, tmp_path):
        with pytest.raises(NotADirectoryError):
            LocalSource(tmp_path / "missing")

    def test_walk_visits_every_folder(self, image_root):
        visited = [str(p) for p, _ in walk(LocalSource(image_root))]
        assert visited == [
            ".",
            "night",
            "night/Target_20-43-40",
            "night/Target_21-40-36",
        ]

    def test_walk_skips_a_vanished_folder(self, image_root):
        class Vanishing(LocalSource):
            def list_folder(self, folder):
                if folder.name == "Target_20-43-40":
                    raise FileNotFoundError(folder)
                return super().list_folder(folder)

        visited = [str(p) for p, _ in walk(Vanishing(image_root))]
        assert "night/Target_20-43-40" not in visited
        assert "night/Target_21-40-36" in visited


class TestSessionFolder:
    def test_no_lights_is_not_a_session(self):
        assert session_folder(PurePosixPath("f"), infos("dark1.fits")) is None

    def test_finds_each_role(self):
        folder = session_folder(
            PurePosixPath("f"),
            infos(
                "Light0002.fits",
                "Light0001.fits",
                "dark0003.fits",
                "dark0003.json",
                "flat.fits",
                "bias0003.fits",
                "info.json",
                "FinalStackedMaster.tiff",
            ),
        )
        assert [f.name for f in folder.lights] == ["Light0001.fits", "Light0002.fits"]
        assert folder.name == "f"
        assert folder.dark.name == "dark0003.fits"
        assert folder.flat.name == "flat.fits"
        assert folder.bias.name == "bias0003.fits"
        assert len(folder.calibration_files) == 3

    def test_bias_is_optional(self):
        folder = session_folder(
            PurePosixPath("f"), infos("Light01.fits", "dark09.fits", "flat.fits")
        )
        assert folder.bias is None
        assert len(folder.calibration_files) == 2

    def test_files_people_added_are_ignored(self):
        # From the 2024 folder: a hand-made dark and image2sl's outputs.
        folder = session_folder(
            PurePosixPath("f"),
            infos(
                "Light01.fits",
                "Light01.fits_cal.fits",
                "Light01_B.fits",
                "dark09.fits",
                "dark_mark.fits",
                "flat.fits",
            ),
        )
        assert [f.name for f in folder.lights] == ["Light01.fits"]
        assert folder.dark.name == "dark09.fits"

    @pytest.mark.parametrize(
        ("names", "message"),
        [
            (("Light1.fits", "flat.fits"), "one dark frame, found none"),
            (("Light1.fits", "dark1.fits"), "one flat frame, found none"),
            (
                ("Light1.fits", "dark1.fits", "dark2.fits", "flat.fits"),
                "found dark1.fits, dark2.fits",
            ),
            (
                ("Light1.fits", "dark1.fits", "flat.fits", "bias1.fits", "bias2.fits"),
                "more than one bias",
            ),
        ],
    )
    def test_loud_errors(self, names, message):
        with pytest.raises(FolderError, match=message):
            session_folder(PurePosixPath("f"), infos(*names))


class TestFindSessionFolders:
    def test_finds_nested_folders(self, image_root):
        folders, errors = find_session_folders(LocalSource(image_root))
        assert errors == []
        assert [str(f.path) for f in folders] == [
            "night/Target_20-43-40",
            "night/Target_21-40-36",
        ]

    def test_bad_folder_is_reported_and_others_kept(self, image_root):
        make_session(image_root / "night" / "Broken", flat=False)
        folders, errors = find_session_folders(LocalSource(image_root))
        assert len(folders) == 2
        assert len(errors) == 1
        assert "Broken" in str(errors[0])

    def test_root_session_folder_takes_the_root_name(self, image_root):
        source = LocalSource(image_root / "night" / "Target_20-43-40")
        folders, _ = find_session_folders(source)
        assert folders[0].path == ROOT
        assert folders[0].name == "Target_20-43-40"


class TestSessionDate:
    def test_from_folder_name(self):
        folder = session_folder(
            PurePosixPath("V426_Ophiuchi_2026-08-29_20-43-40"),
            infos("Light1.fits", "dark1.fits", "flat.fits"),
        )
        assert folder.session_date == date(2026, 8, 29)

    def test_from_light_times_without_a_dated_name(self):
        files = [
            FileInfo(PurePosixPath("f/Light1.fits"), 1, 1_000_000_000.0),
            FileInfo(PurePosixPath("f/Light2.fits"), 1, 1_100_000_000.0),
            info("dark1.fits"),
            info("flat.fits"),
        ]
        folder = session_folder(PurePosixPath("f"), files)
        assert folder.session_date == date(2001, 9, 9)


class TestReadHeaderCards:
    def test_reads_strings_and_numbers(self, image_root):
        data = (
            image_root / "night" / "Target_20-43-40" / "Light0001.fits"
        ).read_bytes()
        cards, length = read_header_cards(data[:5760])
        assert cards["CAMERA"] == "Origin678C-test"
        assert cards["NAXIS1"] == "12"
        assert length % 2880 == 0


class TestFitsIsComplete:
    @pytest.fixture
    def data(self, image_root):
        return (
            image_root / "night" / "Target_20-43-40" / "Light0001.fits"
        ).read_bytes()

    def test_whole_file(self, data):
        assert fits_is_complete(data)

    def test_cut_in_the_data(self, data):
        assert not fits_is_complete(data[: len(data) - 2880])

    def test_cut_in_the_header(self, data):
        assert not fits_is_complete(data[:1000])

    def test_empty_or_not_fits(self):
        assert not fits_is_complete(b"")
        assert not fits_is_complete(b"\x89PNG" + b"\0" * 5000)
