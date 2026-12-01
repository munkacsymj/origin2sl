# Conversion record design note

Status: implemented in milestone 5 (`src/origin2sl/record.py`, `src/origin2sl/runner.py`).
Decision D11 in the project plan.

## 1. What it is for

The conversion record stops origin2sl from making the same starlist twice. The AAVSO
pipeline already rejects duplicate starlists, so a duplicate does no harm to the
data. It does waste the observer's time: converting a frame takes a fraction of a
second of calibration plus the photometry, and a full night is hundreds of frames.
Observers are expected to delete `.star` files once they are uploaded, so the
existence of a `.star` file can't be the test. The record is.

**Rule:** a light is converted **at most once, ever**. origin2sl never converts a
recorded light again on its own, whatever happens afterwards:

| Situation | What origin2sl does |
|---|---|
| The `.star` file is deleted (uploaded and cleaned up) | Nothing. |
| A whole output folder, or the whole output tree, is deleted | Nothing. Output folders are created only for new lights. |
| The run writes to a different output folder | Nothing. The record is per user, not per output folder. |
| The same night is copied again, or the run is pointed at a different root | Nothing. Frames are keyed by name, not by path or time. |
| The folder's dark, flat or bias changes | Logs one line per folder: "N lights were converted with other calibration files; not converted again". |
| The telescope purges old folders, or the observer deletes raw frames | Nothing. The rows stay (see section 5). |
| `.star` files pile up (save-only mode, never cleaned) | Nothing. The record doesn't depend on them. |

Converting frames again on purpose (for example after a calibration fix) will need
an explicit option. There is none yet.

## 2. How a frame is identified

Each light has a **frame key**:

```
<camera ID>/<session folder name>/<light file name>
Origin678C-f27cc84275dc341b5/V426_Ophiuchi_2026-08-29_20-43-40/Light0001.fits
```

- **Session folder name.** The Origin names each folder after the target and the
  session's start time, to the second, so names don't repeat on one telescope.
- **Camera ID.** The `CAMERA` header keyword (model plus serial number). It keeps two
  telescopes apart, even if both start the same target in the same second, and even
  if both share one laptop and one record. It is read from the first light's header
  (the first few kB of the file), once per folder per run. Old firmware (1.0.4194)
  has no `CAMERA` keyword; those frames use `unknown-camera`.
- **Not used:** the path under the image root, the output path, the file's size or
  modification time. Each of those changes when a night is re-copied or the root is
  chosen differently, which would cause duplicates.

Cameras can reportedly be swapped between telescopes. That doesn't matter here: the
key needs to be unique per frame, not to name the telescope.

The record also keeps, for tracing only: the light's path, size and modification
time; the path, size, modification time and SHA-256 checksum of the dark, flat and
bias used; the `.star` file written (full path); the time of conversion; and the
origin2sl version.

## 3. Where it lives, and how the observer chooses

One SQLite file per user. In order of precedence:

1. A location the observer gives: the `--record` command-line option, or the `record`
   setting in the user config file (milestones 7–8; in Phase 2, a field in the GUI's
   settings).
2. The `ORIGIN2SL_RECORD` environment variable (for testing and unusual setups).
3. The default:
   - Windows: `%LOCALAPPDATA%\origin2sl\conversion-record.sqlite`
   - macOS: `~/Library/Application Support/origin2sl/conversion-record.sqlite`
   - Linux: `~/.local/share/origin2sl/conversion-record.sqlite` (or under
     `$XDG_DATA_HOME`)

`%LOCALAPPDATA%` isn't included in most Windows backups or OneDrive sync. An observer
who wants the record backed up can point it at a folder that is, such as one under
Documents.

## 4. The first run

An empty record may mean a new laptop whose record wasn't copied across. To avoid
reconverting everything still on the telescope or in an old copy, a run with an empty
record converts only sessions that started in the last **3 days**, and says why:

> first run: the conversion record … is empty, so only sessions from 2026-11-27 on are
> converted. If this computer is replacing another, copy that computer's record here
> first; otherwise use --since to convert older sessions

A session's date comes from its folder name, or, if the name has no date, from the
oldest light's modification time. Older folders are listed in the run report as left
alone. Giving `--since <date>` sets the cutoff explicitly, on any run. Once the record
has a row, later runs have no cutoff.

**Moving to a new laptop:** copy the one record file to the same place on the new
laptop (or point the setting at it) before the first run. The user guide must say so.

## 5. Size, and possible pruning later

The record is never pruned. It grows by about 1 kB per frame: about 340 kB for the
360-frame sample night, or about 30 MB a year at one such night a week. Lookups use the
key, so size doesn't slow a run.

**Possible future capability: purge rows whose light is gone.** Once a light no longer
exists anywhere origin2sl can see it (purged by the telescope to free storage, or
deleted by the observer), its row can no longer prevent a duplicate, and could be
removed to keep the record small. Points to settle before adding it:

- "Gone" must mean gone from every place the observer converts from. A light missing
  from today's local copy may still be on the telescope, or in another copy, and would
  then be converted again. A purge should probably be an explicit command, run against
  the telescope itself (the FTP source), not something every run does.
- A purged row also loses the light's trace: which dark and flat made its starlist. If
  that matters, purged rows could be moved to an archive table instead of deleted.
- A safe middle ground: purge only rows older than some age (say a year), whose light
  is also gone.

At about 30 MB a year, there is no hurry.

## 6. Upload mode (future)

Upload mode (D7) will need the record to tell "converted" from "uploaded". Planned
additions, as new columns:

- the upload time and the pipeline's starlist ID, once the server accepts it;
- so that a frame converted but not yet uploaded is uploaded on the next run, not
  converted again;
- and, optionally, origin2sl deleting the `.star` file itself after a confirmed
  upload.

## 7. Two telescopes

Covered by the camera ID in the key (section 2). The observer can use one record for
both telescopes, and one output tree or two. The record doesn't need to know which
telescope is which.
