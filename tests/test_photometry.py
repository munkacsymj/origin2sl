"""BandaidProcessor, with bandaid's batch prep and photometry replaced by fakes.

The real thing needs the network (Gaia, model weights); it is run by hand on
the sample tree (milestone 9 makes that an opt-in test).
"""

import json
from pathlib import PurePosixPath
from types import SimpleNamespace

import numpy as np
import pytest
from astropy.io import fits
from bandaid import scripts
from bandaid.exceptions import (
    BatchPrepError,
    CatalogTruncationError,
    ClockChangeError,
    FrameMetadataError,
    GaiaQueryError,
    NoUsableStarsError,
    PSFFitError,
    StarListValidationError,
    TooFewStarsError,
    WCSPointingError,
    WCSSolveError,
)

from origin2sl import photometry
from origin2sl.config import UserConfig
from origin2sl.metadata import MetadataError, SessionInfo
from origin2sl.photometry import (
    PREP_ATTEMPTS,
    BandaidProcessor,
    PhotometryError,
    starlist_text,
)
from origin2sl.runner import FrameSkippedError, FrameUnusableError


def make_job(folder="night/A", light="Light0001.fits", ceiling=62976, **header):
    values = {
        "DATE-OBS": "2026-08-29T20:43:43",
        "TIMEZONE": "-0400",
        "LATITUDE": 42.8,
        "LONGITUD": -73.9,
        **header,
    }
    return SimpleNamespace(
        folder=SimpleNamespace(path=PurePosixPath(folder)),
        light=SimpleNamespace(name=light),
        header=fits.Header(values),
        frame=SimpleNamespace(data=np.zeros((4, 4)), ceiling=ceiling),
        session=SessionInfo(),
    )


class FakeBandaid:
    """Records bandaid calls; `prep_errors` are raised by successive preps."""

    def __init__(self, monkeypatch, prep_errors=(), skip=None):
        self.preps = []
        self.frames = []
        self.prep_errors = list(prep_errors)
        self.skip = skip
        monkeypatch.setattr(scripts, "prepare_batch", self.prepare_batch)
        monkeypatch.setattr(scripts, "process_frame", self.process_frame)
        monkeypatch.setattr(photometry, "starlist_text", lambda by_filter: "STARS\n")

    def prepare_batch(self, files, *, cnn, config, frame, user_specific_metadata):
        self.preps.append((files, dict(user_specific_metadata)))
        if self.prep_errors:
            raise self.prep_errors.pop(0)
        return SimpleNamespace(name=files[0])

    def process_frame(self, file, prep, *, user_specific_metadata, frame, label):
        self.frames.append((label, prep.name, dict(user_specific_metadata)))
        if self.skip is not None:
            return SimpleNamespace(
                ok=False, reason_type=type(self.skip).__name__, error=self.skip
            )
        return SimpleNamespace(ok=True, by_filter={})


@pytest.fixture
def processor():
    return BandaidProcessor(
        UserConfig(observer="XYZ", elevation_m=312.0),
        cnn=object(),
        photometry_config=object(),
    )


def test_passes_metadata_and_the_frames_own_ceiling(monkeypatch, processor):
    fake = FakeBandaid(monkeypatch)
    assert processor(make_job(ceiling=62976)) == "STARS\n"
    label, _, values = fake.frames[0]
    assert label == "night/A/Light0001.fits"
    assert values["largest_usable_adu_value"] == 62976
    assert values["observer"] == "XYZ"
    assert values["site_elev"] == 312.0
    assert values["time_zone"] == -4.0
    # bandaid's completeness check at prep time sees the same values.
    assert fake.preps[0][1] == values


def test_prepares_once_per_folder(monkeypatch, processor):
    fake = FakeBandaid(monkeypatch)
    processor(make_job("night/A", "Light0001.fits"))
    processor(make_job("night/A", "Light0002.fits", ceiling=60000))
    processor(make_job("night/B", "Light0001.fits"))
    assert [files for files, _ in fake.preps] == [
        ["night/A/Light0001.fits"],
        ["night/B/Light0001.fits"],
    ]
    # Each frame still carries its own ceiling.
    assert [values["largest_usable_adu_value"] for *_, values in fake.frames] == [
        62976,
        60000,
        62976,
    ]


def test_a_failed_prep_is_tried_again_on_the_next_frame(monkeypatch, processor):
    fake = FakeBandaid(monkeypatch, prep_errors=[BatchPrepError("too few stars")])
    with pytest.raises(PhotometryError, match="too few stars"):
        processor(make_job(light="Light0001.fits"))
    processor(make_job(light="Light0002.fits"))
    assert len(fake.preps) == 2
    assert fake.frames[0][1] == "night/A/Light0002.fits"


def test_gives_up_on_a_folder_after_several_failed_preps(monkeypatch, processor):
    errors = [BatchPrepError("cloudy")] * (PREP_ATTEMPTS + 5)
    fake = FakeBandaid(monkeypatch, prep_errors=errors)
    for n in range(PREP_ATTEMPTS + 3):
        with pytest.raises(PhotometryError):
            processor(make_job(light=f"Light{n:04d}.fits"))
    assert len(fake.preps) == PREP_ATTEMPTS
    # A new folder starts afresh.
    with pytest.raises(PhotometryError):
        processor(make_job(folder="night/B"))
    assert len(fake.preps) == PREP_ATTEMPTS + 1


@pytest.mark.parametrize(
    "error",
    [
        GaiaQueryError("all servers failed"),
        ConnectionError("no route to host"),
        BatchPrepError("prep failed"),
    ],
)
def test_no_network_fails_the_rest_of_the_folder_at_once(monkeypatch, processor, error):
    if isinstance(error, BatchPrepError):
        error.__cause__ = GaiaQueryError("all servers failed")
    fake = FakeBandaid(monkeypatch, prep_errors=[error])
    for light in ("Light0001.fits", "Light0002.fits", "Light0003.fits"):
        with pytest.raises(PhotometryError, match="online"):
            processor(make_job(light=light))
    assert len(fake.preps) == 1


@pytest.mark.parametrize(
    "error",
    [
        TooFewStarsError("only 3 stars"),
        PSFFitError("no star image"),
        WCSSolveError("no solution"),
        WCSPointingError("far from the header pointing"),
        NoUsableStarsError("none left"),
    ],
)
def test_the_light_itself_unusable(monkeypatch, processor, error):
    FakeBandaid(monkeypatch, skip=error)
    with pytest.raises(FrameUnusableError, match=type(error).__name__):
        processor(make_job())


@pytest.mark.parametrize(
    "error",
    [
        FrameMetadataError("no DATE-OBS"),
        ClockChangeError("ambiguous local time"),
        StarListValidationError("bad starlist"),
    ],
)
def test_other_skips_are_tried_again(monkeypatch, processor, error):
    FakeBandaid(monkeypatch, skip=error)
    with pytest.raises(FrameSkippedError) as raised:
        processor(make_job())
    assert not isinstance(raised.value, FrameUnusableError)


def test_a_prep_that_fails_on_a_cloudy_frame_marks_it_unusable(monkeypatch, processor):
    error = BatchPrepError("couldn't prepare the batch")
    error.__cause__ = TooFewStarsError("only 3 stars")
    FakeBandaid(monkeypatch, prep_errors=[error])
    with pytest.raises(FrameUnusableError, match="only 3 stars"):
        processor(make_job(light="Light0001.fits"))


def test_a_prep_that_fails_otherwise_is_tried_again(monkeypatch, processor):
    errors = [CatalogTruncationError("row limit")] * PREP_ATTEMPTS
    FakeBandaid(monkeypatch, prep_errors=errors)
    for n in range(PREP_ATTEMPTS + 2):
        with pytest.raises(PhotometryError) as raised:
            processor(make_job(light=f"Light{n:04d}.fits"))
        assert not isinstance(raised.value, FrameUnusableError)


def test_no_usable_star_after_the_cuts_is_unusable(monkeypatch):
    from bandaid import writers

    monkeypatch.setattr(writers, "usable_filters", lambda by_filter: [])
    with pytest.raises(FrameUnusableError, match="no stars survived"):
        starlist_text({"TG": None})


def test_starlist_states_the_schema_version(monkeypatch):
    # The starlist schema (1.0.0 on) refuses a StarListSet without its
    # version, so every light would fail. Here the real StarListSet is used.
    from aavso_starlist_schema import SCHEMA_VERSION, StarList
    from bandaid import photometry as bandaid_photometry
    from bandaid import writers

    monkeypatch.setattr(writers, "usable_filters", lambda by_filter: ["TG"])
    monkeypatch.setattr(
        bandaid_photometry,
        "eloy_to_starlist",
        lambda table, meta, min_snr: StarList.model_construct(
            observer="XYZ", staritems=[]
        ),
    )
    table = SimpleNamespace(meta={"full_image_meta": {}})
    data = json.loads(starlist_text({"TG": table}))
    assert data["schema_version"] == SCHEMA_VERSION
    assert [item["observer"] for item in data["star_lists"]] == ["XYZ"]


def test_missing_metadata_stops_before_bandaid(monkeypatch):
    fake = FakeBandaid(monkeypatch)
    processor = BandaidProcessor(UserConfig(), cnn=object(), photometry_config=1)
    with pytest.raises(MetadataError, match="observer"):
        processor(make_job())
    assert fake.preps == []


def test_metadata_warnings_are_logged_once_per_folder(monkeypatch, caplog):
    FakeBandaid(monkeypatch)
    processor = BandaidProcessor(
        UserConfig(observer="XYZ", time_zone="Europe/London"),
        cnn=object(),
        photometry_config=object(),
    )
    processor(make_job(light="Light0001.fits"))
    processor(make_job(light="Light0002.fits"))
    warnings = [r for r in caplog.records if "time_zone" in r.getMessage()]
    assert len(warnings) == 1


def test_the_reason_leaves_out_the_file_name(monkeypatch, processor):
    error = TooFewStarsError("only 0 stars detected", file="night/A/Light0001.fits")
    FakeBandaid(monkeypatch, skip=error)
    with pytest.raises(FrameUnusableError) as raised:
        processor(make_job())
    assert str(raised.value) == "TooFewStarsError: only 0 stars detected"
