# The command-line program

origin2sl is run from a terminal (D2). Code: `src/origin2sl/cli.py`. This note is
the reference; the user guide (end of Phase 1) will walk a new user through it.

## 1. First time: the settings file

```bash
origin2sl init-config --observer XYZ
```

writes a commented settings file at the usual place, with the AAVSO observer code
filled in. It never overwrites an existing file. Edit it to set the site's elevation
(`docs/metadata.md` section 3). `--config FILE` writes it somewhere else.

```bash
origin2sl paths
```

shows where the settings file and the conversion record are, and how many frames the
record holds.

## 2. Converting

```bash
origin2sl convert ORIGIN_ROOT -o OUTPUT
```

converts every light under `ORIGIN_ROOT` that hasn't been converted before, and
writes one `.star` file per light under `OUTPUT`, in the same folder structure.
`ORIGIN_ROOT` is a copy of the Origin's images, such as a FileZilla copy: **finish
the copy before running.**

| Option | What it does |
|---|---|
| `--since YYYY-MM-DD` | Convert only sessions that started on or after this date. Without it, a first run (empty conversion record) converts only the last 3 days (`docs/conversion-record.md` section 4). |
| `--dry-run` | List the lights that would be converted. Nothing is calibrated, photometered, written or recorded; no conversion record or log file is created. |
| `--config FILE` | Use this settings file instead of the usual one. |
| `--record FILE` | Use this conversion record. Otherwise the settings' `record`, then `ORIGIN2SL_RECORD`, then the default place. |
| `--log-file FILE` | Append the log here instead of `OUTPUT/origin2sl.log`. |
| `-v`, `--verbose` | Show every log message on screen, bandaid's included. |

The run needs a network connection: bandaid downloads the Gaia star catalog for each
session folder's field, and, the first time on a computer, its centroiding model.

### What it shows

On screen, origin2sl's progress (one line per light) and any warnings; bandaid's own
messages only if they are warnings. At the end, a summary:

```text
Converted 358 lights.
2 lights were unusable (too few stars, no plate solution, ...); they won't be tried again:
  V426_Ophiuchi_2026-08-29_22-36-53/Light0119.fits: TooFewStarsError: ...
  V426_Ophiuchi_2026-08-29_22-36-53/Light0120.fits: WCSSolveError: ...
The .star files are under /home/me/stars.
Log: /home/me/stars/origin2sl.log
```

The log file gets everything, with times, and each run is appended to it.

### Exit status

- `0`: every light was converted, found unusable, or done before. Lights that look
  unfinished (still being copied) don't count as failures: they are tried again next
  run.
- `1`: a light couldn't be converted, a session folder couldn't be used (a missing
  dark or flat, D6), or the settings are wrong. The summary says which.
- `2`: a mistake on the command line, such as a bad `--since` date.

### What happens to a light that fails

A light that can't give a starlist at all (too few stars, no plate solution: usually
cloud) is recorded as **unusable** and never tried again. It is listed in the
summary, but doesn't make the exit status 1.

A light that failed for a reason that may go away (no network, a settings mistake, a
header bandaid doesn't understand) is **not** recorded, so the next run tries it
again. `docs/conversion-record.md` section 1 lists which is which.

A light converted into a `.star` file is never converted again (D11).

If bandaid can't prepare a folder (it measures the folder's star size on its first
good light), it tries the folder's next light, up to 5; after that the rest of the
folder waits for the next run. If the Gaia catalog can't be downloaded, the rest of
the folder waits at once.
