"""The FTP image source: reading Origin files straight from the telescope.

`FTPSource` has the same five methods as `origin2sl.sources.LocalSource`, so
the rest of origin2sl works with it unchanged. It follows what Phase 2 found on
a real Origin (``docs/ftp-test-server.md``, "What the real Origin does"):

- anonymous login; the images are under ``/Astrophotography``, which is where
  a source starts when its address names no folder. Starting at ``/`` would
  also walk ``/Calibration``, whose camera folders aren't session folders;
- folders are listed with ``LIST`` (the Origin has no ``MLSD``), and each
  file's exact time comes from ``MDTM``, in UTC;
- files are read into memory. A download that breaks is resumed where it
  stopped (``REST``);
- an Origin switched off mid-transfer may close the connection, or may just go
  silent. So every network read has a time limit (`TIMEOUT`), and a lost
  connection is retried for up to `RETRY_FOR` seconds (10 minutes), enough for
  the Origin to restart. After that, `SourceUnavailableError` stops the run;
  nothing is recorded for lights not yet converted, so the next run carries on.

It never changes anything on the Origin (D9): the FTP client refuses to send any
command but logging in, moving between folders, listing and downloading
(`ALLOWED_COMMANDS`).
"""

from __future__ import annotations

import calendar
import contextlib
import errno
import ftplib
import logging
import time
from collections.abc import Callable
from pathlib import PurePosixPath
from types import TracebackType
from typing import TypeVar
from urllib.parse import unquote, urlsplit

from origin2sl.sources import ROOT, FileInfo, SourceUnavailableError

logger = logging.getLogger(__name__)

#: The only FTP commands origin2sl sends: logging in, moving between folders,
#: listing and downloading (D9). Anything else is refused before it is sent.
ALLOWED_COMMANDS = frozenset(
    {
        "USER", "PASS", "SYST", "FEAT", "NOOP", "QUIT",
        "PWD", "CWD", "CDUP",
        "TYPE", "PASV", "EPSV",
        "LIST", "NLST", "SIZE", "MDTM",
        "REST", "RETR", "ABOR",
    }
)  # fmt: skip

#: Where the Origin keeps its session folders; used when an address names none.
DEFAULT_FOLDER = "/Astrophotography"

#: The usual FTP port.
DEFAULT_PORT = 21

#: Seconds to wait for any answer or data before deciding the connection is
#: lost. The Origin can go silent when switched off, rather than disconnecting.
TIMEOUT = 30.0

#: Seconds to keep retrying a lost connection before giving up. A restarting
#: Origin has served files again after about 75 s, but also taken more than
#: 3 minutes (power-button tests, docs/ftp-test-server.md). Waiting longer
#: costs nothing when it comes back sooner.
RETRY_FOR = 600.0

#: Seconds between attempts to reconnect.
RETRY_DELAY = 10.0

#: While retrying, how often to say it is still trying.
_STILL_TRYING_EVERY = 60.0

_BLOCK = 64 * 1024

#: Errors that may go away if we reconnect: timeouts, refused or reset
#: connections, a name not found while the Origin restarts, and FTP's own
#: "try again later" (4xx) replies.
_TRANSIENT = (
    OSError,
    EOFError,
    ftplib.error_temp,
    ftplib.error_reply,
    ftplib.error_proto,
)

_T = TypeVar("_T")


class ForbiddenCommandError(PermissionError):
    """An FTP command that could change something on the Origin (D9)."""


class _ReadOnlyFTP(ftplib.FTP):
    """An `ftplib.FTP` that refuses every command not in `ALLOWED_COMMANDS`."""

    def putcmd(self, line: str) -> None:
        """Send one command, unless it could change something (D9).

        Parameters
        ----------
        line : str
            The command line, such as ``RETR Light0001.fits``.

        Raises
        ------
        ForbiddenCommandError
            If the command isn't in `ALLOWED_COMMANDS`. Nothing is sent.
        """
        verb = line.split(" ", 1)[0].upper()
        if verb not in ALLOWED_COMMANDS:
            msg = f"refusing to send {verb!r}: origin2sl never changes the Origin"
            raise ForbiddenCommandError(msg)
        super().putcmd(line)


def _duration(seconds: float) -> str:
    """Write a duration for people: ``"10 min"``, ``"45 s"``, ``"0.3 s"``."""
    if seconds >= 60:
        return f"{seconds / 60:.0f} min"
    if seconds >= 10:
        return f"{seconds:.0f} s"
    return f"{seconds:.1f} s"


def parse_ftp_url(url: str) -> tuple[str, int, str]:
    """Split an address such as ``ftp://origin.local/Astrophotography``.

    Parameters
    ----------
    url : str
        An ``ftp://`` address. Without a folder (``ftp://origin.local``), the
        folder is `DEFAULT_FOLDER`.

    Returns
    -------
    tuple of (str, int, str)
        The host name, the port and the folder (an absolute path).

    Raises
    ------
    ValueError
        If it isn't an ``ftp://`` address with a host name, or it has a user
        name or password (the Origin uses anonymous login).
    """
    parts = urlsplit(url)
    if parts.scheme.lower() != "ftp" or not parts.hostname:
        msg = f"{url!r} is not an address like ftp://origin.local"
        raise ValueError(msg)
    if parts.username or parts.password:
        msg = "leave the user name out of the address: the Origin's login is anonymous"
        raise ValueError(msg)
    try:
        port = parts.port or DEFAULT_PORT
    except ValueError as error:
        msg = f"{url!r} has a bad port number"
        raise ValueError(msg) from error
    folder = unquote(parts.path).rstrip("/") or DEFAULT_FOLDER
    return parts.hostname, port, folder


def parse_list_line(line: str) -> tuple[str, str, int] | None:
    """Read one line of a Unix-style ``LIST`` reply.

    Parameters
    ----------
    line : str
        Such as ``-rw-rw-r--  1 1000  1001  16819200 Jun 17 01:39 Light0001.fits``.

    Returns
    -------
    tuple of (str, str, int) or None
        The kind (``"d"`` for a folder, ``"-"`` for a file), the name and the
        size in bytes; None for anything else (links, ``.`` and ``..``, lines
        that don't parse).
    """
    parts = line.split(None, 8)
    if len(parts) < 9 or parts[0][:1] not in ("d", "-"):
        return None
    try:
        size = int(parts[4])
    except ValueError:
        return None
    name = parts[8]
    if name in (".", ".."):
        return None
    return parts[0][0], name, size


def parse_mdtm(reply: str) -> float:
    """Turn an ``MDTM`` reply into seconds since 1970-01-01 UTC.

    Parameters
    ----------
    reply : str
        Such as ``213 20260617013929`` or ``213 20260617013929.123``.

    Returns
    -------
    float
        The time; FTP gives it in UTC.
    """
    value = reply.split()[1]
    seconds, _, fraction = value.partition(".")
    whole = calendar.timegm(time.strptime(seconds, "%Y%m%d%H%M%S"))
    return whole + (float(f"0.{fraction}") if fraction else 0.0)


class FTPSource:
    """An image source on an FTP server, such as the Origin's.

    Use `from_url` to make one from an address. It connects at once, so a
    wrong address or a switched-off Origin is reported straight away. Close it
    when done (or use it in a ``with`` block).

    Parameters
    ----------
    host : str
        The server's name or address, such as ``origin.local``.
    folder : str
        The image root on the server: an absolute path, by default
        `DEFAULT_FOLDER`.
    port : int
        The server's port.
    timeout : float or None
        Seconds to wait for an answer or data; by default `TIMEOUT`.
    retry_for : float or None
        Seconds to keep retrying a lost connection; by default `RETRY_FOR`.
    retry_delay : float or None
        Seconds between reconnection attempts; by default `RETRY_DELAY`.

    Raises
    ------
    SourceUnavailableError
        If the server can't be reached or refuses the login.
    NotADirectoryError
        If `folder` isn't a folder on the server.
    """

    def __init__(
        self,
        host: str,
        folder: str = DEFAULT_FOLDER,
        port: int = DEFAULT_PORT,
        *,
        timeout: float | None = None,
        retry_for: float | None = None,
        retry_delay: float | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.folder = PurePosixPath("/", folder)
        self.timeout = TIMEOUT if timeout is None else timeout
        self.retry_for = RETRY_FOR if retry_for is None else retry_for
        self.retry_delay = RETRY_DELAY if retry_delay is None else retry_delay
        self._ftp: _ReadOnlyFTP | None = None
        try:
            ftp = self._connect()
            ftp.cwd(str(self.folder))
        except ftplib.error_perm as error:
            self.close()
            if str(error).startswith("550"):
                msg = f"{self.describe()} is not a folder on the FTP server"
                raise NotADirectoryError(msg) from error
            msg = f"{self.describe()}: the FTP server refused: {error}"
            raise SourceUnavailableError(msg) from error
        except _TRANSIENT as error:
            self.close()
            msg = (
                f"can't reach {self.host}: {error}. Is the Origin switched on, and "
                "is this computer on the same Wi-Fi?"
            )
            raise SourceUnavailableError(msg) from error

    @classmethod
    def from_url(cls, url: str, **options: float) -> FTPSource:
        """Make a source from an address such as ``ftp://origin.local``.

        Parameters
        ----------
        url : str
            The address (`parse_ftp_url`).
        **options : float
            ``timeout``, ``retry_for`` or ``retry_delay``.

        Returns
        -------
        FTPSource
            A connected source.
        """
        host, port, folder = parse_ftp_url(url)
        return cls(host, folder, port, **options)

    # The five methods of an image source (origin2sl.sources.ImageSource).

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
            Subfolders and files, each sorted by name. A file that vanishes
            while the folder is listed is left out.

        Raises
        ------
        FileNotFoundError
            If the folder isn't there.
        """
        remote = self._remote(folder)

        def attempt(ftp: _ReadOnlyFTP) -> tuple[list[PurePosixPath], list[FileInfo]]:
            # CWD then a bare LIST: a name given to LIST can be mistaken for
            # options, and some servers handle spaces in it badly.
            ftp.cwd(remote)
            lines: list[str] = []
            ftp.retrlines("LIST", lines.append)
            entries = sorted(e for e in map(parse_list_line, lines) if e is not None)
            folders = sorted(folder / name for kind, name, _ in entries if kind == "d")
            files = []
            for kind, name, size in sorted(entries, key=lambda e: e[1]):
                if kind != "-":
                    continue
                try:
                    mtime = parse_mdtm(ftp.sendcmd(f"MDTM {remote}/{name}"))
                except ftplib.error_perm as error:
                    if str(error).startswith("550"):
                        continue  # vanished while listing
                    raise
                files.append(FileInfo(folder / name, size, mtime))
            return folders, files

        return self._retrying(f"listing {remote}", attempt)

    def read_bytes(self, path: PurePosixPath) -> bytes:
        """Return a file's contents (see `ImageSource`).

        A download that breaks is resumed where it stopped.

        Parameters
        ----------
        path : PurePosixPath
            File path relative to the image root.

        Returns
        -------
        bytes
            The file's contents.

        Raises
        ------
        FileNotFoundError
            If the file isn't there.
        SourceUnavailableError
            If the server stays out of reach for `retry_for` seconds.
        """
        remote = self._remote(path)
        data = bytearray()

        def attempt(ftp: _ReadOnlyFTP) -> bytes:
            ftp.voidcmd("TYPE I")
            if data:
                logger.info("%s: resuming at byte %d", remote, len(data))
            with ftp.transfercmd(f"RETR {remote}", len(data) or None) as conn:
                while chunk := conn.recv(_BLOCK):
                    data.extend(chunk)
            ftp.voidresp()
            return bytes(data)

        return self._retrying(f"downloading {remote}", attempt, lambda: len(data))

    def read_head(self, path: PurePosixPath, size: int) -> bytes:
        """Return the start of a file (see `ImageSource`).

        Only the first `size` bytes are downloaded, then the transfer is cut.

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

        Raises
        ------
        FileNotFoundError
            If the file isn't there.
        """
        remote = self._remote(path)

        def attempt(ftp: _ReadOnlyFTP) -> bytes:
            ftp.voidcmd("TYPE I")
            data = bytearray()
            with ftp.transfercmd(f"RETR {remote}") as conn:
                while len(data) < size and (
                    chunk := conn.recv(min(_BLOCK, size - len(data)))
                ):
                    data.extend(chunk)
            # 226 if the whole file was sent; usually 426 ("transfer aborted")
            # after we cut it short. Either way the control connection is
            # ready for the next command.
            with contextlib.suppress(ftplib.error_temp):
                ftp.voidresp()
            return bytes(data)

        return self._retrying(f"reading the start of {remote}", attempt)

    def describe(self) -> str:
        """Return the source's address, such as ``ftp://origin.local/Astrophotography``."""
        port = "" if self.port == DEFAULT_PORT else f":{self.port}"
        return f"ftp://{self.host}{port}{self.folder}"

    def root_name(self) -> str:
        """Return the name of the image root folder on the server."""
        return self.folder.name or self.host

    # Connection handling.

    def close(self) -> None:
        """Close the connection. Safe to call more than once."""
        ftp, self._ftp = self._ftp, None
        if ftp is None:
            return
        try:
            ftp.quit()
        except (*_TRANSIENT, ftplib.Error):
            ftp.close()

    def __enter__(self) -> FTPSource:
        """Use the source in a ``with`` block, which closes it at the end."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the connection at the end of a ``with`` block."""
        self.close()

    def _remote(self, path: PurePosixPath) -> str:
        if path == ROOT:
            return str(self.folder)
        return str(self.folder.joinpath(*path.parts))

    def _connect(self) -> _ReadOnlyFTP:
        ftp = _ReadOnlyFTP(timeout=self.timeout)
        try:
            ftp.connect(self.host, self.port)
            ftp.login()  # anonymous
        except BaseException:
            ftp.close()
            raise
        self._ftp = ftp
        return ftp

    def _drop(self) -> None:
        """Forget a broken connection, without waiting for it to say goodbye."""
        ftp, self._ftp = self._ftp, None
        if ftp is not None:
            ftp.close()

    def _retrying(
        self,
        what: str,
        attempt: Callable[[_ReadOnlyFTP], _T],
        progress: Callable[[], int] = lambda: 0,
    ) -> _T:
        """Run `attempt`, reconnecting and trying again while errors pass.

        Gives up when `retry_for` seconds go by without success or progress
        (more bytes downloaded). A "550" reply (no such file or folder)
        isn't retried.
        """
        deadline: float | None = None
        next_note = 0.0
        done = progress()
        while True:
            try:
                ftp = self._ftp or self._connect()
                return attempt(ftp)
            except ftplib.error_perm as error:
                if str(error).startswith("550"):
                    raise FileNotFoundError(errno.ENOENT, str(error), what) from error
                msg = f"{what}: the FTP server refused: {error}"
                raise SourceUnavailableError(msg) from error
            except (FileNotFoundError, SourceUnavailableError, ForbiddenCommandError):
                raise
            except _TRANSIENT as error:
                self._drop()
                now = time.monotonic()
                reason = str(error) or type(error).__name__
                if progress() > done or deadline is None:
                    # A new loss of contact: say so once.
                    done = progress()
                    deadline = now + self.retry_for
                    next_note = now + _STILL_TRYING_EVERY
                    logger.warning(
                        "%s: connection lost (%s); trying again every %.0f s "
                        "for up to %s",
                        what,
                        reason,
                        self.retry_delay,
                        _duration(self.retry_for),
                    )
                elif now >= deadline:
                    msg = (
                        f"lost contact with {self.host} while {what}, and it didn't "
                        f"come back within {_duration(self.retry_for)} ({reason})"
                    )
                    raise SourceUnavailableError(msg) from error
                elif now >= next_note:
                    # Then only now and then, not on every try.
                    next_note = now + _STILL_TRYING_EVERY
                    logger.warning(
                        "still can't reach %s (%s); giving up in %s",
                        self.host,
                        reason,
                        _duration(deadline - now),
                    )
                else:
                    logger.debug("%s: still failing (%s)", what, reason)
                time.sleep(self.retry_delay)
