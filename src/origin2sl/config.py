"""The user's settings file.

origin2sl reads one TOML file of settings that can't come from the telescope:

.. code-block:: toml

    observer = "XYZ"        # AAVSO observer code (required)
    elevation_m = 1.0       # site elevation above sea level, in metres

    # Used only when a frame doesn't say (see docs/metadata.md):
    # time_zone = "America/New_York"
    # latitude = 42.0
    # longitude = -73.0

    # Where the conversion record lives (docs/conversion-record.md):
    # record = "C:/Users/you/Documents/origin2sl/conversion-record.sqlite"

The file is found by `resolve_config_path`. A missing file means every setting
takes its default, and the run stops with a clear message the first time the
observer code is needed.
"""

from __future__ import annotations

import os
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

CONFIG_NAME = "config.toml"

#: Environment variable that overrides the settings file's location.
CONFIG_ENV = "ORIGIN2SL_CONFIG"

#: Elevation used when the settings don't give one (D1): the Origin's header
#: always reports ALTITUDE = 0.
DEFAULT_ELEVATION_M = 1.0

#: AAVSO observer codes are short runs of capital letters and digits.
OBSERVER_CODE = re.compile(r"[A-Z0-9]{1,6}")

CONFIG_TEMPLATE = """\
# origin2sl settings. Lines starting with # are comments.

# Your AAVSO observer code (required).
observer = "{observer}"

# Your site's elevation above sea level, in metres. The Origin always reports
# 0, so set it here.
elevation_m = 1.0

# Your time zone, used only for frames that don't record their own UTC offset.
# An IANA name such as "America/New_York", or hours from UTC such as -5.
# time_zone = "America/New_York"

# Your site's position in degrees (north and east positive), used only when a
# frame has no GPS position.
# latitude = 42.0
# longitude = -73.0

# Where origin2sl keeps its record of converted frames. Copy this file to a
# new computer before its first run. Leave it out to use the default place.
# record = "C:/Users/you/Documents/origin2sl/conversion-record.sqlite"
"""

_KNOWN_KEYS = {
    "observer",
    "elevation_m",
    "time_zone",
    "latitude",
    "longitude",
    "record",
}


class ConfigError(Exception):
    """The settings file can't be read, or a setting is wrong."""


@dataclass(frozen=True)
class UserConfig:
    """The user's settings.

    Attributes
    ----------
    observer : str or None
        AAVSO observer code, in capitals.
    elevation_m : float
        Site elevation above sea level, in metres.
    time_zone : str or float or None
        An IANA zone name, or hours from UTC. Used only for frames that don't
        record their own UTC offset.
    latitude, longitude : float or None
        Site position in degrees. Used only for frames without a GPS position.
    record : Path or None
        The conversion record's location, if the user chose one.
    source : Path or None
        The file the settings came from; None if there was none.
    """

    observer: str | None = None
    elevation_m: float = DEFAULT_ELEVATION_M
    time_zone: str | float | None = None
    latitude: float | None = None
    longitude: float | None = None
    record: Path | None = None
    source: Path | None = None

    def describe_source(self) -> str:
        """Name the settings file for messages."""
        return str(self.source) if self.source is not None else "the settings file"


def default_config_path() -> Path:
    """Return where the settings file lives by default.

    - Windows: ``%APPDATA%/origin2sl/config.toml``
    - macOS: ``~/Library/Application Support/origin2sl/config.toml``
    - Linux and others: ``$XDG_CONFIG_HOME/origin2sl/config.toml``, by default
      ``~/.config/origin2sl/config.toml``

    Returns
    -------
    Path
        The settings file. It may not exist.
    """
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "origin2sl" / CONFIG_NAME


def resolve_config_path(explicit: str | Path | None = None) -> Path:
    """Decide which settings file to read.

    In order: `explicit` (the ``--config`` option), then the
    ``ORIGIN2SL_CONFIG`` environment variable, then `default_config_path`.

    Parameters
    ----------
    explicit : str or Path or None
        A file the user named.

    Returns
    -------
    Path
        The settings file. It may not exist.
    """
    if explicit:
        return Path(explicit).expanduser()
    from_env = os.environ.get(CONFIG_ENV)
    if from_env:
        return Path(from_env).expanduser()
    return default_config_path()


def _number(values: dict, key: str, where: Path) -> float | None:
    value = values.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        msg = f"{where}: {key} must be a number, not {value!r}"
        raise ConfigError(msg)
    return float(value)


def check_time_zone(value: object, where: str) -> str | float:
    """Check a time zone setting and return it.

    Parameters
    ----------
    value : object
        An IANA zone name, or hours from UTC.
    where : str
        Where the value came from, for the error message.

    Returns
    -------
    str or float
        The zone name, or the offset in hours.

    Raises
    ------
    ConfigError
        If the name is not a known zone, or the offset is not between -14 and
        +14 hours.
    """
    if isinstance(value, str):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            msg = (
                f"{where}: time_zone {value!r} is not a known zone; use a name "
                'such as "America/New_York", or hours from UTC such as -5'
            )
            raise ConfigError(msg) from error
        return value
    is_number = isinstance(value, int | float) and not isinstance(value, bool)
    if is_number and -14 <= value <= 14:
        return float(value)
    msg = f"{where}: time_zone must be a zone name or hours from UTC, not {value!r}"
    raise ConfigError(msg)


def parse_config(values: dict, where: Path) -> UserConfig:
    """Check the values read from a settings file.

    Parameters
    ----------
    values : dict
        The parsed TOML.
    where : Path
        The file, for error messages.

    Returns
    -------
    UserConfig
        The settings.

    Raises
    ------
    ConfigError
        If a key is unknown or a value is wrong. The message names the file
        and the key.
    """
    unknown = sorted(set(values) - _KNOWN_KEYS)
    if unknown:
        msg = (
            f"{where}: unknown setting {', '.join(unknown)}; "
            f"known settings are {', '.join(sorted(_KNOWN_KEYS))}"
        )
        raise ConfigError(msg)

    observer = values.get("observer")
    if observer is not None:
        if not isinstance(observer, str):
            msg = f'{where}: observer must be text, such as "XYZ"'
            raise ConfigError(msg)
        observer = observer.strip().upper()
        if not OBSERVER_CODE.fullmatch(observer):
            msg = (
                f"{where}: observer {values['observer']!r} doesn't look like an "
                "AAVSO observer code (1 to 6 letters or digits)"
            )
            raise ConfigError(msg)

    elevation = _number(values, "elevation_m", where)
    latitude = _number(values, "latitude", where)
    longitude = _number(values, "longitude", where)
    if latitude is not None and not -90 <= latitude <= 90:
        msg = f"{where}: latitude must be between -90 and 90, not {latitude}"
        raise ConfigError(msg)
    if longitude is not None and not -180 <= longitude <= 360:
        msg = f"{where}: longitude must be between -180 and 360, not {longitude}"
        raise ConfigError(msg)
    if (latitude is None) != (longitude is None):
        msg = f"{where}: give both latitude and longitude, or neither"
        raise ConfigError(msg)

    time_zone = values.get("time_zone")
    if time_zone is not None:
        time_zone = check_time_zone(time_zone, str(where))

    record = values.get("record")
    if record is not None:
        if not isinstance(record, str) or not record.strip():
            msg = f"{where}: record must be a file path in quotes"
            raise ConfigError(msg)
        record = Path(record).expanduser()

    return UserConfig(
        observer=observer,
        elevation_m=DEFAULT_ELEVATION_M if elevation is None else elevation,
        time_zone=time_zone,
        latitude=latitude,
        longitude=longitude,
        record=record,
        source=where,
    )


def load_config(path: str | Path | None = None) -> UserConfig:
    """Read the user's settings.

    Parameters
    ----------
    path : str or Path or None
        A settings file the user named (``--config``). None finds it with
        `resolve_config_path`.

    Returns
    -------
    UserConfig
        The settings. If no file exists at the default place, every setting
        takes its default; a file the user named must exist.

    Raises
    ------
    ConfigError
        If a named file is missing, the file isn't valid TOML, or a setting is
        wrong.
    """
    where = resolve_config_path(path)
    if not where.is_file():
        if path is not None or os.environ.get(CONFIG_ENV):
            msg = f"settings file {where} not found"
            raise ConfigError(msg)
        return UserConfig(source=None)
    try:
        values = tomllib.loads(where.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        msg = f"{where}: not a valid settings file: {error}"
        raise ConfigError(msg) from error
    return parse_config(values, where)


def write_config_template(path: str | Path, observer: str = "XYZ") -> Path:
    """Write a commented settings file for the user to edit.

    Parameters
    ----------
    path : str or Path
        Where to write it. Its folder is created if needed.
    observer : str
        The observer code to fill in.

    Returns
    -------
    Path
        The file written.

    Raises
    ------
    FileExistsError
        If the file already exists; it is never overwritten.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        handle.write(CONFIG_TEMPLATE.format(observer=observer))
    return path
