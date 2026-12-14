"""Command-line interface for origin2sl.

Commands:

- ``origin2sl convert ORIGIN_ROOT -o OUTPUT``: convert every new light under
  ORIGIN_ROOT (a folder, or the Origin itself as ``ftp://origin.local``) into a
  ``.star`` file under OUTPUT.
- ``origin2sl init-config --observer XYZ``: write a starting settings file.
- ``origin2sl paths``: show where the settings file and the conversion record
  are.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from datetime import date
from pathlib import Path

import click

from origin2sl import __version__
from origin2sl.config import (
    CONFIG_ENV,
    ConfigError,
    UserConfig,
    load_config,
    resolve_config_path,
    write_config_template,
)
from origin2sl.ftp_source import FTPSource, parse_ftp_url
from origin2sl.raw_copy import RawCopyError
from origin2sl.record import (
    CONVERTED,
    RECORD_ENV,
    UNUSABLE,
    ConversionRecord,
    resolve_record_path,
)
from origin2sl.runner import (
    FrameProcessor,
    Progress,
    RunReport,
    ShouldStop,
    convert_tree,
)
from origin2sl.sources import ImageSource, LocalSource, SourceUnavailableError

#: The log file written in the output folder, unless ``--log-file`` says
#: otherwise. Each run is appended.
LOG_NAME = "origin2sl.log"

#: Logger for the end-of-run summary, which goes to the log file only.
SUMMARY_LOGGER = "origin2sl.summary"

#: How many failed lights the summary names; the log has them all.
SHOW_FAILED = 10

_LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


class ConsoleFilter(logging.Filter):
    """Show origin2sl's own progress; from other packages, only warnings.

    Parameters
    ----------
    verbose : bool
        Show everything instead.
    """

    def __init__(self, verbose: bool) -> None:
        super().__init__()
        self.verbose = verbose

    def filter(self, record: logging.LogRecord) -> bool:
        """Return whether to show `record`.

        Parameters
        ----------
        record : logging.LogRecord
            The message.

        Returns
        -------
        bool
            True to show it.
        """
        if record.name == SUMMARY_LOGGER:
            return False  # the console gets the summary from click.echo
        if self.verbose or record.levelno >= logging.WARNING:
            return True
        return record.name.startswith("origin2sl")


class ConsoleFormatter(logging.Formatter):
    """Leave tracebacks out on screen; the log file keeps them."""

    def format(self, record: logging.LogRecord) -> str:
        """Return `record` as text, without its traceback.

        Parameters
        ----------
        record : logging.LogRecord
            The message.

        Returns
        -------
        str
            The text.
        """
        if not record.exc_info:
            return super().format(record)
        saved = record.exc_info, record.exc_text
        record.exc_info = record.exc_text = None
        try:
            return super().format(record)
        finally:
            record.exc_info, record.exc_text = saved


@contextmanager
def log_to(
    log_file: Path | None,
    verbose: bool = False,
    *,
    console: bool = True,
    extra: tuple[logging.Handler, ...] = (),
) -> Iterator[None]:
    """Send log messages to the console and, if given, to `log_file`.

    Parameters
    ----------
    log_file : Path or None
        The log file to append to; None for none.
    verbose : bool
        Show every message on the console, other packages' included.
    console : bool
        Whether to show messages on the console (the GUI doesn't).
    extra : tuple of logging.Handler
        More handlers, such as the GUI's message area.
    """
    root = logging.getLogger()
    old_level = root.level
    handlers: list[logging.Handler] = list(extra)
    if console:
        to_console = logging.StreamHandler()
        to_console.setFormatter(ConsoleFormatter("%(levelname)s: %(message)s"))
        to_console.addFilter(ConsoleFilter(verbose))
        handlers.append(to_console)
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        to_file = logging.FileHandler(log_file, encoding="utf-8")
        to_file.setFormatter(logging.Formatter(_LOG_FORMAT))
        handlers.append(to_file)
    for handler in handlers:
        root.addHandler(handler)
    root.setLevel(logging.INFO)
    try:
        yield
    finally:
        for handler in handlers:
            root.removeHandler(handler)
            handler.close()
        root.setLevel(old_level)


def make_processor(config: UserConfig) -> FrameProcessor:
    """Return the frame processor for a real run (bandaid photometry).

    Tests replace this function to run without bandaid or a network.
    """
    from origin2sl.photometry import BandaidProcessor

    return BandaidProcessor(config)


def _no_photometry(job: object) -> str:
    """Stand in for photometry in a dry run, which never calls it."""
    raise AssertionError("a dry run doesn't photometer")


def _load_config(path: Path | None) -> UserConfig:
    try:
        return load_config(path)
    except ConfigError as error:
        raise click.ClickException(str(error)) from error


def summary_lines(report: RunReport, output_root: Path, dry_run: bool) -> list[str]:
    """Return the end-of-run summary, one line per item, in plain words.

    Parameters
    ----------
    report : RunReport
        What the run did.
    output_root : Path
        Where the ``.star`` files went.
    dry_run : bool
        Whether it was a dry run.

    Returns
    -------
    list of str
        The summary's lines.
    """
    lines = []
    if dry_run:
        lines.append(f"Dry run: {len(report.would_convert)} lights would be converted.")
        lines.extend(f"  {path}" for path in report.would_convert)
    else:
        lines.append(f"Converted {len(report.converted)} lights.")
    if report.stopped:
        lines.append(
            "Stopped before the end, as asked. Every light handled so far is "
            "recorded; run again to carry on with the rest."
        )
    if report.skipped:
        lines.append(f"{report.skipped} lights were converted in earlier runs.")
    if report.skipped_unusable:
        lines.append(
            f"{report.skipped_unusable} lights were found unusable in earlier runs."
        )
    if report.too_old:
        lines.append(
            f"{len(report.too_old)} session folders from before {report.since} "
            "were left alone (use --since to convert them)."
        )
    if report.incomplete:
        lines.append(
            f"{len(report.incomplete)} lights look unfinished (still being "
            "copied or written?); they will be tried again next run."
        )
    if report.unusable:
        lines.append(
            f"{len(report.unusable)} lights were unusable (too few stars, no plate "
            "solution, ...); they won't be tried again:"
        )
        lines.extend(f"  {path}: {why}" for path, why in report.unusable[:SHOW_FAILED])
        if len(report.unusable) > SHOW_FAILED:
            lines.append(f"  ... and {len(report.unusable) - SHOW_FAILED} more")
    if report.failed:
        lines.append(f"{len(report.failed)} lights couldn't be converted:")
        lines.extend(f"  {path}: {why}" for path, why in report.failed[:SHOW_FAILED])
        if len(report.failed) > SHOW_FAILED:
            lines.append(f"  ... and {len(report.failed) - SHOW_FAILED} more")
        lines.append("  They will be tried again next run.")
    if report.folder_errors:
        lines.append(f"{len(report.folder_errors)} session folders couldn't be used:")
        lines.extend(f"  {error}" for error in report.folder_errors)
    if report.converted:
        lines.append(f"The .star files are under {output_root}.")
    raw = report.raw
    if raw is not None:
        lines.append(f"Saved {raw.saved} raw files under {raw.root}.")
        if raw.already_there:
            lines.append(f"{raw.already_there} raw files were already saved there.")
        if raw.not_saved:
            lines.append(
                f"{len(raw.not_saved)} raw files weren't saved, because a different "
                "file with the same name is already there. Keep these sessions on "
                "the Origin until you have checked them:"
            )
            lines.extend(f"  {path}" for path, _why in raw.not_saved[:SHOW_FAILED])
            if len(raw.not_saved) > SHOW_FAILED:
                lines.append(f"  ... and {len(raw.not_saved) - SHOW_FAILED} more")
    return lines


@click.group()
@click.version_option(__version__, prog_name="origin2sl")
def main():
    """Convert Celestron Origin raw frames into AAVSO starlist files."""


class _OriginRoot(click.ParamType):
    """ORIGIN_ROOT: an existing folder, or an ``ftp://`` address."""

    name = "folder or ftp:// address"

    def convert(
        self, value: object, param: click.Parameter | None, ctx: click.Context | None
    ) -> Path | str:
        """Check a folder exists, or an ``ftp://`` address is well formed.

        Parameters
        ----------
        value : object
            What was typed.
        param : click.Parameter or None
            The parameter, for error messages.
        ctx : click.Context or None
            The command's context, for error messages.

        Returns
        -------
        Path or str
            The folder, or the address unchanged.
        """
        if isinstance(value, str) and value.lower().startswith("ftp://"):
            try:
                parse_ftp_url(value)
            except ValueError as error:
                self.fail(str(error), param, ctx)
            return value
        folder = click.Path(exists=True, file_okay=False, path_type=Path)
        return folder.convert(value, param, ctx)


def _open_source(origin_root: Path | str) -> ImageSource:
    """Return the image source for ORIGIN_ROOT, connecting if it is FTP."""
    if isinstance(origin_root, str):
        logging.getLogger("origin2sl").info("connecting to %s", origin_root)
        try:
            return FTPSource.from_url(origin_root)
        except (SourceUnavailableError, NotADirectoryError) as error:
            raise click.ClickException(str(error)) from error
    return LocalSource(origin_root)


def check_observer(config: UserConfig, config_path: Path | None) -> None:
    """Stop with a plain message if the settings have no observer code.

    Parameters
    ----------
    config : UserConfig
        The settings.
    config_path : Path or None
        The settings file given on the command line, if any.

    Raises
    ------
    click.ClickException
        If there is no observer code.
    """
    if not config.observer:
        where = resolve_config_path(config_path)
        msg = (
            f'no AAVSO observer code: add a line such as observer = "XYZ" to '
            f"{where}, or create it with: origin2sl init-config --observer XYZ"
        )
        raise click.ClickException(msg)


def run_conversion(
    origin_root: Path | str,
    output_root: Path,
    config: UserConfig,
    record_file: Path,
    *,
    since: date | None = None,
    dry_run: bool = False,
    save_raw: Path | None = None,
    progress: Progress | None = None,
    should_stop: ShouldStop | None = None,
) -> RunReport:
    """Open the images and the record, run `convert_tree`, and close them.

    The ``convert`` command and the GUI both run conversions through this.

    Parameters
    ----------
    origin_root : Path or str
        A folder, or an ``ftp://`` address.
    output_root : Path
        Where the ``.star`` files go.
    config : UserConfig
        The settings.
    record_file : Path
        The conversion record.
    since : datetime.date or None
        Leave alone sessions that started before this date.
    dry_run : bool
        Only list what would be converted.
    save_raw : Path or None
        Also save the raw files here (D14).
    progress, should_stop : callable or None
        Passed to `convert_tree`.

    Returns
    -------
    RunReport
        What the run did.

    Raises
    ------
    click.ClickException
        With a plain message, if the images or the record can't be opened, or
        the run had to stop (the Origin out of reach, a raw file not saved).
    """
    logger = logging.getLogger("origin2sl")
    logger.info(
        "origin2sl %s: %s%s -> %s",
        __version__,
        "dry run of " if dry_run else "",
        origin_root,
        output_root,
    )
    logger.info("settings: %s", config.describe_source())
    logger.info("conversion record: %s", record_file)
    if save_raw is not None:
        if dry_run:
            logger.info("dry run: no raw files are saved")
        else:
            logger.info("saving raw files under %s", save_raw)
    with ExitStack() as stack:
        source = _open_source(origin_root)
        if isinstance(source, FTPSource):
            stack.callback(source.close)
        try:
            record = ConversionRecord(record_file, __version__, create=not dry_run)
        except (OSError, ValueError) as error:
            msg = f"can't open the conversion record {record_file}: {error}"
            raise click.ClickException(msg) from error
        stack.enter_context(record)
        try:
            return convert_tree(
                source,
                output_root,
                _no_photometry if dry_run else make_processor(config),
                record=record,
                since=since,
                dry_run=dry_run,
                save_raw_to=save_raw,
                progress=progress,
                should_stop=should_stop,
            )
        except SourceUnavailableError as error:
            msg = (
                f"{error}. Lights converted before this are recorded; run the "
                "same command again to carry on with the rest."
            )
            raise click.ClickException(msg) from error
        except RawCopyError as error:
            msg = (
                f"{error}. The run stopped here: lights converted before this "
                "are recorded and saved. Free some space or fix the folder, then "
                "run the same command again to carry on."
            )
            raise click.ClickException(msg) from error


@main.command()
@click.argument("origin_root", type=_OriginRoot())
@click.option(
    "-o",
    "--output",
    "output_root",
    required=True,
    type=click.Path(file_okay=False, path_type=Path),
    help="Folder to write the .star files into (mirrors ORIGIN_ROOT).",
)
@click.option(
    "--since",
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="Only convert sessions that started on or after this date "
    "(YYYY-MM-DD). Without it, a first run converts only the last 3 days.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="List the lights that would be converted; convert and record nothing.",
)
@click.option(
    "--config",
    "config_path",
    type=click.Path(dir_okay=False, path_type=Path),
    help=f"Settings file to use (or set {CONFIG_ENV}).",
)
@click.option(
    "--record",
    "record_path",
    type=click.Path(dir_okay=False, path_type=Path),
    help=f"Conversion record to use (or set it in the settings, or {RECORD_ENV}).",
)
@click.option(
    "--log-file",
    type=click.Path(dir_okay=False, path_type=Path),
    help=f"Where to append the log; by default {LOG_NAME} in the output folder.",
)
@click.option(
    "--save-raw",
    "save_raw",
    type=click.Path(file_okay=False, path_type=Path),
    help="Also save the raw files read from the Origin (lights, dark, flat, bias, "
    "info.json) in this folder, in the Origin's layout. Only with an ftp:// "
    "address.",
)
@click.option("-v", "--verbose", is_flag=True, help="Show every log message.")
def convert(
    origin_root,
    output_root,
    since,
    dry_run,
    config_path,
    record_path,
    log_file,
    save_raw,
    verbose,
):
    """Convert every new light frame found under ORIGIN_ROOT.

    ORIGIN_ROOT is either a copy of the Origin's images, such as a FileZilla
    copy (finish copying before running), or the Origin itself:
    ftp://origin.local reads its images straight over Wi-Fi. A light is
    converted at most once, ever: the conversion record remembers it even
    after its .star file is deleted.

    With --save-raw, the raw files read from the Origin are also saved on this
    computer, so you can free space on the Origin afterwards (origin2sl itself
    never deletes anything there).
    """
    if save_raw is not None and not isinstance(origin_root, str):
        msg = (
            "--save-raw only works when converting from the Origin (an ftp:// "
            "address): the files in a folder are already on this computer"
        )
        raise click.UsageError(msg)
    config = _load_config(config_path)
    if not dry_run:
        check_observer(config, config_path)
    record_file = resolve_record_path(record_path or config.record)
    if log_file is None and not dry_run:
        log_file = output_root / LOG_NAME

    with log_to(log_file, verbose):
        report = run_conversion(
            origin_root,
            output_root,
            config,
            record_file,
            since=since.date() if since else None,
            dry_run=dry_run,
            save_raw=save_raw,
        )
        lines = summary_lines(report, output_root, dry_run)
        for line in lines:
            logging.getLogger(SUMMARY_LOGGER).info("%s", line.strip())

    click.echo("\n".join(lines))
    if log_file is not None:
        click.echo(f"Log: {log_file}")
    if not report.ok:
        raise SystemExit(1)


@main.command()
def gui():
    """Open the origin2sl window, to convert without typing commands."""
    from origin2sl.gui import main as open_window

    open_window()


@main.command("init-config")
@click.option(
    "--observer",
    required=True,
    help="Your AAVSO observer code.",
)
@click.option(
    "--config",
    "config_path",
    type=click.Path(dir_okay=False, path_type=Path),
    help="Where to write it; by default the usual place (see: origin2sl paths).",
)
def init_config(observer, config_path):
    """Write a starting settings file, with your observer code filled in."""
    from origin2sl.config import OBSERVER_CODE

    code = observer.strip().upper()
    if not OBSERVER_CODE.fullmatch(code):
        msg = f"{observer!r} doesn't look like an AAVSO observer code"
        raise click.BadParameter(msg, param_hint="--observer")
    where = resolve_config_path(config_path)
    try:
        write_config_template(where, code)
    except FileExistsError as error:
        msg = f"{where} already exists; edit it instead"
        raise click.ClickException(msg) from error
    click.echo(f"Wrote {where}")
    click.echo("Open it in a text editor to set your elevation and other settings.")


@main.command()
@click.option(
    "--config",
    "config_path",
    type=click.Path(dir_okay=False, path_type=Path),
    help="Settings file to use.",
)
def paths(config_path):
    """Show where the settings file and the conversion record are."""
    where = resolve_config_path(config_path)
    state = "" if where.is_file() else " (not created yet)"
    click.echo(f"Settings file:     {where}{state}")
    config = _load_config(config_path)
    record_file = resolve_record_path(config.record)
    if record_file.is_file():
        with ConversionRecord(record_file, __version__) as record:
            state = (
                f" ({record.count(CONVERTED)} lights converted, "
                f"{record.count(UNUSABLE)} found unusable)"
            )
    else:
        state = " (not created yet)"
    click.echo(f"Conversion record: {record_file}{state}")
