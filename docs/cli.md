# The command-line program

origin2sl is a command-line program: you run it by typing commands in a terminal (on
Windows, PowerShell). That was decision D2 in `PLAN.md`; a window-based program comes
in Phase 2. This note lists every command and option, what the program shows, and
what happens when something goes wrong. For a step-by-step walk-through, see the
[user guide](user-guide.md). Code: `src/origin2sl/cli.py`.

The commands below start with `origin2sl`. When running from the repository folder,
as for now, put `uv run` in front: `uv run origin2sl paths`. Words such as *light*,
*session folder* and *conversion record* are explained in the
[glossary](glossary.md).

## 1. First time: the settings file

```bash
origin2sl init-config --observer XYZ
```

writes a settings file, with explanations in it, at the usual place, with your AAVSO
observer code (here `XYZ`) filled in. It never overwrites an existing file. Edit it to set the site's elevation
([metadata.md](metadata.md) section 3). `--config FILE` writes it somewhere else.

```bash
origin2sl paths
```

shows where the settings file and the conversion record are, and how many lights the
record holds.

## 2. Converting

```bash
origin2sl convert ORIGIN_ROOT -o OUTPUT
```

converts every light under `ORIGIN_ROOT` that hasn't been converted before, and
writes one `.star` file per light under `OUTPUT`, in the same folder structure.
`ORIGIN_ROOT` (the *image root*) is the folder holding a copy of the Origin's
session folders, such as a FileZilla copy: **finish the copy before running.** For
example, on Windows:

```bash
origin2sl convert C:\Users\you\Origin -o C:\Users\you\stars
```

### Straight from the Origin (FTP)

`ORIGIN_ROOT` can instead be the Origin itself, reached over Wi-Fi by FTP (the
way FileZilla copies files, see the [glossary](glossary.md)). Switch the Origin on
and connect this computer to the same Wi-Fi, then:

```bash
origin2sl convert ftp://origin.local -o C:\Users\you\stars
```

- `ftp://origin.local` reads the Origin's `/Astrophotography` folder, where it keeps
  its session folders. A folder can be given after the name, such as
  `ftp://origin.local/Astrophotography/V426_Ophiuchi_2026-08-29_20-43-40` for one
  session. `origin.local` can be replaced by the Origin's address, and a port can
  be added for a test server (`ftp://127.0.0.1:2121`). The login is anonymous, so
  the address has no user name.
- origin2sl only lists and downloads; it never changes anything on the Origin
  (decision D9). Each light is downloaded into memory, converted, and not kept,
  unless you ask origin2sl to save the raw files (below).
- If the connection is lost (the Origin switched off, Wi-Fi gone), origin2sl waits
  and tries again for up to 10 minutes, then resumes the download where it stopped.
  If the Origin doesn't come back, the run stops with "lost contact with
  origin.local". Lights converted before that are recorded; run the same command
  again to carry on.
- If the Origin can't be reached at all, the run stops at once: "can't reach
  origin.local".
- A light converted from a FileZilla copy is recognized as converted when read over
  FTP, and the other way round (decision D11: each light is converted at most once).
  The first time you switch between them, the log may note that a folder's dark or
  flat looks different: the file times differ between a copy and the Origin. That
  note is harmless.
- It can run while the Origin is still recording. The Origin writes a session's
  dark and flat first, then each light over a few seconds. A light caught while
  being written is skipped ("lights look unfinished") and converted by the next
  run; nothing is recorded for it until then
  ([origin-data.md](origin-data.md), "While a session is recording").

This was developed against the test FTP server
([ftp-test-server.md](ftp-test-server.md)), then tried on a real Origin: a
30-light session converted straight from it, a second run converted nothing, and
after the power button was pressed mid-run, the next run converted exactly the
lights that were left.

#### Saving the raw files (`--save-raw`)

To keep a copy of the raw files on this computer, for example to free space on the
Origin afterwards, add `--save-raw` and a folder:

```powershell
origin2sl convert ftp://origin.local -o C:\Users\you\stars --save-raw C:\Users\you\Origin
```

- Each session's lights, dark, flat, bias and `info.json` are saved there, in the
  same folders as on the Origin (`C:\Users\you\Origin\<session folder>\Light0001.fits`),
  with the Origin's file times. Nothing is downloaded twice: the files are saved
  from what origin2sl downloads to convert them (decision D14).
- Only complete files are saved. A light still being written is saved, and
  converted, by a later run.
- A file already there is never overwritten. An identical one counts as saved. A
  different one with the same name (such as an unfinished FileZilla copy) is kept,
  and the summary lists it: keep that session on the Origin until you have checked
  it. `info.json` is the exception: the Origin rewrites it while recording, so the
  newest one replaces the saved one.
- **Only lights converted in this run are saved.** A light converted in an earlier
  run is never downloaded again (D11), so turning the option on later doesn't copy
  older sessions. To keep everything, use `--save-raw` on every run, or copy older
  sessions with FileZilla.
- If a file can't be saved (the disk is full, say), the run stops: "couldn't save
  …". That light is neither converted nor recorded; free some space and run the same
  command again.
- The saved folder is a complete copy that origin2sl can convert like a FileZilla
  copy. Its lights are recognized as already converted, so no starlist is made
  twice.
- It only works with an `ftp://` address: the files in a folder are already on the
  computer. origin2sl never deletes anything on the Origin; clearing space there is
  done with the Origin's own app.
- Not saved: the Origin's stacked picture (`FinalStackedMaster.tiff`, and the
  `StackedMaster*.jpg` previews while recording) and the dark's own `dark*.json`.
  origin2sl doesn't read them.

Tried on a real Origin with two sessions (45 lights): 53 files saved (the lights,
plus each session's dark, flat, bias and `info.json`), each the same size and time
as on the Origin. A second run converted and saved nothing, and converting the
saved folder converted nothing.

| Option | What it does |
|---|---|
| `--since YYYY-MM-DD` | Convert only sessions that started on or after this date. Without it, a first run (empty conversion record) converts only the last 3 days ([conversion-record.md](conversion-record.md) section 4). |
| `--dry-run` | List the lights that would be converted. Nothing is calibrated, measured, written or recorded; no conversion record or log file is created. |
| `--config FILE` | Use this settings file instead of the usual one. |
| `--record FILE` | Use this conversion record. Otherwise the settings file's `record`, then the `ORIGIN2SL_RECORD` environment variable, then the default place. |
| `--log-file FILE` | Append the log here instead of `OUTPUT/origin2sl.log`. |
| `--save-raw FOLDER` | Also save the raw files read from the Origin in this folder, in the Origin's layout (above). Only with an `ftp://` address; nothing is saved in a dry run. |
| `-v`, `--verbose` | Show every log message on screen, bandaid's included. |

The run needs a network connection: bandaid downloads the part of the Gaia star
catalog that covers each session folder's patch of sky, and, the first time on a
computer, the small model it uses to find star centers.

### What it shows

On screen, origin2sl's progress (one line per light) and any warnings; bandaid's own
messages only if they are warnings. At the end, a summary:

```text
Converted 358 lights.
2 lights were unusable (too few stars, no plate solution, ...); they won't be tried again:
  V426_Ophiuchi_2026-08-29_22-36-53/Light0119.fits: TooFewStarsError: ...
  V426_Ophiuchi_2026-08-29_22-36-53/Light0120.fits: WCSSolveError: ...
The .star files are under C:\Users\you\stars.
Log: C:\Users\you\stars\origin2sl.log
```

With `--save-raw`, the summary ends with how many raw files were saved, how many
were already there, and any that weren't saved because a different file is in the
way.

The log file gets everything, with times, and each run is added to the end of it.
`TooFewStarsError` and the like are bandaid's names for why a light failed.
A *plate solution* is bandaid working out which part of the sky the light shows.

### Exit status

When a program finishes it returns a number, its exit status, which scripts can
check:

- `0`: every light was converted, found unusable, or done before. Lights that look
  unfinished (still being copied or written) don't count as failures: they are tried again next
  run.
- `1`: a light couldn't be converted, a session folder couldn't be used (a missing
  dark or flat: decision D6), the settings are wrong, the Origin couldn't be
  reached over FTP, or a raw file couldn't be saved (`--save-raw`). The summary
  says which.
- `2`: a mistake on the command line, such as a bad `--since` date.

### What happens to a light that fails

A light that can't give a starlist at all (too few stars, no plate solution: usually
cloud) is recorded as **unusable** and never tried again. It is listed in the
summary, but doesn't make the exit status 1.

A light that failed for a reason that may go away (no network, a settings mistake, a
header bandaid doesn't understand) is **not** recorded, so the next run tries it
again. [conversion-record.md](conversion-record.md) section 1 lists which is which.

A light converted into a `.star` file is never converted again, even if the `.star`
file is deleted (decision D11: this stops duplicate starlists reaching the AAVSO).

Before measuring a folder's lights, bandaid prepares the folder: it measures how big
the stars look (the *FWHM*) on the folder's first good light. If that fails, it tries the folder's next light, up
to 5; after that the rest of the folder waits for the next run. If the Gaia catalog can't be downloaded, the rest of
the folder waits at once.

## 3. The window (`origin2sl gui`)

```powershell
uv run origin2sl gui
```

opens a window that does what `convert` does, without typing commands (a *GUI*,
see the [glossary](glossary.md)). `origin2sl-gui` opens the same window without a
PowerShell window behind it, for a desktop shortcut
([install-windows.md](install-windows.md) section 9).

| In the window | On the command line |
|---|---|
| Images from: the Origin (an `ftp://` address) or a folder | `ORIGIN_ROOT` |
| Star files to | `-o` |
| Also save the raw files to (only for the Origin) | `--save-raw` |
| Only sessions from | `--since` |
| Check what would be converted | `--dry-run` |

- **Settings used** shows the observer code and elevation from the settings file,
  and how the position is chosen (each frame's own GPS, then the settings'
  `latitude` and `longitude`). Once a frame is done, **Site used** shows the
  position and elevation actually used, so a wrong setting is noticed. **Open
  settings file** opens it to change them: in Notepad on Windows,
  elsewhere by showing it in its folder.
- **Convert** first counts the lights to convert, then converts them, showing the
  progress (`12 of 360 lights`), the messages (warnings in orange, errors in red)
  and, at the end, the same summary as the command line. The log goes to
  `origin2sl.log` in the star files folder, as with `convert`.
- **Stop** stops before the next light. Every light done so far is recorded, so the
  next run carries on with the rest (decision D11). Closing the window during a run
  does the same, then closes. A light being measured is finished first, which can
  take several seconds.
- The window remembers its choices in `gui.json`, next to the settings file.
- It converts exactly as `convert` does: both call the same code
  (`cli.run_conversion`), so the conversion record, the rules and the messages are
  the same. The command line works as before.

Tried on a real Origin over Wi-Fi with two sessions (45 lights), saving the raw
files, with a test conversion record. The check listed the 45 lights. Convert,
stopped after 5 lights, finished the light it was measuring and stopped. Convert
again carried on and finished (42 converted, 3 unusable in all; 53 raw files
saved, identical to the Origin's). A third Convert converted and saved nothing.
The window kept responding throughout (its longest pause was well under a
second).
