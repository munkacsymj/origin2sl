"""Saving a copy of the raw files a run downloads (D14).

When the observer asks for it (``--save-raw FOLDER``, or the GUI's checkbox),
each file a run reads from the Origin is also written to a folder on this
computer: the session's lights, dark, flat, bias and ``info.json``. The copy
has the same layout as the Origin (``<folder>/<session folder>/Light0001.fits``),
so it is a complete session that origin2sl can convert later, and its lights are
recognized as already converted: the conversion record knows a light by camera,
session folder name and light name, not by where the file is (D11).

Nothing is downloaded twice: the files are saved from the bytes already read
for the conversion. Only complete files are saved: the runner saves a light
only after `fits_is_complete` passes, and the calibration files only when all
of them are complete.

A saved file is never overwritten. An identical file already there counts as
saved. A different file with the same name is left alone and reported, so the
observer knows that session's copy is not complete. The exception is
``info.json``, which the Origin rewrites while it records: the newest one
replaces the saved one.

If a file can't be written (a full disk, say), `RawCopyError` stops the run. The
light being saved is not converted or recorded, so the next run does it, and
saves it.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from origin2sl.folders import SessionFolder
from origin2sl.sources import ROOT

logger = logging.getLogger(__name__)

#: A file being saved is written under this suffix first, then renamed.
PARTIAL_SUFFIX = ".partial"

#: Files that the Origin rewrites, so a newer one replaces the saved one.
REPLACEABLE = frozenset({"info.json"})


class RawCopyError(Exception):
    """A raw file couldn't be saved; the run stops.

    Not an `OSError`, so no folder- or frame-level handler catches it and the
    run carries on without saving.
    """


@dataclass
class RawCopy:
    """Saves raw files under a folder, in the Origin's layout.

    Parameters
    ----------
    root : Path
        The folder to save into. It is created if needed.

    Attributes
    ----------
    saved : int
        Files written in this run.
    already_there : int
        Files that were already saved, identical.
    not_saved : list of tuple of (PurePosixPath, str)
        Files not saved because a different file with the same name is already
        there, with the saved path and the reason.
    """

    root: Path
    saved: int = 0
    already_there: int = 0
    not_saved: list[tuple[PurePosixPath, str]] = field(default_factory=list)

    def destination(self, folder: SessionFolder, name: str) -> Path:
        """Return where a file of `folder` is saved.

        The session folder's name is always kept, even when the image root is
        the session folder itself, so the copy can be converted later.

        Parameters
        ----------
        folder : SessionFolder
            The file's session folder.
        name : str
            The file's name, such as ``Light0001.fits``.

        Returns
        -------
        Path
            The file's path under `root`.
        """
        base = PurePosixPath(folder.name) if folder.path == ROOT else folder.path
        return self.root.joinpath(*base.parts, name)

    def save(
        self,
        folder: SessionFolder,
        name: str,
        data: bytes,
        mtime: float | None = None,
    ) -> None:
        """Save one file, unless it is already there.

        Parameters
        ----------
        folder : SessionFolder
            The file's session folder.
        name : str
            The file's name.
        data : bytes
            Its whole contents, as read from the Origin.
        mtime : float or None
            Its time on the Origin (seconds since 1970, UTC), given to the saved
            file; None leaves the time of saving.

        Raises
        ------
        RawCopyError
            If the file couldn't be written.
        """
        path = self.destination(folder, name)
        shown = PurePosixPath(folder.name, name)
        try:
            there = path.exists()
            if there and path.stat().st_size == len(data) and path.read_bytes() == data:
                self.already_there += 1
                return
            if there and name not in REPLACEABLE:
                reason = f"a different file is already saved as {path}"
                logger.warning("%s: not saved: %s", shown, reason)
                self.not_saved.append((shown, reason))
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_name(path.name + PARTIAL_SUFFIX)
            with partial.open("wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            partial.replace(path)
            if mtime is not None:
                os.utime(path, (mtime, mtime))
        except OSError as error:
            msg = f"couldn't save {shown} to {path}: {error}"
            raise RawCopyError(msg) from error
        self.saved += 1
        logger.debug("%s: saved to %s", shown, path)
