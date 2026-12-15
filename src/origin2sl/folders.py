"""Finding and checking Origin session folders.

A session folder is any folder that holds light frames (``Light0001.fits`` and
so on). Each must also hold exactly one master dark and one master flat (D6),
and may hold one master bias. Each folder's lights are calibrated with that
folder's own dark and flat, never one shared set (D10).

Other files in a folder (``info.json``, ``FinalStackedMaster.tiff``, files a
person added, such as ``dark_mark.fits`` or ``Light01.fits_cal.fits``) are
ignored: only names in the Origin's own patterns count.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import PurePosixPath

from origin2sl.sources import ROOT, FileInfo, ImageSource, walk

LIGHT_NAME = re.compile(r"light\d+\.fits", re.IGNORECASE)
DARK_NAME = re.compile(r"dark\d*\.fits", re.IGNORECASE)
FLAT_NAME = re.compile(r"flat\.fits", re.IGNORECASE)
BIAS_NAME = re.compile(r"bias\d*\.fits", re.IGNORECASE)
#: The session file the Origin writes in each folder (time zone, GPS).
INFO_NAME = "info.json"

#: The Origin names session folders ``<target>_<YYYY-MM-DD>_<HH-MM-SS>``.
FOLDER_TIME = re.compile(r"_(\d{4}-\d{2}-\d{2})_\d{2}-\d{2}-\d{2}$")

FITS_BLOCK = 2880
FITS_CARD = 80


class FolderError(Exception):
    """A session folder can't be converted, such as a missing dark (D6)."""


@dataclass(frozen=True)
class SessionFolder:
    """One session folder's files.

    Attributes
    ----------
    path : PurePosixPath
        The folder, relative to the image root.
    name : str
        The folder's own name, such as
        ``V426_Ophiuchi_2026-08-29_20-43-40``. The Origin names folders by
        target and start time, so it identifies the session.
    lights : tuple of FileInfo
        The light frames, sorted by name.
    dark, flat : FileInfo
        The master dark and master flat.
    bias : FileInfo or None
        The master bias, if the folder has one.
    info : FileInfo or None
        The session's ``info.json``, if the folder has one.
    """

    path: PurePosixPath
    name: str
    lights: tuple[FileInfo, ...]
    dark: FileInfo
    flat: FileInfo
    bias: FileInfo | None
    info: FileInfo | None = None

    @property
    def session_date(self) -> date:
        """The date the session started (local time at the telescope).

        Taken from the folder name; if the name has no date, from the oldest
        light's modification time.
        """
        match = FOLDER_TIME.search(self.name)
        if match:
            try:
                return date.fromisoformat(match.group(1))
            except ValueError:
                pass
        oldest = min(light.mtime for light in self.lights)
        return datetime.fromtimestamp(oldest, UTC).date()

    @property
    def calibration_files(self) -> tuple[FileInfo, ...]:
        """The dark, flat and (if present) bias."""
        files = (self.dark, self.flat)
        return (*files, self.bias) if self.bias is not None else files


def _matching(files: list[FileInfo], pattern: re.Pattern[str]) -> list[FileInfo]:
    return sorted(f for f in files if pattern.fullmatch(f.name))


def session_folder(
    path: PurePosixPath, files: list[FileInfo], name: str | None = None
) -> SessionFolder | None:
    """Make a `SessionFolder` from a folder's files.

    Parameters
    ----------
    path : PurePosixPath
        The folder, relative to the image root.
    files : list of FileInfo
        The files directly inside it.
    name : str or None
        The folder's own name; by default the last part of `path`. Needed when
        `path` is the image root itself.

    Returns
    -------
    SessionFolder or None
        None if the folder holds no light frames.

    Raises
    ------
    FolderError
        If the folder has lights but not exactly one dark and one flat, or more
        than one bias (D6).
    """
    lights = _matching(files, LIGHT_NAME)
    if not lights:
        return None
    found = {
        "dark": _matching(files, DARK_NAME),
        "flat": _matching(files, FLAT_NAME),
        "bias": _matching(files, BIAS_NAME),
    }
    for kind in ("dark", "flat"):
        if len(found[kind]) != 1:
            names = ", ".join(f.name for f in found[kind]) or "none"
            msg = f"{path}: needs exactly one {kind} frame, found {names}"
            raise FolderError(msg)
    if len(found["bias"]) > 1:
        names = ", ".join(f.name for f in found["bias"])
        msg = f"{path}: more than one bias frame: {names}"
        raise FolderError(msg)
    return SessionFolder(
        path=path,
        name=name or path.name,
        lights=tuple(lights),
        dark=found["dark"][0],
        flat=found["flat"][0],
        bias=found["bias"][0] if found["bias"] else None,
        info=next((f for f in files if f.name == INFO_NAME), None),
    )


def find_session_folders(
    source: ImageSource,
) -> tuple[list[SessionFolder], list[FolderError]]:
    """Find every session folder under a source's image root.

    Parameters
    ----------
    source : ImageSource
        Where to look.

    Returns
    -------
    tuple of (list of SessionFolder, list of FolderError)
        The usable session folders, and an error for each folder that has
        lights but can't be converted. Folders without lights are skipped
        quietly.
    """
    folders: list[SessionFolder] = []
    errors: list[FolderError] = []
    for path, files in walk(source):
        try:
            name = source.root_name() if path == ROOT else path.name
            folder = session_folder(path, files, name)
        except FolderError as error:
            errors.append(error)
            continue
        if folder is not None:
            folders.append(folder)
    return folders, errors


def read_header_cards(data: bytes) -> tuple[dict[str, str], int] | None:
    """Read the primary header's keyword values from the start of a FITS file.

    Parameters
    ----------
    data : bytes
        The file, or at least its header.

    Returns
    -------
    tuple of (dict of str to str, int) or None
        Keyword to raw value text (strings keep their quotes stripped), and the
        header's length in bytes. None if `data` isn't FITS or the header is
        cut short.
    """
    if not data.startswith(b"SIMPLE  ="):
        return None
    cards: dict[str, str] = {}
    offset = 0
    while True:
        if offset + FITS_BLOCK > len(data):
            return None
        block = data[offset : offset + FITS_BLOCK]
        offset += FITS_BLOCK
        for start in range(0, FITS_BLOCK, FITS_CARD):
            card = block[start : start + FITS_CARD].decode("ascii", "replace")
            key = card[:8].strip()
            if key == "END":
                return cards, offset
            if card[8:10] == "= ":
                value = card[10:].strip()
                if value.startswith("'"):
                    value = value[1:].split("'")[0].strip()
                else:
                    value = value.split("/")[0].strip()
                cards[key] = value


def fits_is_complete(data: bytes) -> bool:
    """Tell whether a FITS file's primary HDU is all there.

    A file still being copied (by FileZilla, say), or still being written by a
    recording Origin, is cut short. This reads the
    header cards up to ``END`` and checks the file is long enough for the
    header plus the data the header describes.

    Parameters
    ----------
    data : bytes
        The file's contents.

    Returns
    -------
    bool
        False if the header or the data is cut short, or the file isn't FITS.
    """
    parsed = read_header_cards(data)
    if parsed is None:
        return False
    cards, offset = parsed
    try:
        bitpix = int(cards["BITPIX"])
        naxis = int(cards["NAXIS"])
        pixels = math.prod(int(cards[f"NAXIS{i}"]) for i in range(1, naxis + 1))
    except (KeyError, ValueError):
        return False
    data_bytes = abs(bitpix) // 8 * pixels if naxis else 0
    return len(data) >= offset + data_bytes
