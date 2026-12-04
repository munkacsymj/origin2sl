import json
from datetime import datetime, timedelta, timezone

import pytest

from origin2sl.config import UserConfig
from origin2sl.metadata import (
    MetadataError,
    SessionInfo,
    frame_metadata,
    parse_utc_offset,
)

#: The keywords of a 2026 sample light that matter here.
HEADER = {
    "DATE-OBS": "2026-08-29T20:43:43",
    "TIMEZONE": "-0400",
    "LATITUDE": 42.82,
    "LONGITUD": -73.88,
    "ALTITUDE": 0.0,
}

#: An info.json in the firmware 1.4.x layout.
INFO = {
    "StackedInfo": {
        "dateTime": "2026-08-29T20:43:40-0400",
        "gps": {"altitude": 0.0, "latitude": 42.82, "longitude": -73.88},
        "objectName": "V426 Ophiuchi",
        "stackedDepth": 120,
        "uuid": "444D7E4B-4DFD-4A27-AB6E-8C9FB6CB133F",
    }
}

CONFIG = UserConfig(observer="XYZ", elevation_m=250.0, source=None)


def without(mapping, *keys):
    return {k: v for k, v in mapping.items() if k not in keys}


class TestParseUtcOffset:
    @pytest.mark.parametrize(
        ("text", "hours"),
        [
            ("-0400", -4.0),
            ("+0000", 0.0),
            ("+0530", 5.5),
            ("-03:30", -3.5),
            ("+09", 9.0),
            (" -0500 ", -5.0),
        ],
    )
    def test_offsets(self, text, hours):
        assert parse_utc_offset(text) == hours

    @pytest.mark.parametrize("text", ["", "EDT", "0400", "-1500", "-4"])
    def test_not_offsets(self, text):
        assert parse_utc_offset(text) is None


class TestSessionInfo:
    def test_reads_firmware_1_4_layout(self):
        info = SessionInfo.from_json(json.dumps(INFO))
        assert info.object_name == "V426 Ophiuchi"
        assert info.start == datetime(
            2026, 8, 29, 20, 43, 40, tzinfo=timezone(timedelta(hours=-4))
        )
        assert info.utc_offset_hours == -4.0
        assert (info.latitude, info.longitude, info.altitude) == (42.82, -73.88, 0.0)
        assert info.stacked_depth == 120
        assert info.uuid.startswith("444D7E4B")

    def test_old_firmware_date_is_left_out(self):
        old = {"StackedInfo": {"dateTime": "08-06-24 00_18_13", "stackedDepth": 35}}
        info = SessionInfo.from_json(json.dumps(old))
        assert info.start is None
        assert info.utc_offset_hours is None
        assert info.stacked_depth == 35

    @pytest.mark.parametrize("data", [None, b"", b"not json", b"[]", b'{"x": 1}'])
    def test_missing_or_unreadable(self, data):
        assert SessionInfo.from_json(data) == SessionInfo()


class TestFrameMetadata:
    session = SessionInfo.from_json(json.dumps(INFO))

    def test_sample_frame(self):
        meta = frame_metadata(HEADER, self.session, CONFIG)
        assert meta.values == {"observer": "XYZ", "site_elev": 250.0, "time_zone": -4.0}
        assert meta.sources["time_zone"] == "header TIMEZONE"
        assert meta.warnings == []

    def test_elevation_defaults_to_one_metre(self):
        meta = frame_metadata(HEADER, self.session, UserConfig(observer="XYZ"))
        assert meta.values["site_elev"] == 1.0
        assert meta.sources["site_elev"] == "default (D1)"

    def test_observer_is_required(self):
        with pytest.raises(MetadataError, match='observer = "XYZ"'):
            frame_metadata(HEADER, self.session, UserConfig())

    def test_time_zone_falls_back_to_info_json(self):
        meta = frame_metadata(without(HEADER, "TIMEZONE"), self.session, CONFIG)
        assert meta.values["time_zone"] == -4.0
        assert meta.sources["time_zone"] == "info.json dateTime"

    def test_time_zone_falls_back_to_settings(self):
        config = UserConfig(observer="XYZ", time_zone="America/New_York")
        meta = frame_metadata(without(HEADER, "TIMEZONE"), SessionInfo(), config)
        assert meta.values["time_zone"] == "America/New_York"
        assert meta.sources["time_zone"] == "settings"

    def test_no_time_zone_anywhere(self):
        with pytest.raises(MetadataError, match="time_zone"):
            frame_metadata(without(HEADER, "TIMEZONE"), SessionInfo(), CONFIG)

    def test_settings_zone_that_disagrees_warns(self):
        config = UserConfig(observer="XYZ", time_zone="America/Chicago")
        meta = frame_metadata(HEADER, self.session, config)
        assert meta.values["time_zone"] == -4.0  # the frame wins
        assert len(meta.warnings) == 1
        assert "UTC-4" in meta.warnings[0]
        assert "UTC-5" in meta.warnings[0]

    def test_settings_zone_that_agrees_is_quiet(self):
        # New York is UTC-4 in August (daylight time), matching the frame.
        config = UserConfig(observer="XYZ", time_zone="America/New_York")
        assert frame_metadata(HEADER, self.session, config).warnings == []

    def test_header_position_is_left_to_bandaid(self):
        meta = frame_metadata(HEADER, self.session, CONFIG)
        assert "site_lat" not in meta.values

    @pytest.mark.parametrize(
        "header",
        [
            without(HEADER, "LATITUDE", "LONGITUD"),
            {**HEADER, "LATITUDE": 0.0, "LONGITUD": 0.0},
        ],
    )
    def test_no_gps_fix_uses_info_json(self, header):
        meta = frame_metadata(header, self.session, CONFIG)
        assert (meta.values["site_lat"], meta.values["site_lon"]) == (42.82, -73.88)
        assert meta.sources["site_lat"] == "info.json gps"

    def test_no_gps_anywhere_uses_settings(self):
        config = UserConfig(observer="XYZ", latitude=40.0, longitude=-75.0)
        meta = frame_metadata(
            {**HEADER, "LATITUDE": 0.0, "LONGITUD": 0.0}, SessionInfo(), config
        )
        assert (meta.values["site_lat"], meta.values["site_lon"]) == (40.0, -75.0)
        assert meta.sources["site_lon"] == "settings"

    def test_no_position_anywhere(self):
        with pytest.raises(MetadataError, match="latitude and longitude"):
            frame_metadata(without(HEADER, "LATITUDE"), SessionInfo(), CONFIG)
