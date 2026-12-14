"""Converting a whole image tree, folder by folder.

`convert_tree` finds the session folders in an image source, and for each one:

1. skips every light the conversion record says was ever converted, or found
   unusable (too few stars, say). A light is never converted twice, even if
   its ``.star`` file was deleted (after upload) or its folder's calibration
   files changed: the record exists to stop duplicate uploads to the AAVSO;
2. checks the folder's calibration frames against its lights (section 4 of
   ``docs/calibration.md``) and builds its masters, reusing the previous
   folder's masters when the files have the same checksums;
3. calibrates each remaining light and hands it to a frame processor, which
   returns the ``.star`` file's text;
4. writes the ``.star`` file under the output folder, in the same place as the
   light under the image root, and records it in this user's conversion record.

On a first run (an empty conversion record) only sessions from the last few
days are converted, unless the caller gives a `since` date. An empty record may
mean a new laptop whose record wasn't copied across, and converting every old
frame still on the telescope would only make starlists the AAVSO pipeline
rejects as duplicates.

A problem with one folder or one frame is reported and the run goes on with
the rest. A light the frame processor finds unusable (`FrameUnusableError`) is
recorded as such and not tried again; one that failed for another reason is
tried again next run. A light that is cut short (still being copied, or still
being written by the Origin) is skipped without being recorded, so the next run
picks it up.

Photometry is not done here: the frame processor does it
(`origin2sl.photometry.BandaidProcessor` in real runs). That keeps this module
testable without bandaid or a network connection.

A dry run (``dry_run=True``) does steps 1 and the first-run check only: it
lists the lights that would be converted, and reads, writes and records
nothing else.

With ``save_raw_to``, every complete file the run reads for a conversion (the
lights, dark, flat, bias and ``info.json``) is also saved there, in the
Origin's layout (`origin2sl.raw_copy`, D14). A file that can't be saved stops
the run before that light is converted or recorded.

A caller can follow the run (``progress``, called after each light it handles)
and stop it (``should_stop``, asked before each light). Stopping between
lights is safe: every light handled so far is recorded, and the next run
carries on with the rest (D11). The GUI uses both.
"""

from __future__ import annotations

import io
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path, PurePosixPath

import numpy as np
from astropy.io import fits

from origin2sl import __version__
from origin2sl.calibration import (
    CalibratedFrame,
    CalibrationError,
    Masters,
    SaturationSettings,
    build_masters,
    calibrate,
    check_calibration_headers,
)
from origin2sl.folders import (
    INFO_NAME,
    FolderError,
    SessionFolder,
    find_session_folders,
    fits_is_complete,
    read_header_cards,
)
from origin2sl.metadata import MetadataError, SessionInfo
from origin2sl.raw_copy import RawCopy
from origin2sl.record import (
    CONVERTED,
    UNUSABLE,
    CalibrationSet,
    ConversionRecord,
    frame_key,
    resolve_record_path,
    same_calibration,
    sha256,
)
from origin2sl.sources import ROOT, FileInfo, ImageSource

logger = logging.getLogger(__name__)

STAR_SUFFIX = ".star"

#: On a first run, only sessions this many days old or newer are converted.
FIRST_RUN_DAYS = 3

#: Bytes read from a light to find its camera ID: the Origin's headers are
#: a few 2880-byte blocks.
HEADER_READ = 2880 * 10
PARTIAL_SUFFIX = ".partial"


class FrameSkippedError(Exception):
    """A frame processor couldn't convert a frame, for a known reason.

    For example too few stars, or no plate solution. The run logs the reason
    without a traceback and goes on; the frame is tried again next run.
    """


class FrameUnusableError(FrameSkippedError):
    """The light itself can't give a starlist, such as too few stars (clouds).

    The run records it in the conversion record as unusable, so it is not
    tried again.
    """


@dataclass(frozen=True)
class CalibrationProfile:
    """Calibration settings that depend on the telescope and firmware.

    Attributes
    ----------
    saturation : SaturationSettings
        Raw saturation ceilings and margins (section 3.5).
    dark_ceiling : float
        Raw value at which a dark pixel is saturated.
    allow_scalar_pedestal : bool
        Whether the dark's median may stand in for a missing bias (3.4).
    """

    saturation: SaturationSettings
    dark_ceiling: float = 65535
    allow_scalar_pedestal: bool = True


#: Origin firmware 1.4.6084, 678 camera (the 2026 sample): every color clips at
#: the 16-bit ceiling.
ORIGIN_1_4 = CalibrationProfile(
    saturation=SaturationSettings(ceilings={"R": 65535, "G": 65535, "B": 65535})
)


@dataclass(frozen=True)
class FrameJob:
    """A calibrated light, ready for photometry.

    Attributes
    ----------
    folder : SessionFolder
        The light's session folder.
    light : FileInfo
        The light frame.
    header : astropy.io.fits.Header
        The light's FITS header.
    frame : CalibratedFrame
        The calibrated pixels and saturation ceiling.
    session : SessionInfo
        What the folder's ``info.json`` says; empty if it has none.
    """

    folder: SessionFolder
    light: FileInfo
    header: fits.Header
    frame: CalibratedFrame
    session: SessionInfo = field(default_factory=SessionInfo)


#: Turns a calibrated light into the text of its ``.star`` file.
FrameProcessor = Callable[[FrameJob], str]

#: Called after each light a run handles (converted, unusable, failed or cut
#: short), with the light's path.
Progress = Callable[[PurePosixPath], None]

#: Asked before each light; True stops the run there.
ShouldStop = Callable[[], bool]


@dataclass
class RunReport:
    """What a run did.

    Attributes
    ----------
    converted : list of PurePosixPath
        Lights converted in this run.
    would_convert : list of PurePosixPath
        In a dry run, the lights that would be converted.
    skipped : int
        Lights converted in an earlier run (never converted again).
    unusable : list of tuple of (PurePosixPath, str)
        Lights found unusable in this run, with the reason; recorded, so not
        tried again.
    skipped_unusable : int
        Lights found unusable in an earlier run.
    too_old : list of PurePosixPath
        Session folders older than the `since` date, left alone.
    since : datetime.date or None
        The cutoff used, if any.
    incomplete : list of PurePosixPath
        Lights cut short (still being copied or written); tried again next run.
    failed : list of tuple of (PurePosixPath, str)
        Lights that couldn't be converted, with the reason.
    folder_errors : list of str
        Folders that couldn't be converted at all, with the reason.
    warnings : list of str
        Quiet warnings, one per folder and kind (D3).
    raw : RawCopy or None
        What was saved, when the run saves raw files (``save_raw_to``).
    stopped : bool
        True if the run was asked to stop (``should_stop``) before the end.
    """

    converted: list[PurePosixPath] = field(default_factory=list)
    would_convert: list[PurePosixPath] = field(default_factory=list)
    skipped: int = 0
    unusable: list[tuple[PurePosixPath, str]] = field(default_factory=list)
    skipped_unusable: int = 0
    too_old: list[PurePosixPath] = field(default_factory=list)
    since: date | None = None
    incomplete: list[PurePosixPath] = field(default_factory=list)
    failed: list[tuple[PurePosixPath, str]] = field(default_factory=list)
    folder_errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    raw: RawCopy | None = None
    stopped: bool = False

    @property
    def ok(self) -> bool:
        """True if nothing failed and no folder had an error."""
        return not self.failed and not self.folder_errors


def output_path(folder: SessionFolder, light: FileInfo) -> PurePosixPath:
    """Return a light's ``.star`` file path, relative to the output folder.

    It mirrors the light's place under the image root. When the image root is
    the session folder itself, the folder's name is kept as the first level.
    """
    star = PurePosixPath(light.name).with_suffix(STAR_SUFFIX)
    base = PurePosixPath(folder.name) if folder.path == ROOT else folder.path
    return base / star


def write_atomically(path: Path, text: str) -> None:
    """Write a file so that it is never left half-written.

    The text goes to ``<name>.partial`` first, which is then renamed over
    `path`. An interrupted run leaves at most a ``.partial`` file, which the
    next run overwrites.

    Parameters
    ----------
    path : Path
        The file to write. Its folder is created if needed.
    text : str
        The contents.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + PARTIAL_SUFFIX)
    with partial.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    partial.replace(path)


def _read_fits(data: bytes) -> tuple[np.ndarray, fits.Header]:
    with fits.open(io.BytesIO(data)) as hdus:
        return np.asarray(hdus[0].data), hdus[0].header.copy()


@dataclass
class _LoadedMasters:
    key: tuple[str, ...]
    masters: Masters
    calibration: CalibrationSet
    headers: dict[str, fits.Header]


class _MastersCache:
    """Keeps the last folder's masters, reused when checksums match.

    One set of masters for a 3856x2180 frame is about 250 MB, so only one is
    kept. Consecutive folders from the same night often share their files.
    """

    def __init__(self) -> None:
        self._last: _LoadedMasters | None = None

    def load(
        self,
        source: ImageSource,
        folder: SessionFolder,
        profile: CalibrationProfile,
        raw: RawCopy | None = None,
    ) -> _LoadedMasters:
        contents = {"dark": source.read_bytes(folder.dark.path)}
        contents["flat"] = source.read_bytes(folder.flat.path)
        if folder.bias is not None:
            contents["bias"] = source.read_bytes(folder.bias.path)
        for role, data in contents.items():
            if not fits_is_complete(data):
                msg = f"{folder.path}: the {role} frame is cut short"
                raise FolderError(msg)
        if raw is not None:
            files = {"dark": folder.dark, "flat": folder.flat, "bias": folder.bias}
            for role, data in contents.items():
                raw.save(folder, files[role].name, data, files[role].mtime)
        checksums = {role: sha256(data) for role, data in contents.items()}
        calibration = CalibrationSet(
            dark=folder.dark, flat=folder.flat, bias=folder.bias, checksums=checksums
        )
        key = tuple(checksums.get(role, "") for role in ("dark", "flat", "bias"))
        if self._last is not None and self._last.key == key:
            logger.info("%s: same calibration files as the last folder", folder.path)
            self._last = _LoadedMasters(
                key, self._last.masters, calibration, self._last.headers
            )
            return self._last

        self._last = None  # free the old masters before building new ones
        arrays: dict[str, np.ndarray] = {}
        headers: dict[str, fits.Header] = {}
        for role, data in contents.items():
            arrays[role], headers[role] = _read_fits(data)
        dark_header = headers["dark"]
        masters = build_masters(
            dark=arrays["dark"],
            flat=arrays["flat"],
            bias=arrays.get("bias"),
            dark_iso=dark_header.get("ISOSPEED"),
            dark_exposure=dark_header.get("EXPTIME"),
            dark_ceiling=profile.dark_ceiling,
            allow_scalar_pedestal=profile.allow_scalar_pedestal,
        )
        self._last = _LoadedMasters(key, masters, calibration, headers)
        return self._last


def _warn_once(report: RunReport, seen: set[str], folder: SessionFolder, text: str):
    if text not in seen:
        seen.add(text)
        message = f"{folder.path}: {text}"
        logger.warning(message)
        report.warnings.append(message)


class _NotReadyError(Exception):
    """No light in the folder has a readable header yet."""


def _camera_id(source: ImageSource, folder: SessionFolder) -> str | None:
    """Return the folder's camera ID from a light's header.

    None if the header has no ``CAMERA`` keyword (old firmware). Raises
    `_NotReadyError` if no light's header can be read yet (still being copied).
    """
    for light in folder.lights:
        parsed = read_header_cards(source.read_head(light.path, HEADER_READ))
        if parsed is not None:
            return parsed[0].get("CAMERA") or None
    raise _NotReadyError


def _session_info(
    source: ImageSource, folder: SessionFolder, raw: RawCopy | None = None
) -> SessionInfo:
    """Read the folder's ``info.json`` (saving it too); empty if it is missing."""
    try:
        data = source.read_bytes(folder.path / INFO_NAME)
    except (FileNotFoundError, NotADirectoryError):
        return SessionInfo()
    if raw is not None:
        raw.save(folder, INFO_NAME, data, folder.info.mtime if folder.info else None)
    return SessionInfo.from_json(data)


def _convert_folder(
    source: ImageSource,
    folder: SessionFolder,
    output_root: Path,
    processor: FrameProcessor,
    record: ConversionRecord,
    profile: CalibrationProfile,
    cache: _MastersCache,
    report: RunReport,
    *,
    dry_run: bool = False,
    raw: RawCopy | None = None,
    progress: Progress | None = None,
    should_stop: ShouldStop | None = None,
) -> None:
    try:
        camera = _camera_id(source, folder)
    except _NotReadyError:
        logger.warning("%s: can't read a light's header yet; next run", folder.path)
        report.incomplete.extend(light.path for light in folder.lights)
        return
    current = CalibrationSet(
        dark=folder.dark, flat=folder.flat, bias=folder.bias, checksums={}
    )
    todo = []
    changed = 0
    for light in folder.lights:
        row = record.lookup(frame_key(camera, folder.name, light.name))
        if row is None:
            todo.append(light)
        elif row["outcome"] == UNUSABLE:
            report.skipped_unusable += 1
        else:
            report.skipped += 1
            if not same_calibration(row, current):
                changed += 1
    if changed:
        message = (
            f"{folder.path}: {changed} lights were converted with other "
            "calibration files; not converted again"
        )
        logger.warning(message)
        report.warnings.append(message)
    if not todo:
        logger.info("%s: all %d lights done before", folder.path, len(folder.lights))
        return

    if dry_run:
        logger.info("%s: %d lights would be converted", folder.path, len(todo))
        report.would_convert.extend(light.path for light in todo)
        return

    logger.info("%s: %d lights to convert", folder.path, len(todo))
    loaded = cache.load(source, folder, profile, raw)
    session = _session_info(source, folder, raw)
    seen: set[str] = set()
    headers_checked = False

    for number, light in enumerate(todo, start=1):
        if should_stop is not None and should_stop():
            report.stopped = True
            return
        try:
            try:
                data = source.read_bytes(light.path)
            except FileNotFoundError:
                report.failed.append((light.path, "vanished before it could be read"))
                continue
            if not fits_is_complete(data):
                logger.warning("%s: cut short, will try again next run", light.path)
                report.incomplete.append(light.path)
                continue
            if raw is not None:
                raw.save(folder, light.name, data, light.mtime)
            pixels, header = _read_fits(data)

            if not headers_checked:
                for text in check_calibration_headers(
                    header,
                    loaded.headers["dark"],
                    loaded.headers["flat"],
                    loaded.headers.get("bias"),
                ):
                    _warn_once(report, seen, folder, text)
                headers_checked = True

            pattern = header.get("BAYERPAT")
            if pattern is None:
                report.failed.append((light.path, "no BAYERPAT in the header"))
                continue
            try:
                frame = calibrate(
                    pixels,
                    loaded.masters,
                    pattern=str(pattern).strip(),
                    saturation=profile.saturation,
                    light_iso=header.get("ISOSPEED"),
                    light_exposure=header.get("EXPTIME"),
                )
            except CalibrationError as error:
                report.failed.append((light.path, str(error)))
                continue
            for text in frame.warnings:
                _warn_once(report, seen, folder, text)

            try:
                text = processor(FrameJob(folder, light, header, frame, session))
            except FrameUnusableError as error:
                logger.warning("%s: unusable, not tried again: %s", light.path, error)
                record.mark_done(
                    frame_key(camera, folder.name, light.name),
                    camera,
                    light,
                    loaded.calibration,
                    "",
                    outcome=UNUSABLE,
                    reason=str(error),
                )
                report.unusable.append((light.path, str(error)))
                continue
            except (FrameSkippedError, MetadataError) as error:
                logger.warning("%s: not converted: %s", light.path, error)
                report.failed.append((light.path, str(error)))
                continue
            except Exception as error:  # one bad frame mustn't stop the run
                logger.exception("%s: photometry failed", light.path)
                report.failed.append((light.path, f"{type(error).__name__}: {error}"))
                continue

            relative = output_path(folder, light)
            destination = output_root.joinpath(*relative.parts)
            write_atomically(destination, text)
            record.mark_done(
                frame_key(camera, folder.name, light.name),
                camera,
                light,
                loaded.calibration,
                str(destination),
                outcome=CONVERTED,
            )
            report.converted.append(light.path)
            logger.info("%s: converted (%d of %d)", light.path, number, len(todo))
        finally:
            if progress is not None:
                progress(light.path)


def convert_tree(
    source: ImageSource,
    output_root: str | Path,
    processor: FrameProcessor,
    *,
    profile: CalibrationProfile = ORIGIN_1_4,
    record: ConversionRecord | None = None,
    since: date | None = None,
    today: date | None = None,
    dry_run: bool = False,
    save_raw_to: str | Path | None = None,
    progress: Progress | None = None,
    should_stop: ShouldStop | None = None,
) -> RunReport:
    """Convert every light under `source` that isn't done yet.

    Parameters
    ----------
    source : ImageSource
        Where the Origin files are.
    output_root : str or Path
        Where the ``.star`` files go. The folder structure under the image
        root is copied here.
    processor : FrameProcessor
        Does the photometry: turns a `FrameJob` into ``.star`` text.
    profile : CalibrationProfile
        Telescope- and firmware-specific calibration settings.
    record : ConversionRecord or None
        The conversion record to use; by default this user's
        (`resolve_record_path`).
    since : datetime.date or None
        Leave alone session folders that started before this date. If None
        and the record is empty (a first run), it defaults to
        `FIRST_RUN_DAYS` days before `today`.
    today : datetime.date or None
        Today's date; for tests.
    dry_run : bool
        Only list the lights that would be converted (`RunReport.would_convert`);
        convert, write and record nothing.
    save_raw_to : str or Path or None
        Also save each complete file read for a conversion here, in the
        Origin's layout (`origin2sl.raw_copy`). Nothing is saved in a dry run.
    progress : callable or None
        Called with each light's path after the run handles it (converted,
        unusable, failed or cut short). Lights done in earlier runs aren't
        reported.
    should_stop : callable or None
        Asked before each light; when it returns True the run stops there,
        sets `RunReport.stopped`, and returns what it did.

    Returns
    -------
    RunReport
        What was converted, skipped, cut short or failed.

    Raises
    ------
    origin2sl.raw_copy.RawCopyError
        If a raw file couldn't be saved. Lights converted before it are
        recorded (and saved); the rest are left for the next run.
    """
    output_root = Path(output_root)
    report = RunReport()
    if save_raw_to is not None and not dry_run:
        report.raw = RawCopy(Path(save_raw_to))
    folders, errors = find_session_folders(source)
    for error in errors:
        logger.error("%s", error)
        report.folder_errors.append(str(error))
    if not folders and not errors:
        logger.warning("no session folders found under %s", source.describe())

    own_record = record is None
    if record is None:
        record = ConversionRecord(resolve_record_path(), __version__)
    cache = _MastersCache()
    try:
        if since is None and record.is_empty():
            since = (today or date.today()) - timedelta(days=FIRST_RUN_DAYS)
            message = (
                f"first run: the conversion record {record.path} is empty, so only "
                f"sessions from {since} on are converted. If this computer is "
                "replacing another, copy that computer's record here first; "
                "otherwise use --since to convert older sessions"
            )
            logger.warning(message)
            report.warnings.append(message)
        report.since = since
        for folder in folders:
            if report.stopped:
                break
            if since is not None and folder.session_date < since:
                logger.info("%s: before %s, left alone", folder.path, since)
                report.too_old.append(folder.path)
                continue
            try:
                _convert_folder(
                    source,
                    folder,
                    output_root,
                    processor,
                    record,
                    profile,
                    cache,
                    report,
                    dry_run=dry_run,
                    raw=report.raw,
                    progress=progress,
                    should_stop=should_stop,
                )
            except (FolderError, CalibrationError) as error:
                message = str(error)
                if not message.startswith(str(folder.path)):
                    message = f"{folder.path}: {message}"
                logger.error("%s", message)
                report.folder_errors.append(message)
            except FileNotFoundError as error:
                message = f"{folder.path}: a file vanished ({error.filename})"
                logger.error("%s", message)
                report.folder_errors.append(message)
    finally:
        if own_record:
            record.close()
    return report
