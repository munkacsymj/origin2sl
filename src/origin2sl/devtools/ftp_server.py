"""A local FTP server that stands in for the Origin's, for tests and manual runs.

It serves a folder tree read-only, with anonymous login, on this computer only
(127.0.0.1 by default). That lets origin2sl's FTP image source (Phase 2) be
built and tested without a telescope:

- in pytest, through the ``ftp_server`` fixture in ``tests/conftest.py``;
- by hand, against the sample tree::

      uv run python -m origin2sl.devtools.ftp_server /path/to/images --port 2121

It records every FTP command it receives, so a test can check that origin2sl
only ever lists and downloads (D9): `OriginFTPServer.unexpected_commands`
returns anything outside `READ_ONLY_COMMANDS`. Write commands are refused by
the server's permissions as well.

It can also make life harder, to test how the FTP source copes:

- ``throttle``: limit download speed in bytes per second, like slow Wi-Fi;
- ``faults``: make downloads fail partway through, like a Wi-Fi dropout, at
  once or after going silent (``stall_seconds``), like an Origin switched off.

It copies what Phase 2 found on a real Origin (``docs/ftp-test-server.md``):
anonymous login, a Unix-style ``LIST``, ``SIZE``, ``MDTM`` in UTC and
``REST``, and no ``MLSD`` or ``MLST`` (`ORIGIN_LACKS`).
"""

from __future__ import annotations

import argparse
import fnmatch
import logging
import signal
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable

#: FTP commands that only log in, look around, or download. Anything else
#: (STOR, DELE, MKD, RNFR, SITE, ...) would change something on the Origin,
#: which origin2sl must never do (D9). MLSD and MLST are read-only, so they stay
#: here, but the Origin lacks them (ORIGIN_LACKS): sending one gets a "500", not a
#: D9 violation.
READ_ONLY_COMMANDS = frozenset(
    {
        "USER", "PASS", "SYST", "FEAT", "OPTS", "HELP", "STAT", "NOOP", "QUIT",
        "PWD", "XPWD", "CWD", "XCWD", "CDUP",
        "TYPE", "MODE", "STRU", "PASV", "EPSV", "PORT", "EPRT",
        "LIST", "NLST", "MLSD", "MLST", "SIZE", "MDTM",
        "RETR", "REST", "ABOR",
    }
)  # fmt: skip

#: Commands pyftpdlib offers that the Origin's FTP server doesn't: it answers
#: them with "500 Unknown command" and leaves them out of FEAT (firmware
#: 1.4.6084). Not offering them keeps origin2sl from coming to depend on them.
ORIGIN_LACKS = frozenset({"MLSD", "MLST", "MFMT"})

#: pyftpdlib permissions for read-only access: change folder, list, read.
READ_ONLY_PERMISSIONS = "elr"


class SimulatedDropoutError(OSError):
    """Raised inside the server to cut a download short."""


@dataclass
class Faults:
    """Downloads to make fail partway through.

    Attributes
    ----------
    fail_after_bytes : int
        A matching download fails after sending this many bytes.
    files : str
        Which files fail: a glob matched against the file name, such as
        ``"Light0003.fits"`` or ``"*.fits"``.
    times : int
        How many downloads of each matching file fail before one succeeds.
        Lets a test check that a retry works.
    stall_seconds : float
        If above 0, the server goes silent for this long before the download
        fails, like an Origin switched off mid-transfer: no error, no closed
        connection, nothing at all. The whole server freezes, so new
        connections get no answer either until it ends.
    """

    fail_after_bytes: int
    files: str = "*"
    times: int = 1
    stall_seconds: float = 0.0

    def __post_init__(self) -> None:
        """Set up the per-file failure counts."""
        self._failures: dict[str, int] = {}
        self._lock = threading.Lock()

    def should_fail(self, path: str) -> bool:
        """Count a download of `path`, and tell whether it should fail."""
        if not fnmatch.fnmatch(Path(path).name, self.files):
            return False
        with self._lock:
            count = self._failures.get(path, 0)
            if count >= self.times:
                return False
            self._failures[path] = count + 1
            return True


class _FailingFile:
    """A file wrapper whose reads fail after a number of bytes."""

    def __init__(self, handle: Any, limit: int, stall_seconds: float = 0.0) -> None:
        self._handle = handle
        self._left = limit
        self._stall = stall_seconds
        self.name = handle.name
        self.closed = False

    def read(self, size: int = -1) -> bytes:
        if self._left <= 0:
            if self._stall > 0:
                # Blocks the server's only thread: everything goes quiet.
                time.sleep(self._stall)
            msg = "simulated Wi-Fi dropout"
            raise SimulatedDropoutError(msg)
        if size < 0 or size > self._left:
            size = self._left
        data = self._handle.read(size)
        self._left -= len(data)
        return data

    def seek(self, *args: Any) -> int:
        return self._handle.seek(*args)

    def tell(self) -> int:
        return self._handle.tell()

    def fileno(self) -> int:
        return self._handle.fileno()

    def close(self) -> None:
        self.closed = True
        self._handle.close()


class OriginFTPServer:
    """A read-only, anonymous FTP server for a folder tree, run in a thread.

    Use it as a context manager::

        with OriginFTPServer(root) as server:
            ftp = ftplib.FTP()
            ftp.connect(server.host, server.port)
            ftp.login()

    Parameters
    ----------
    root : str or Path
        The folder to serve as ``/``.
    host : str
        Address to listen on. The default, 127.0.0.1, is reachable from this
        computer only.
    port : int
        Port to listen on; 0 picks a free one.
    throttle : int or None
        Maximum download speed in bytes per second, or None for no limit.
    faults : Faults or None
        Downloads to make fail partway through.
    """

    def __init__(
        self,
        root: str | Path,
        host: str = "127.0.0.1",
        port: int = 0,
        *,
        throttle: int | None = None,
        faults: Faults | None = None,
    ) -> None:
        try:
            from pyftpdlib.authorizers import DummyAuthorizer
            from pyftpdlib.filesystems import AbstractedFS
            from pyftpdlib.handlers import FTPHandler, ThrottledDTPHandler
            from pyftpdlib.ioloop import IOLoop
            from pyftpdlib.servers import FTPServer
        except ImportError as error:  # pragma: no cover
            msg = "the test FTP server needs pyftpdlib: run 'uv sync'"
            raise ImportError(msg) from error

        self.root = Path(root).resolve()
        if not self.root.is_dir():
            msg = f"{self.root} is not a folder"
            raise NotADirectoryError(msg)
        self.commands: list[tuple[str, str]] = []
        self._commands_lock = threading.Lock()
        server = self

        authorizer = DummyAuthorizer()
        authorizer.add_anonymous(str(self.root), perm=READ_ONLY_PERMISSIONS)

        class _FS(AbstractedFS):
            def open(self, filename: str, mode: str) -> Any:
                handle = super().open(filename, mode)
                if faults is not None and "r" in mode:
                    relative = Path(filename).resolve().relative_to(server.root)
                    if faults.should_fail(relative.as_posix()):
                        return _FailingFile(
                            handle, faults.fail_after_bytes, faults.stall_seconds
                        )
                return handle

        class _Handler(FTPHandler):
            abstracted_fs = _FS
            use_sendfile = False  # so throttling and faults see every byte
            banner = "origin2sl test FTP server ready."

            def pre_process_command(self, line: str, cmd: str, arg: str) -> None:
                with server._commands_lock:
                    server.commands.append((cmd, arg))
                super().pre_process_command(line, cmd, arg)

        _Handler.authorizer = authorizer
        _Handler.proto_cmds = {
            cmd: info
            for cmd, info in FTPHandler.proto_cmds.items()
            if cmd not in ORIGIN_LACKS
        }
        if throttle is not None:

            class _DTP(ThrottledDTPHandler):
                write_limit = throttle

            _Handler.dtp_handler = _DTP

        # Each server gets its own I/O loop. pyftpdlib's default is one loop
        # shared by every server in the process, so the thread of one server
        # would handle (and on Linux close) another server's sockets, and
        # stopping one server would close them all.
        self._server = FTPServer((host, port), _Handler, ioloop=IOLoop())
        self.host, self.port = self._server.socket.getsockname()[:2]
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        """The server's address, such as ``ftp://127.0.0.1:2121/``."""
        return f"ftp://{self.host}:{self.port}/"

    def start(self) -> OriginFTPServer:
        """Start serving in a background thread."""
        self._thread = threading.Thread(
            target=self._serve, name="origin2sl-test-ftp", daemon=True
        )
        self._thread.start()
        return self

    def _serve(self) -> None:
        # Poll pyftpdlib's I/O loop directly, so stop() can end it from
        # another thread (serve_forever would also log on every poll).
        while not self._stop.is_set():
            self._server.ioloop.loop(timeout=0.01, blocking=False)
        self._server.close_all()

    def stop(self) -> None:
        """Stop serving and close every connection."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
            self._thread = None

    def __enter__(self) -> OriginFTPServer:
        """Start the server for a ``with`` block."""
        return self.start()

    def __exit__(self, *exc_info: object) -> None:
        """Stop the server at the end of a ``with`` block."""
        self.stop()

    def unexpected_commands(
        self, allowed: Iterable[str] = READ_ONLY_COMMANDS
    ) -> list[tuple[str, str]]:
        """Return every command received that isn't in `allowed`.

        Parameters
        ----------
        allowed : iterable of str
            Commands that are fine; by default `READ_ONLY_COMMANDS`.

        Returns
        -------
        list of tuple of (str, str)
            The command and its argument, in the order received.
        """
        allowed = set(allowed)
        with self._commands_lock:
            return [(cmd, arg) for cmd, arg in self.commands if cmd not in allowed]


def _raise_interrupt(signum: int, frame: object) -> None:
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> None:
    """Serve a folder tree until interrupted (Ctrl+C or SIGTERM)."""
    parser = argparse.ArgumentParser(
        prog="python -m origin2sl.devtools.ftp_server",
        description="Serve a folder tree read-only over FTP, like an Origin.",
    )
    parser.add_argument("root", type=Path, help="folder to serve")
    parser.add_argument("--host", default="127.0.0.1", help="default: 127.0.0.1")
    parser.add_argument("--port", type=int, default=2121, help="default: 2121")
    parser.add_argument(
        "--throttle",
        type=int,
        metavar="KB_PER_S",
        help="limit download speed, in kilobytes per second",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    throttle = args.throttle * 1024 if args.throttle else None
    server = OriginFTPServer(args.root, args.host, args.port, throttle=throttle)
    print(f"Serving {server.root} at {server.url} (anonymous, read-only).")
    print("Press Ctrl+C to stop.", flush=True)
    signal.signal(signal.SIGTERM, _raise_interrupt)
    server.start()
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
        unexpected = server.unexpected_commands()
        print(f"Stopped. {len(server.commands)} commands received.")
        if unexpected:
            print("Commands outside the read-only set:")
            for cmd, arg in unexpected:
                print(f"  {cmd} {arg}")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
