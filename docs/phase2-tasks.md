# Phase 2 tasks

The work of Phase 2: making origin2sl work with a real Origin. It expands the Phase 2
list in `PLAN.md` into tasks, each with what it is for, what to read first, and
**done when**: the checks that say the task is finished.

Status: draft. Mark will confirm the tasks and the "done when" checks before work
starts, and may change them as the work teaches us more.

The tasks are roughly in order. Tasks 1–3 come first and need no new code; tasks 4
and 5 are the main programming work. Each task is one or more pull requests
([developer-workflow.md](developer-workflow.md)).

## 1. Get set up and reproduce Phase 1

**For:** a working computer, and confidence that origin2sl behaves on it as it did
in Phase 1.

**Read:** [start_here.md](../start_here.md), [install-windows.md](install-windows.md),
[user-guide.md](user-guide.md).

**Do:** install everything. Then convert one session folder of the sample tree
(`V426_Ophiuchi_2026-08-29_20-43-40`) with a test conversion record
([developer-workflow.md](developer-workflow.md) section 6), and run the same command
again.

**Done when:**

- `uv run pytest` passes on your computer.
- The first run converts the folder's lights, apart from a few listed as unusable,
  with no session folder errors.
- The second run converts nothing and says the lights were converted in earlier
  runs.
- Anything in the install guide that was wrong or unclear is fixed in a pull
  request. (It hadn't been tried on Windows before.)

## 2. Your own data, the FileZilla way

**For:** the first useful release: origin2sl turning your real nights into
starlists. And finding where real data differs from the sample.

**Read:** [origin-data.md](origin-data.md), [troubleshooting.md](troubleshooting.md).

**Do:** copy a few recent nights with FileZilla, convert them, and upload the
starlists. Note the firmware version (`CREATOR` in a light's header) and the camera
model (`CAMERA`, without the serial number) of each night.

**Done when:**

- At least three nights have been converted, or everything that stopped one is
  reported as a GitHub issue.
- Every session folder error and every difference from
  [origin-data.md](origin-data.md) is a GitHub issue or a fix.
- [origin-data.md](origin-data.md) lists the firmware versions and camera models
  seen.
- The starlists were accepted by the AAVSO's upload page.

## 3. Find out how the Origin's FTP server behaves

**For:** the facts task 4 needs. Nothing about the Origin's FTP server has been
checked yet.

**Read:** [ftp-test-server.md](ftp-test-server.md), and the FTP questions under "Open
items" in `PLAN.md`.

**Do:** with FileZilla (and its message log) or a small Python script using `ftplib`,
answer each question. Save a listing of the Origin's FTP folders: names only, with
nothing personal in it.

**Done when:**

- Each FTP question in `PLAN.md`'s open items has an answer there: the login, the
  address and whether it changes, whether the Origin must be awake, the folder the
  images start from, whether the calibration folder is visible, how long a night
  takes, whether FileZilla keeps the files' times, and whether raw frames are kept
  after copying.
- The section of [ftp-test-server.md](ftp-test-server.md) on what isn't known is
  answered: the listing format, support for `MLSD`, `SIZE`, `MDTM` and `REST`, and
  what the file times mean.
- The test FTP server is changed to match the Origin wherever it differs.
- During all this, nothing on the Origin was changed (D9).

## 4. Read images straight from the Origin (the FTP image source)

**For:** no more manual copying. origin2sl fetches new images over Wi-Fi itself.

**Read:** [architecture.md](architecture.md) sections 3 and 5,
[ftp-test-server.md](ftp-test-server.md), [conversion-record.md](conversion-record.md).

**Do:** write an FTP image source: a class with the same five methods as
`LocalSource` (`sources.py`), using Python's `ftplib`. Develop and test it against
the test FTP server, then try it on the Origin. A command-line option chooses it,
for example `origin2sl convert ftp://origin.local/... -o ...` (to agree with Mark).

**Done when:**

- Its tests run against the test FTP server, in CI, and each ends with
  `unexpected_commands() == []`: it only ever lists and downloads (D9).
- It survives a dropped connection (the test server's `faults=` option): it
  retries, and resumes a file part-way where the server allows (`REST`).
- A light still being written on the Origin is not converted half-done: it is
  skipped, not recorded, and converted by a later run. Tested over FTP and seen on
  a live session. There is no staging folder (decision D12 in
  [PLAN.md](../PLAN.md)).
- Raw frames aren't kept: each light is downloaded into memory and discarded after
  conversion (D13).
- A real night converts straight from the Origin, and a second run converts
  nothing. The same night copied by FileZilla is recognized as already converted.

## 5. A simple window-based program (the thin GUI)

**For:** running origin2sl without typing commands (D2).

**Read:** [architecture.md](architecture.md), [cli.md](cli.md).

**Do:** agree the toolkit with Mark first. Python's built-in `tkinter` needs nothing
extra installed (agreed). The GUI calls the same code as the command line
(`runner.convert_tree`); it doesn't do the conversion its own way.

Added by the Phase 2 developer: an option to
save the raw files a run downloads, so they can be cleared off the Origin
afterwards (decision D14 in [PLAN.md](../PLAN.md); Mark had no objection). It is
done first, on the command line (`--save-raw FOLDER`), then offered in the GUI.
The window is `origin2sl gui` ([cli.md](cli.md) section 3).

**Done when:**

- From the GUI you can choose where images come from (a folder, or the Origin) and
  where `.star` files go, and start a conversion.
- It shows progress while running, the summary at the end, and the warnings and
  errors, in plain words.
- It shows the site position it will use and the elevation, so a wrong setting is
  noticed. (The AAVSO site pick-list waits for Phase 3.)
- The command line still works exactly as before.
- Saving raw files (D14): off by default; when on, each session's lights, dark, flat,
  bias and `info.json` are saved in the Origin's layout, only when complete, never
  overwriting a different file; a failed save stops the run with nothing recorded
  for that light; a saved folder converted later converts nothing (D11). Tested,
  over the test FTP server too, and tried on the Origin.

## 6. Robustness

**For:** origin2sl coping with real nights, not just good ones.

**Do:** try the cases below, on the test FTP server and on the Origin, and fix what
breaks.

**Done when** each of these has a test, or a recorded trial on real data, showing
origin2sl copes:

- a large night (several sessions, a thousand lights or more);
- a run interrupted part-way (close the window, or pull the network), then run
  again: no lost or duplicated starlists;
- the Origin going to sleep or losing Wi-Fi mid-transfer;
- a session cancelled on the Origin, whose folder vanishes or arrives incomplete.

## 7. Packaging (possibly)

**For:** other Origin owners: installing origin2sl without the developer setup.

This is the least defined task. Decide with Mark whether it's needed in Phase 2, and
what "done" means (for example a one-click Windows installer, signed).

## Not Phase 2

- **Upload mode** (sending starlists to the AAVSO automatically) is Phase 3
  (`PLAN.md`).
- **Calibration** changes are Mark's, unless agreed otherwise. Report anything odd in
  the calibrated results as an issue.
