"""Shared helpers: small synthetic Origin session folders on disk."""

from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits

SHAPE = (8, 12)
PEDESTAL = 5000
SKY = 800
FLAT_LEVEL = 20000


def write_fits(
    path: Path, data: np.ndarray, camera: str = "Origin678C-test", **header
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    hdu = fits.PrimaryHDU(np.asarray(data, dtype=np.uint16))
    hdu.header["BAYERPAT"] = "GBRG"
    hdu.header["CAMERA"] = camera
    for key, value in header.items():
        hdu.header[key] = value
    hdu.writeto(path)
    return path


def make_session(
    folder: Path,
    *,
    hot: dict[tuple[int, int], int] | None = None,
    lights: int = 3,
    bias: bool = True,
    dark: bool = True,
    flat: bool = True,
    camera: str = "Origin678C-test",
) -> Path:
    """Write a session folder whose lights calibrate to exactly SKY.

    `hot` maps pixel to dark signal at ISO 500; the ISO 100 lights carry a
    fifth of it.
    """
    hot = hot if hot is not None else {(2, 3): 1000}
    signal = np.zeros(SHAPE)
    for pixel, value in hot.items():
        signal[pixel] = value
    base = np.full(SHAPE, PEDESTAL)
    if bias:
        write_fits(
            folder / "bias0003.fits", base, camera, IMAGETYP="BIAS", ISOSPEED=500
        )
    if dark:
        write_fits(
            folder / "dark0003.fits",
            base + signal,
            camera,
            IMAGETYP="DARK",
            ISOSPEED=500,
            EXPTIME=10.0,
        )
    if flat:
        write_fits(
            folder / "flat.fits",
            base + FLAT_LEVEL,
            camera,
            IMAGETYP="FLAT",
            ISOSPEED=100,
        )
    for n in range(1, lights + 1):
        write_fits(
            folder / f"Light{n:04d}.fits",
            base + signal * 0.2 + SKY,
            camera,
            IMAGETYP="LIGHT",
            ISOSPEED=100,
            EXPTIME=10.0,
        )
    (folder / "info.json").write_text("{}")
    return folder


@pytest.fixture
def image_root(tmp_path):
    """An image root holding two session folders with different darks."""
    root = tmp_path / "origin"
    make_session(root / "night" / "Target_20-43-40", hot={(2, 3): 1000})
    make_session(root / "night" / "Target_21-40-36", hot={(5, 7): 2000})
    return root


@pytest.fixture
def make_ftp_server():
    """Start test FTP servers for a test; all are stopped afterwards.

    Call it with a folder to serve, plus any `OriginFTPServer` options
    (``throttle``, ``faults``).
    """
    from origin2sl.devtools.ftp_server import OriginFTPServer

    servers = []

    def make(root, **options):
        server = OriginFTPServer(root, **options).start()
        servers.append(server)
        return server

    yield make
    for server in servers:
        server.stop()


@pytest.fixture
def origin_ftp_root(tmp_path):
    """A tree laid out like the Origin's FTP server (docs/ftp-test-server.md).

    Session folders sit in ``Astrophotography/``. ``Calibration/`` holds one
    folder per camera with the Origin's library of calibration frames (many
    darks and biases, no flat), plus folders that aren't images at all.
    """
    root = tmp_path / "origin_ftp"
    photos = root / "Astrophotography"
    make_session(photos / "Target_2026-08-29_20-43-40", hot={(2, 3): 1000})
    make_session(photos / "Target_2026-08-29_21-40-36", hot={(5, 7): 2000})
    camera = root / "Calibration" / "Origin678C-test"
    base = np.full(SHAPE, PEDESTAL)
    for n in (1, 2):
        write_fits(camera / f"bias000{n}.fits", base, IMAGETYP="BIAS")
        write_fits(camera / f"dark000{n}.fits", base, IMAGETYP="DARK")
        (camera / f"dark000{n}.json").write_text("{}")
    (camera / "Original").mkdir()
    (root / "Calibration" / "Collimation").mkdir()
    return root


@pytest.fixture
def ftp_server(make_ftp_server, origin_ftp_root):
    """A test FTP server serving the Origin-like `origin_ftp_root` tree."""
    return make_ftp_server(origin_ftp_root)
