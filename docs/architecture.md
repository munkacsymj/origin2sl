# Architecture

How origin2sl's code is organized: what each module does, how a run flows through
them, and where Phase 2 work plugs in. Read it before changing the code. It
assumes you have read [start_here.md](../start_here.md); terms are in the
[glossary](glossary.md).

## 1. The big picture

A run has four jobs. Each lives in its own module, so it can be changed and tested
on its own:

| Job | Module | Its note |
|---|---|---|
| Find the files: list session folders, read files | `sources.py`, `folders.py` | this page, section 3 |
| Clean up each light | `calibration.py` | [calibration.md](calibration.md) |
| Measure the stars and make the starlist text | `photometry.py` (calls bandaid), `metadata.py`, `config.py` | [metadata.md](metadata.md) |
| Remember what was done | `record.py` | [conversion-record.md](conversion-record.md) |

`runner.py` ties them together, and `cli.py` is the command line on top. `gui.py`
is a window on top of the same code: both run conversions through
`cli.run_conversion`.

```text
cli.py  (origin2sl convert)
  │  loads the settings (config.py), opens the record (record.py),
  │  makes an image source (sources.py) and a frame processor (photometry.py)
  ▼
runner.convert_tree
  │  folders.find_session_folders: every folder holding Light*.fits
  ▼
for each session folder:
  │  skip lights the record already has
  │  check the dark, flat and bias against the lights; build the masters
  │                                            (calibration.py, cached by checksum)
  ▼
  for each remaining light:
     read it → calibration.calibrate → FrameJob
           → frame processor (photometry.BandaidProcessor):
                metadata.frame_metadata + bandaid → .star text
           → write the .star file (temp name, then rename)
           → record.add
     then call progress(light), if the caller asked (the GUI's progress bar);
     before each light, ask should_stop(), if given (the GUI's Stop button)
```

## 2. The modules

All code is in `src/origin2sl/`. Each module starts with a docstring explaining it;
read that first.

| Module | What it does | Main names |
|---|---|---|
| `cli.py` | The `origin2sl` command: `convert`, `gui`, `init-config`, `paths`. Sets up logging, runs a conversion (shared with the GUI) and makes the summary | `main`, `convert`, `run_conversion`, `summary_lines`, `make_processor` |
| `gui.py` | The window (`tkinter`): runs a conversion in a background thread (`Job`), which sends the window its messages, progress and summary; Stop asks the run to stop before its next light | `Window`, `Job`, `WindowSettings` |
| `runner.py` | Runs a whole conversion, folder by folder. Decides what to skip, what to retry and what to record | `convert_tree`, `FrameJob`, `RunReport`, `CalibrationProfile`, `FrameSkippedError`, `FrameUnusableError` |
| `sources.py` | The image-source layer: lists folders and reads files, wherever they are | `ImageSource`, `LocalSource`, `FileInfo` |
| `raw_copy.py` | `--save-raw` (D14): saves each complete file a run reads in the Origin's layout; never overwrites | `RawCopy`, `RawCopyError` |
| `folders.py` | Finds session folders and checks each has one dark and one flat (D6). Reads FITS headers cheaply and spots partly copied files | `find_session_folders`, `SessionFolder`, `FolderError`, `fits_is_complete` |
| `calibration.py` | Builds the masters and calibrates a light; finds saturated and bad pixels | `build_masters`, `calibrate`, `check_calibration_headers`, `SaturationSettings` |
| `photometry.py` | Hands each calibrated light to bandaid, in memory, and turns the result into `.star` text | `BandaidProcessor`, `unusable_error_types` |
| `metadata.py` | Works out each light's metadata (time zone, position, observer…) | `frame_metadata`, `SessionInfo` |
| `config.py` | Finds, reads and checks the settings file | `load_config`, `UserConfig`, `write_config_template` |
| `record.py` | The conversion record (SQLite): frame keys, outcomes, which calibration files were used | `ConversionRecord`, `frame_key`, `CalibrationSet` |
| `devtools/ftp_server.py` | A test FTP server standing in for the Origin's | [ftp-test-server.md](ftp-test-server.md) |

## 3. The image-source layer

Nothing in origin2sl opens image files directly. Everything goes through an
**image source**, an object with five methods (`ImageSource` in `sources.py`):

| Method | Returns |
|---|---|
| `list_folder(folder)` | the subfolders and files in one folder |
| `read_bytes(path)` | a whole file |
| `read_head(path, size)` | the start of a file (enough for a FITS header, without downloading 17 MB) |
| `describe()` | a short description for the log |
| `root_name()` | the name of the image root folder |

Paths are relative to the image root, written with forward slashes on every
operating system. Each file comes with its size and modification time
(`FileInfo`).

There are two sources:

- `LocalSource` (`sources.py`): a folder on the computer, such as a FileZilla copy.
- `FTPSource` (`ftp_source.py`, Phase 2): the Origin itself, read over Wi-Fi with
  Python's `ftplib`. It lists with `LIST` and `MDTM` (the Origin has no `MLSD`) and
  downloads each file into memory. A lost connection is retried, and a broken
  download resumed with `REST`, for up to 10 minutes; after that it raises
  `SourceUnavailableError`, which stops the run without recording anything more.
  The command line picks it when `ORIGIN_ROOT` is an `ftp://` address
  ([cli.md](cli.md)).

The rest of the code only uses the five methods, so it didn't change for FTP. An
image source only ever reads (D9). `FTPSource` also refuses, inside its FTP client,
to send any command but logging in, moving between folders, listing and
downloading.

## 4. The frame processor

`runner.py` doesn't know about bandaid. It calls a **frame processor**: any
function that takes a `FrameJob` (one calibrated light, with its header, folder
and `info.json`) and returns the `.star` file's text. `cli.py` passes in
`photometry.BandaidProcessor`; the tests pass in fakes, so they run without
bandaid or a network. A dry run passes one that is never called.

`BandaidProcessor`:

1. builds the light's metadata (`metadata.frame_metadata`) and adds the light's
   saturation ceiling, `S_cal` ([calibration.md](calibration.md) 3.5);
2. prepares bandaid once per session folder (`bandaid.scripts.prepare_batch`): it
   downloads the Gaia catalog for the field and measures the star size, trying up
   to 5 lights;
3. measures the stars in the calibrated pixels in memory, with bandaid's
   `process_frame`. No calibrated file is written to disk.

## 5. How failures are sorted

A light that can't be converted is sorted into one of three kinds, because each
needs a different response:

| Kind | Raised as | What the run does |
|---|---|---|
| The light itself can't give a starlist (too few stars, no plate solution) | `FrameUnusableError` | Records it as `unusable`; never tries it again |
| Something that may go away (no network, settings, a header bandaid doesn't understand) | `FrameSkippedError` or `MetadataError` | Logs it, doesn't record it, so the next run tries again |
| The whole session folder is unusable (no dark or flat, mismatched files) | `FolderError` or `CalibrationError` while preparing the folder | Skips the folder, carries on with the others, and makes the run fail at the end |

A light that is still being copied, or still being written by a recording Origin,
is skipped and retried. A calibration error on
one light, or an unexpected error during its photometry (a bug, say), fails only
that light: the error is logged, with a traceback for the unexpected kind, and the
light is tried again next run. One bad light never stops the run.

## 6. Writing output safely

Each `.star` file is written to a temporary name and then renamed
(`runner.write_atomically`), so an interrupted run never leaves a half-written
file. The light is added to the conversion record only after its `.star` file
exists. If a run stops between the two, the next run converts that one light
again, overwriting the same file, so no duplicate is created.

Raw files saved with `--save-raw` (`raw_copy.py`) are written the same way: to a
temporary name, then renamed. They are saved before the light is converted, so a
light is never recorded without its saved copy. If saving fails, `RawCopyError`
stops the run; it isn't an `OSError`, so no folder- or frame-level handler catches
it and carries on without saving.

## 7. bandaid and the fork

bandaid is a separate package (<https://github.com/mwcraig/bandaid>). origin2sl
uses a fork, `munkacsymj/bandaid`, whose `origin-support` branch adds the Origin
instrument profile. `pyproject.toml` pins one commit of that branch, so everyone
gets the same bandaid. To use a newer bandaid commit, change the pin there, then
run `uv lock` and `uv sync`, and run the tests.

Prefer changes in origin2sl to changes in bandaid. When bandaid itself has to
change, the change goes on the fork as a self-contained commit that can be offered
to bandaid's authors as a pull request (D4).

## 8. Tests

The tests are in `tests/`, one file per module (`test_runner.py` for `runner.py`
and so on). They use small synthetic images that `tests/conftest.py` builds in a
temporary folder (`image_root`: two session folders with tiny lights, darks and
flats; `origin_ftp_root`: the same kind of sessions laid out like the Origin's FTP
server, under `Astrophotography/` and `Calibration/`, which the `ftp_server`
fixture serves for the FTP tests), and fake frame processors instead of bandaid, so they need no telescope,
no sample data and no network. `tests/test_bandaid.py` only checks that the fork is
installed. Real photometry on the sample tree is run by hand.

Every new behavior gets a test. A change to how runs, folders or the record work
should keep the rules in [start_here.md](../start_here.md) section 6 true, and the
existing tests check most of them.
