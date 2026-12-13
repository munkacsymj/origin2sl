"""Image sources: where Origin files are read from.

Everything else in origin2sl reads files through an image source, so it doesn't
care whether they are in a local folder (`LocalSource`, for example a FileZilla
copy) or on the Origin's FTP server (`origin2sl.ftp_source.FTPSource`).

A source names each file by its path relative to the image root, written with
forward slashes (`PurePosixPath`), plus its size and modification time. That
triple is the file's identity in the conversion record, so the record works the
same way for any source.

Sources only read. Nothing here changes, moves or deletes a file (D9).
"""

from __future__ import annotations

import stat
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Protocol

ROOT = PurePosixPath(".")


class SourceUnavailableError(ConnectionError):
    """The image source can't be reached, even after retrying.

    For example, the Origin was switched off or left the Wi-Fi and didn't come
    back. Nothing about the lights not yet converted has been recorded, so
    the next run picks them up.
    """


@dataclass(frozen=True, order=True)
class FileInfo:
    """One file in an image source.

    Attributes
    ----------
    path : PurePosixPath
        Path relative to the image root, such as
        ``V426_Ophiuchi_2026-08-29_20-43-40/Light0001.fits``.
    size : int
        Size in bytes.
    mtime : float
        Modification time, in seconds since 1970-01-01 UTC.
    """

    path: PurePosixPath
    size: int
    mtime: float

    @property
    def name(self) -> str:
        """The file name, without its folder."""
        return self.path.name


class ImageSource(Protocol):
    """What origin2sl needs from a place that holds Origin files."""

    def list_folder(
        self, folder: PurePosixPath
    ) -> tuple[list[PurePosixPath], list[FileInfo]]:
        """Return a folder's subfolders and files.

        Parameters
        ----------
        folder : PurePosixPath
            Folder relative to the image root; `ROOT` for the root itself.

        Returns
        -------
        tuple of (list of PurePosixPath, list of FileInfo)
            The subfolders and the files directly inside `folder`.
        """
        ...

    def read_bytes(self, path: PurePosixPath) -> bytes:
        """Return the whole contents of one file.

        Parameters
        ----------
        path : PurePosixPath
            File path relative to the image root.

        Returns
        -------
        bytes
            The file's contents.
        """
        ...

    def read_head(self, path: PurePosixPath, size: int) -> bytes:
        """Return the first `size` bytes of one file (fewer if it is shorter).

        Used to read a FITS header without fetching the whole frame.

        Parameters
        ----------
        path : PurePosixPath
            File path relative to the image root.
        size : int
            Number of bytes wanted.

        Returns
        -------
        bytes
            The start of the file.
        """
        ...

    def describe(self) -> str:
        """Return a short description for log messages."""
        ...

    def root_name(self) -> str:
        """Return the name of the image root folder itself.

        It names a session folder when the source is pointed straight at one.
        """
        ...


class LocalSource:
    """An image source in a folder on this computer.

    Parameters
    ----------
    root : str or Path
        The image root: a folder holding session folders, at any depth.
    """

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        if not self.root.is_dir():
            msg = f"{self.root} is not a folder"
            raise NotADirectoryError(msg)

    def _local(self, path: PurePosixPath) -> Path:
        return self.root.joinpath(*path.parts)

    def list_folder(
        self, folder: PurePosixPath
    ) -> tuple[list[PurePosixPath], list[FileInfo]]:
        """Return a folder's subfolders and files (see `ImageSource`).

        Parameters
        ----------
        folder : PurePosixPath
            Folder relative to the image root.

        Returns
        -------
        tuple of (list of PurePosixPath, list of FileInfo)
            Subfolders and files, each sorted by name.
        """
        folders: list[PurePosixPath] = []
        files: list[FileInfo] = []
        for entry in sorted(self._local(folder).iterdir()):
            relative = folder / entry.name
            try:
                info = entry.stat()
            except FileNotFoundError:
                continue  # vanished while listing
            if stat.S_ISDIR(info.st_mode):
                folders.append(relative)
            elif stat.S_ISREG(info.st_mode):
                files.append(FileInfo(relative, info.st_size, info.st_mtime))
        return folders, files

    def read_bytes(self, path: PurePosixPath) -> bytes:
        """Return a file's contents (see `ImageSource`).

        Parameters
        ----------
        path : PurePosixPath
            File path relative to the image root.

        Returns
        -------
        bytes
            The file's contents.
        """
        return self._local(path).read_bytes()

    def read_head(self, path: PurePosixPath, size: int) -> bytes:
        """Return the start of a file (see `ImageSource`).

        Parameters
        ----------
        path : PurePosixPath
            File path relative to the image root.
        size : int
            Number of bytes wanted.

        Returns
        -------
        bytes
            Up to `size` bytes from the start of the file.
        """
        with self._local(path).open("rb") as handle:
            return handle.read(size)

    def describe(self) -> str:
        """Return the local folder's path."""
        return str(self.root)

    def root_name(self) -> str:
        """Return the local folder's own name."""
        return self.root.resolve().name


def walk(
    source: ImageSource, folder: PurePosixPath = ROOT
) -> Iterator[tuple[PurePosixPath, list[FileInfo]]]:
    """Yield every folder under `folder` with its files, depth first, by name.

    Parameters
    ----------
    source : ImageSource
        Where to look.
    folder : PurePosixPath
        Where to start; the image root by default.

    Yields
    ------
    tuple of (PurePosixPath, list of FileInfo)
        A folder and the files directly inside it. A subfolder that vanishes
        before it is listed is skipped.
    """
    try:
        subfolders, files = source.list_folder(folder)
    except FileNotFoundError:
        if folder == ROOT:
            raise
        return
    yield folder, files
    for subfolder in subfolders:
        yield from walk(source, subfolder)
