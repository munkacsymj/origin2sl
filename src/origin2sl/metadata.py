"""Assembling each frame's metadata from the header, info.json and the settings.

bandaid's Origin instrument profile reads most of a starlist's metadata from
the light's FITS header itself: the observation time, site position, filter,
exposure, telescope model and firmware, and so on. origin2sl supplies the rest
as bandaid's *user metadata*, which bandaid lays over the header values:

- ``observer``: the AAVSO observer code, from the settings (required).
- ``site_elev``: from the settings, by default 1.0 m (D1). The header's
  ``ALTITUDE`` is always 0.
- ``time_zone``: hours from UTC, needed because the Origin writes ``DATE-OBS``
  in local time. Taken, in order, from the header's ``TIMEZONE`` (such as
  ``-0400``), the session's ``info.json`` (``dateTime``), or the settings.
- ``site_lat`` and ``site_lon``: only when the header has no usable GPS
  position (missing, or 0, 0 for no fix). Then taken from ``info.json``'s
  ``gps``, or the settings.

Each source is recorded, so a ``.star`` file's metadata can be traced. See
``docs/metadata.md``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from origin2sl.config import UserConfig

#: A UTC offset such as ``-0400``, ``+05:30`` or ``-04``.
UTC_OFFSET = re.compile(r"([+-])(\d{2}):?(\d{2})?")

#: How far apart (hours) the settings' time zone and a frame's own offset can
#: be before origin2sl warns. Different by any whole number of minutes counts.
ZONE_TOLERANCE_HOURS = 1 / 120

#: Positions closer than this to 0, 0 (degrees) mean "no GPS fix".
NO_FIX_DEGREES = 1e-6


class MetadataError(Exception):
    """A frame's metadata can't be completed, such as no observer code."""


def parse_utc_offset(text: str) -> float | None:
    """Return a UTC offset such as ``-0400`` in hours, or None if it isn't one.

    Parameters
    ----------
    text : str
        ``+HHMM``, ``-HH:MM`` or ``+HH``.

    Returns
    -------
    float or None
        Hours east of UTC; None if `text` isn't an offset.
    """
    match = UTC_OFFSET.fullmatch(str(text).strip())
    if not match:
        return None
    sign, hours, minutes = match.groups()
    value = int(hours) + int(minutes or 0) / 60
    if value > 14:
        return None
    return -value if sign == "-" else value


@dataclass(frozen=True)
class SessionInfo:
    """What a session folder's ``info.json`` says (firmware 1.4.x layout).

    Every field is None when ``info.json`` is missing or doesn't have it.

    Attributes
    ----------
    object_name : str or None
        The target's name.
    start : datetime or None
        The session's start time, with its UTC offset.
    utc_offset_hours : float or None
        The offset from `start`.
    latitude, longitude, altitude : float or None
        The telescope's GPS position.
    uuid : str or None
        The session's identifier.
    stacked_depth : int or None
        How many frames went into the stack (not always the number of lights).
    """

    object_name: str | None = None
    start: datetime | None = None
    utc_offset_hours: float | None = None
    latitude: float | None = None
    longitude: float | None = None
    altitude: float | None = None
    uuid: str | None = None
    stacked_depth: int | None = None

    @classmethod
    def from_json(cls, data: bytes | str | None) -> SessionInfo:
        """Read ``info.json``; anything unreadable is left as None.

        Parameters
        ----------
        data : bytes or str or None
            The file's contents, or None if there is no file.

        Returns
        -------
        SessionInfo
            What could be read.
        """
        if not data:
            return cls()
        try:
            values = json.loads(data)
        except (ValueError, TypeError):
            return cls()
        info = values.get("StackedInfo") if isinstance(values, dict) else None
        if not isinstance(info, dict):
            return cls()

        start = None
        offset = None
        text = info.get("dateTime")
        if isinstance(text, str):
            try:
                start = datetime.strptime(text, "%Y-%m-%dT%H:%M:%S%z")
            except ValueError:
                start = None  # old firmware writes "08-06-24 00_18_13"
            if start is not None:
                delta = start.utcoffset()
                offset = delta.total_seconds() / 3600 if delta is not None else None

        gps = info.get("gps") if isinstance(info.get("gps"), dict) else {}

        def number(value: object) -> float | None:
            if isinstance(value, int | float) and not isinstance(value, bool):
                return float(value)
            return None

        depth = info.get("stackedDepth")
        return cls(
            object_name=info.get("objectName")
            if isinstance(info.get("objectName"), str)
            else None,
            start=start,
            utc_offset_hours=offset,
            latitude=number(gps.get("latitude")),
            longitude=number(gps.get("longitude")),
            altitude=number(gps.get("altitude")),
            uuid=info.get("uuid") if isinstance(info.get("uuid"), str) else None,
            stacked_depth=depth if isinstance(depth, int) else None,
        )


@dataclass(frozen=True)
class FrameMetadata:
    """The user metadata for one frame, and where each value came from.

    Attributes
    ----------
    values : dict
        bandaid's ``user_specific_metadata`` for the frame.
    sources : dict of str to str
        For each key in `values`, where it came from, such as
        ``"header TIMEZONE"`` or ``"settings"``.
    warnings : list of str
        Quiet warnings, such as the settings' time zone disagreeing with the
        frame's own offset.
    """

    values: dict[str, object]
    sources: dict[str, str]
    warnings: list[str] = field(default_factory=list)


def describe_site(header: Mapping, metadata: FrameMetadata) -> str:
    """Say in words which site position and elevation a frame uses.

    For example ``"40.0000° N, 75.0000° W (the frame's GPS); elevation 100 m
    (settings)"``. The GUI shows it, so a wrong setting is noticed.

    Parameters
    ----------
    header : Mapping
        The light's FITS header.
    metadata : FrameMetadata
        What `frame_metadata` returned for it.

    Returns
    -------
    str
        The description.
    """
    values, sources = metadata.values, metadata.sources
    if "site_lat" in values:
        latitude = float(values["site_lat"])  # type: ignore[arg-type]
        longitude = float(values["site_lon"])  # type: ignore[arg-type]
        where = sources.get("site_lat", "settings")
    else:
        latitude = _header_float(header, "LATITUDE") or 0.0
        longitude = _header_float(header, "LONGITUD") or 0.0
        where = "the frame's GPS"
    north = "N" if latitude >= 0 else "S"
    east = "E" if longitude >= 0 else "W"
    elevation = float(values["site_elev"])  # type: ignore[arg-type]
    return (
        f"{abs(latitude):.4f}° {north}, {abs(longitude):.4f}° {east} ({where}); "
        f"elevation {elevation:g} m ({sources['site_elev']})"
    )


def _header_float(header: Mapping, key: str) -> float | None:
    value = header.get(key)
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    return None


def _no_fix(latitude: float | None, longitude: float | None) -> bool:
    return (
        latitude is None
        or longitude is None
        or (abs(latitude) < NO_FIX_DEGREES and abs(longitude) < NO_FIX_DEGREES)
    )


def _config_offset(zone: str | float, header: Mapping) -> float | None:
    """Return the settings' zone as hours from UTC at the frame's local time."""
    if not isinstance(zone, str):
        return float(zone)
    try:
        when = datetime.fromisoformat(str(header.get("DATE-OBS")))
    except ValueError:
        return None
    offset = when.replace(tzinfo=ZoneInfo(zone)).utcoffset()
    return offset / timedelta(hours=1) if offset is not None else None


def frame_metadata(
    header: Mapping,
    session: SessionInfo,
    config: UserConfig,
) -> FrameMetadata:
    """Assemble the user metadata bandaid needs for one frame.

    Parameters
    ----------
    header : mapping
        The light's FITS header.
    session : SessionInfo
        Its folder's ``info.json``.
    config : UserConfig
        The user's settings.

    Returns
    -------
    FrameMetadata
        The values, their sources and any warnings.

    Raises
    ------
    MetadataError
        If there is no observer code, no way to tell the frame's UTC offset, or
        no site position. The message says which setting to add.
    """
    values: dict[str, object] = {}
    sources: dict[str, str] = {}
    warnings: list[str] = []
    settings = config.describe_source()

    if not config.observer:
        msg = (
            f'no AAVSO observer code: add a line such as observer = "XYZ" to {settings}'
        )
        raise MetadataError(msg)
    values["observer"] = config.observer
    sources["observer"] = "settings"

    values["site_elev"] = config.elevation_m
    sources["site_elev"] = "settings" if config.source else "default (D1)"

    header_offset = parse_utc_offset(header.get("TIMEZONE", "") or "")
    if header_offset is not None:
        values["time_zone"] = header_offset
        sources["time_zone"] = "header TIMEZONE"
    elif session.utc_offset_hours is not None:
        values["time_zone"] = session.utc_offset_hours
        sources["time_zone"] = "info.json dateTime"
    elif config.time_zone is not None:
        values["time_zone"] = config.time_zone
        sources["time_zone"] = "settings"
    else:
        msg = (
            "the frame doesn't record its UTC offset (no TIMEZONE in the header "
            "or dateTime in info.json): add a line such as "
            f'time_zone = "America/New_York" to {settings}'
        )
        raise MetadataError(msg)
    if config.time_zone is not None and sources["time_zone"] != "settings":
        expected = _config_offset(config.time_zone, header)
        frame_offset = float(values["time_zone"])  # type: ignore[arg-type]
        if expected is not None and abs(expected - frame_offset) > (
            ZONE_TOLERANCE_HOURS
        ):
            warnings.append(
                f"the frame says UTC{frame_offset:+g} h but the settings' time_zone "
                f"{config.time_zone!r} means UTC{expected:+g} h; using the frame's"
            )

    latitude = _header_float(header, "LATITUDE")
    longitude = _header_float(header, "LONGITUD")
    if _no_fix(latitude, longitude):
        if not _no_fix(session.latitude, session.longitude):
            values["site_lat"] = session.latitude
            values["site_lon"] = session.longitude
            sources["site_lat"] = sources["site_lon"] = "info.json gps"
        elif config.latitude is not None and config.longitude is not None:
            values["site_lat"] = config.latitude
            values["site_lon"] = config.longitude
            sources["site_lat"] = sources["site_lon"] = "settings"
        else:
            msg = (
                "the frame has no GPS position: add latitude and longitude "
                f"lines to {settings}"
            )
            raise MetadataError(msg)

    return FrameMetadata(values=values, sources=sources, warnings=warnings)
