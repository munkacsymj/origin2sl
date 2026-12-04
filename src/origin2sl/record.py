"""The conversion record: which frames were ever converted, and from what.

The record's job is to stop the same frame reaching the AAVSO twice. Observers
upload ``.star`` files and then delete them, so a deleted ``.star`` file must
not be made again. Once a light is in the record it is never converted again,
whatever happens to its ``.star`` file, its calibration files or its copy on
disk.

A light is known by its **frame key**: the camera's ID, its session folder's
name and its file name, such as
``Origin678C-f27cc84275dc341b5/V426_Ophiuchi_2026-08-29_20-43-40/Light0001.fits``.
The Origin names each session folder after the target and the start time, and
the camera ID (the ``CAMERA`` header keyword) keeps two telescopes apart even if
both start the same target in the same second. The key doesn't depend on where
the copy lives, how deep the image root is, or the file's modification time, so
a second FileZilla copy of the same night, or a run pointed at a different
root, still finds the frames already done.

There is one record per user, not one per output folder, so a run that writes
to a new output folder still knows what was converted before. Its place is
chosen by `resolve_record_path`.

For each light the record also keeps the light's path, size and modification
time, the path, size, modification time and SHA-256 checksum of the dark, flat
and bias it was calibrated with, and the ``.star`` file written. That makes
each result traceable.

A light that photometry found **unusable** (too few stars, no plate solution:
the light itself is at fault, typically clouds) is recorded too, with outcome
``unusable`` and the reason, so later runs don't try it again. A light that
failed for a reason that may go away (no network, a settings mistake) is not
recorded, and the next run tries it again.

The record is never pruned: every row is what stops one frame from being
uploaded twice. It grows by about 1 kB per frame.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from origin2sl.sources import FileInfo

RECORD_NAME = "conversion-record.sqlite"

#: Environment variable that overrides the record's location.
RECORD_ENV = "ORIGIN2SL_RECORD"

#: Camera ID used when a light's header has no ``CAMERA`` keyword (old firmware).
UNKNOWN_CAMERA = "unknown-camera"
SCHEMA_VERSION = 2

#: Outcomes stored for a light.
CONVERTED = "converted"
UNUSABLE = "unusable"

_ROLES = ("dark", "flat", "bias")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS frames (
    frame_key TEXT PRIMARY KEY,
    camera TEXT NOT NULL,
    light TEXT NOT NULL,
    light_size INTEGER NOT NULL,
    light_mtime REAL NOT NULL,
    dark TEXT NOT NULL, dark_size INTEGER NOT NULL, dark_mtime REAL NOT NULL,
    dark_sha256 TEXT NOT NULL,
    flat TEXT NOT NULL, flat_size INTEGER NOT NULL, flat_mtime REAL NOT NULL,
    flat_sha256 TEXT NOT NULL,
    bias TEXT, bias_size INTEGER, bias_mtime REAL, bias_sha256 TEXT,
    output TEXT NOT NULL,
    converted_at TEXT NOT NULL,
    origin2sl_version TEXT NOT NULL,
    outcome TEXT NOT NULL DEFAULT 'converted',
    reason TEXT
);
"""


def sha256(data: bytes) -> str:
    """Return the SHA-256 checksum of `data` as hex."""
    return hashlib.sha256(data).hexdigest()


def default_record_path() -> Path:
    """Return where this user's conversion record lives.

    - Windows: ``%LOCALAPPDATA%/origin2sl/conversion-record.sqlite``
    - macOS: ``~/Library/Application Support/origin2sl/...``
    - Linux and others: ``$XDG_DATA_HOME/origin2sl/...``, by default
      ``~/.local/share/origin2sl/...``

    Returns
    -------
    Path
        The record file. It may not exist yet.
    """
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return base / "origin2sl" / RECORD_NAME


def resolve_record_path(explicit: str | Path | None = None) -> Path:
    """Decide where the conversion record lives.

    In order: `explicit` (from the command line or the user's config file),
    then the ``ORIGIN2SL_RECORD`` environment variable, then
    `default_record_path`.

    Parameters
    ----------
    explicit : str or Path or None
        A location the user chose.

    Returns
    -------
    Path
        The record file. It may not exist yet.
    """
    if explicit:
        return Path(explicit).expanduser()
    from_env = os.environ.get(RECORD_ENV)
    if from_env:
        return Path(from_env).expanduser()
    return default_record_path()


def frame_key(camera: str | None, folder_name: str, light_name: str) -> str:
    """Return a light's key in the conversion record.

    Parameters
    ----------
    camera : str or None
        The ``CAMERA`` header value; None for old firmware without it.
    folder_name : str
        The session folder's own name.
    light_name : str
        The light's file name.

    Returns
    -------
    str
        ``<camera>/<folder name>/<file name>``.
    """
    return f"{camera or UNKNOWN_CAMERA}/{folder_name}/{light_name}"


@dataclass(frozen=True)
class CalibrationSet:
    """The calibration files a frame was calibrated with.

    Attributes
    ----------
    dark, flat : FileInfo
        The dark and flat.
    bias : FileInfo or None
        The bias, if any.
    checksums : dict of str to str
        SHA-256 of each file, keyed by ``"dark"``, ``"flat"`` and ``"bias"``.
    """

    dark: FileInfo
    flat: FileInfo
    bias: FileInfo | None
    checksums: dict[str, str]

    def file(self, role: str) -> FileInfo | None:
        """Return the file playing `role` (``"dark"``, ``"flat"``, ``"bias"``)."""
        return getattr(self, role)


class ConversionRecord:
    """The record of every frame this user has converted.

    Parameters
    ----------
    path : str or Path
        The SQLite file, usually `default_record_path`. It is created if
        missing.
    version : str
        The origin2sl version, stored with each frame.
    create : bool
        Whether to create the file if it is missing. If False and it is
        missing, an empty record is kept in memory instead (for a dry run,
        which must not create files).
    """

    def __init__(self, path: str | Path, version: str, *, create: bool = True) -> None:
        self.path = Path(path)
        self.version = version
        if create or self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(self.path)
        else:
            self._db = sqlite3.connect(":memory:")
        self._db.executescript(_SCHEMA)
        row = self._db.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()
        if row is None:
            self._db.execute(
                "INSERT INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),)
            )
            self._db.commit()
        elif int(row[0]) == 1:
            # Format 1 had no outcome: every row was a converted light.
            self._db.executescript(
                "ALTER TABLE frames ADD COLUMN outcome TEXT NOT NULL "
                "DEFAULT 'converted';"
                "ALTER TABLE frames ADD COLUMN reason TEXT;"
                f"UPDATE meta SET value = '{SCHEMA_VERSION}' "
                "WHERE key = 'schema_version';"
            )
            self._db.commit()
        elif int(row[0]) != SCHEMA_VERSION:
            self._db.close()
            msg = (
                f"{self.path} has record format {row[0]}; this origin2sl "
                f"understands format {SCHEMA_VERSION}"
            )
            raise ValueError(msg)

    def close(self) -> None:
        """Close the database."""
        self._db.close()

    def __enter__(self) -> ConversionRecord:
        """Return the record, for use in a ``with`` block."""
        return self

    def __exit__(self, *exc_info: object) -> None:
        """Close the database at the end of a ``with`` block."""
        self.close()

    def count(self, outcome: str | None = None) -> int:
        """Return how many frames have been recorded.

        Parameters
        ----------
        outcome : str or None
            Count only frames with this outcome (`CONVERTED` or `UNUSABLE`);
            None counts all.
        """
        if outcome is None:
            return self._db.execute("SELECT COUNT(*) FROM frames").fetchone()[0]
        return self._db.execute(
            "SELECT COUNT(*) FROM frames WHERE outcome = ?", (outcome,)
        ).fetchone()[0]

    def is_empty(self) -> bool:
        """Tell whether no frame has ever been recorded."""
        return self._db.execute("SELECT 1 FROM frames LIMIT 1").fetchone() is None

    def lookup(self, frame_key: str) -> dict[str, object] | None:
        """Return the stored row for a frame, or None if it was never recorded.

        Parameters
        ----------
        frame_key : str
            The light's key (`frame_key`).

        Returns
        -------
        dict or None
            Column name to value.
        """
        cursor = self._db.execute(
            "SELECT * FROM frames WHERE frame_key = ?", (frame_key,)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        return dict(zip([d[0] for d in cursor.description], row, strict=True))

    def mark_done(
        self,
        frame_key: str,
        camera: str | None,
        light: FileInfo,
        calibration: CalibrationSet,
        output: str,
        *,
        outcome: str = CONVERTED,
        reason: str | None = None,
    ) -> None:
        """Record that a light was converted, or found unusable.

        Parameters
        ----------
        frame_key : str
            The light's key (`frame_key`).
        camera : str or None
            The light's camera ID.
        light : FileInfo
            The light frame.
        calibration : CalibrationSet
            The calibration files used, with their checksums.
        output : str
            The ``.star`` file written; empty for an unusable light.
        outcome : str
            `CONVERTED`, or `UNUSABLE` for a light photometry rejected.
        reason : str or None
            Why the light was unusable.
        """
        values: dict[str, object] = {
            "frame_key": frame_key,
            "camera": camera or UNKNOWN_CAMERA,
            "light": str(light.path),
            "light_size": light.size,
            "light_mtime": light.mtime,
            "output": output,
            "converted_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "origin2sl_version": self.version,
            "outcome": outcome,
            "reason": reason,
        }
        for role in _ROLES:
            info = calibration.file(role)
            values[role] = str(info.path) if info is not None else None
            values[f"{role}_size"] = info.size if info is not None else None
            values[f"{role}_mtime"] = info.mtime if info is not None else None
            values[f"{role}_sha256"] = calibration.checksums.get(role)
        columns = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        self._db.execute(
            f"INSERT INTO frames ({columns}) VALUES ({marks})",
            tuple(values.values()),
        )
        self._db.commit()


def same_calibration(row: dict[str, object], calibration: CalibrationSet) -> bool:
    """Tell whether a stored row used calibration files like these.

    Files are compared by name, size and modification time, without reading
    them. A re-copy that changes the modification time also counts as
    different; that only adds a note to the log.

    Parameters
    ----------
    row : dict
        A row from `ConversionRecord.lookup`.
    calibration : CalibrationSet
        A folder's calibration files now.

    Returns
    -------
    bool
        True if every role has the same file name, size and time.
    """
    for role in _ROLES:
        info = calibration.file(role)
        now = (info.name, info.size, info.mtime) if info is not None else None
        stored = row[role]
        then = (
            (
                PurePosixPath(str(stored)).name,
                row[f"{role}_size"],
                row[f"{role}_mtime"],
            )
            if stored is not None
            else None
        )
        if now != then:
            return False
    return True
