# Start here

This page is the way into the origin2sl project. It says what the project is, how
the pieces fit together, which documents to read and in what order, and which
computers origin2sl is meant to run on. It assumes no knowledge of astronomy or
of this project. Words in *italics* are explained in the
[glossary](docs/glossary.md).

## 1. What origin2sl is for

Some stars change in brightness: they are *variable stars*. The *AAVSO* (American
Association of Variable Star Observers) collects measurements of how bright they
are, mostly from amateur astronomers, and makes them available to researchers.

A *smart telescope* such as the *Celestron Origin* takes good pictures of the sky
automatically, but the AAVSO can't use the pictures as they are. Each picture first
has to be cleaned up (*calibration*), and then every star in it has to be found and
measured (*photometry*). The measurements go into a *starlist*: one `.star` file per
picture. The AAVSO's *starlist pipeline* takes it from there.

origin2sl does those two steps for the Origin. Point it at a folder of the Origin's
pictures and it writes one starlist for each.

## 2. How the pieces fit together

```text
Origin telescope
   │  copy a night's images over Wi-Fi (FileZilla, by FTP)
   ▼
a folder on the computer: one session folder per target, holding
the lights (Light0001.fits …) and the dark, flat and bias
   │  origin2sl convert
   ▼
 1. calibrate each light with its folder's dark, flat and bias
 2. bandaid finds and measures the stars (using the Gaia catalog)
 3. write one .star file, and note the light in the conversion record
   │
   ▼
.star files, uploaded to the AAVSO in a web browser (for now)
```

- **[bandaid](https://github.com/mwcraig/bandaid)** is a separate Python package that
  does the star measuring. origin2sl uses its own copy (a *fork*) of it.
- The **conversion record** is origin2sl's list of every light it has converted, so it
  never converts one twice. That matters because the AAVSO doesn't want the same
  starlist sent twice.

## 3. Where the project is

The work is split into three *phases* (details in [PLAN.md](PLAN.md)):

- **Phase 1 (nearly done):** the converter itself, a command-line program built and
  tested without a telescope, using a copy of three real Origin sessions (the
  *sample tree*).
- **Phase 2 (next):** working with a real Origin: running origin2sl on real nights,
  reading images straight from the telescope over Wi-Fi, a simple window-based
  program instead of typed commands, and making it robust.
- **Phase 3 (later):** origin2sl sends starlists to the AAVSO itself (*upload mode*).

## 4. What to read, in order

| # | Document | What it is | When |
|---|---|---|---|
| 1 | This page | The overview | First |
| 2 | [docs/glossary.md](docs/glossary.md) | Every term the project uses, in plain words | Skim now; come back whenever a word is unfamiliar |
| 3 | [README.md](README.md) | How to install and run origin2sl and its tests | Before installing |
| 4 | [docs/cli.md](docs/cli.md) | Every command and option, what the program shows, what happens when a light fails | Before your first run |
| 5 | [PLAN.md](PLAN.md) | The plan: numbered decisions (D1, D2, …), Phase 1 milestones, Phase 2 tasks, open questions | Before starting Phase 2 work. The decision table is worth reading closely |
| 6 | [docs/conversion-record.md](docs/conversion-record.md) | Why and how origin2sl remembers what it has converted | Before changing how runs or folders work |
| 7 | [docs/metadata.md](docs/metadata.md) | Where each value in a starlist (time, place, observer) comes from, and the settings file | When setting up, or when a value looks wrong |
| 8 | [docs/ftp-test-server.md](docs/ftp-test-server.md) | A pretend Origin FTP server for testing | Before working on reading images over FTP |
| 9 | [docs/calibration.md](docs/calibration.md) | How images are calibrated, and the measurements behind it | Only when working on calibration. It is long and detailed; sections 1, 3 and 4 are the core |
| 10 | [docs/original-description.md](docs/original-description.md) | The project's original brief | Background only. Where it differs from PLAN.md, the plan wins |

`CLAUDE.md` is a briefing for Claude Code. You don't need to read it, but Claude
reads it at the start of every session.

Still to be written for the handover: an install guide for Windows, a user guide,
an architecture overview, notes on the Origin's files, a developer workflow guide,
the Phase 2 task list and a troubleshooting guide. Until they exist, README and the
notes above cover the same ground in less detail.

## 5. Operating systems

origin2sl is meant to run on all three common desktop operating systems:

- **Windows.** The first observer's computer, so Windows matters most. Every change
  is tested on Windows automatically before it can be merged.
- **Linux (Ubuntu).** Phase 1 was written on Ubuntu, and every change is tested on it
  automatically as well.
- **macOS.** A target too, but **not currently tested**. GitHub's macOS test machines
  are often unavailable, so macOS is kept out of the checks that run on every
  change. It has a scheduled weekly run instead, that isn't required to pass. In
  practice that means nobody is checking that origin2sl works on a Mac. Treat it as
  untested until someone runs it on one.

The automatic tests (*CI*) use Python 3.12 and 3.13 on each tested system.

origin2sl is written to behave the same everywhere. The few differences are where
it keeps its files: the settings file and the conversion record go in each system's
usual place for program data (`%APPDATA%` and `%LOCALAPPDATA%` on Windows;
[docs/metadata.md](docs/metadata.md) section 3 and
[docs/conversion-record.md](docs/conversion-record.md) section 3 list all three).
Commands in the notes are written for a terminal; on Windows, use PowerShell or
Windows Terminal. Commands that start with `uv run` are the same on every system.

## 6. Three rules that shape everything

These come up again and again. Each has a decision number in PLAN.md.

1. **origin2sl never changes anything on the telescope** (D9). It only looks at
   files and copies them. It never deletes, renames or adds anything on the Origin.
2. **A light is converted at most once, ever** (D11). Even if its `.star` file is
   deleted, or the night is copied again, origin2sl won't convert it again. This
   stops duplicate starlists reaching the AAVSO.
3. **Each session folder is calibrated with its own dark and flat** (D10). Folders
   can't borrow each other's calibration files, and a folder without exactly one
   dark and one flat is an error that someone has to look at (D6).

## 7. How the work is done

- The code is on GitHub at <https://github.com/munkacsymj/origin2sl>. Changes are made
  on a *branch*, proposed as a *pull request*, tested automatically, and reviewed
  and merged by Mark.
- The tests run with `uv run pytest`. They are quick, need no telescope and no
  internet, and should pass before and after every change.
- Claude Code can explain anything in the code or these notes: ask it to, as often as
  you like. If a word is missing from the glossary, ask for it to be added.
