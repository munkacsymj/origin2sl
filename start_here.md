# Start here

This page is the way into the origin2sl project. It says what the project is, how
the pieces fit together, which documents to read and in what order, and which
computers origin2sl is meant to run on. It ends with a one-page introduction to git,
the tool that keeps the project's history. It assumes no knowledge of astronomy or of
this project. Words in *italics* are explained in the [glossary](docs/glossary.md).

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
  tested without a telescope, using a copy of three real Origin sessions of V426
  Ophiuchi from the night of 2026-08-29 (the *sample tree*: session folders
  `V426_Ophiuchi_2026-08-29_20-43-40`, `_21-40-36` and `_22-36-53`).
- **Phase 2 (next):** working with a real Origin: running origin2sl on real nights,
  reading images straight from the telescope over Wi-Fi, a simple window-based
  program instead of typed commands, and making it robust.
- **Phase 3 (later):** origin2sl sends starlists to the AAVSO itself (*upload mode*).

## 4. What to read, in order

| # | Document | What it is | When |
|---|---|---|---|
| 1 | This page | The overview, and git in one page (section 8) | First |
| 2 | [docs/glossary.md](docs/glossary.md) | Every term the project uses, in plain words | Skim now; come back whenever a word is unfamiliar |
| 3 | [docs/install-windows.md](docs/install-windows.md) | Installing everything on Windows, step by step | Before installing |
| 4 | [docs/user-guide.md](docs/user-guide.md) | Converting a night: copying, running, reading the summary, uploading, the conversion record | Before your first run |
| 5 | [docs/troubleshooting.md](docs/troubleshooting.md) | What each message means and what to do | When something goes wrong |
| 6 | [docs/developer-workflow.md](docs/developer-workflow.md) | How a change is made, checked, reviewed and merged; working with Claude Code | Before your first change |
| 7 | [docs/phase2-tasks.md](docs/phase2-tasks.md) | The Phase 2 tasks, each with "done when" checks | Before starting Phase 2 work |
| 8 | [docs/architecture.md](docs/architecture.md) | How the code is organized and how a run flows through it | Before changing the code |
| 9 | [docs/origin-data.md](docs/origin-data.md) | The files the Origin saves, their headers, and firmware differences | When working with real data |
| 10 | [README.md](README.md) | The project's short front page, with the developer commands | Any time |
| 11 | [docs/cli.md](docs/cli.md) | Every command and option, what the program shows, what happens when a light fails | Before your first run |
| 12 | [PLAN.md](PLAN.md) | The plan: numbered decisions (D1, D2, …), Phase 1 milestones, Phase 2 tasks, open questions | Before starting Phase 2 work. The decision table is worth reading closely |
| 13 | [docs/conversion-record.md](docs/conversion-record.md) | Why and how origin2sl remembers what it has converted | Before changing how runs or folders work |
| 14 | [docs/metadata.md](docs/metadata.md) | Where each value in a starlist (time, place, observer) comes from, and the settings file | When setting up, or when a value looks wrong |
| 15 | [docs/ftp-test-server.md](docs/ftp-test-server.md) | A pretend Origin FTP server for testing | Before working on reading images over FTP |
| 16 | [docs/calibration.md](docs/calibration.md) | How images are calibrated, and the measurements behind it | Only when working on calibration. It is long and detailed; sections 1, 3 and 4 are the core |
| 17 | [docs/original-description.md](docs/original-description.md) | The project's original brief | Background only. Where it differs from PLAN.md, the plan wins |

`CLAUDE.md` is a briefing for Claude Code. You don't need to read it, but Claude
reads it at the start of every session.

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
  and merged by Mark. Section 8 explains what those words mean.
- The tests run with `uv run pytest`. They are quick, need no telescope and no
  internet, and should pass before and after every change.
- Claude Code can explain anything in the code or these notes: ask it to, as often as
  you like. If a word is missing from the glossary, ask for it to be added.

## 8. git in one page

**git** is a program that keeps the complete history of a project's files. Every
saved change is kept, with who made it, when and why, so nothing is ever really lost
and any change can be looked at or undone. **GitHub** is a website that keeps a copy
of a git project online, so several people can work on it, and runs the automatic
tests.

### The words

- **Repository (repo):** one project under git: its files plus their whole history.
  origin2sl's lives on GitHub; your computer has a copy (a *clone*).
- **Commit:** a saved snapshot of some changes, with a short message saying what
  changed and why ("Add the FTP image source"). A project's history is a chain of
  commits.
- **Branch:** a separate line of commits, so work in progress doesn't disturb
  anything else. **`main`** is the official branch. Nobody commits to `main`
  directly; each piece of work gets its own branch, such as `ftp-source`.
- **Push and pull:** *push* sends your new commits from your computer to GitHub;
  *pull* brings other people's commits from GitHub to your computer.
- **Pull request (PR):** a request on GitHub to merge a branch into `main`. GitHub
  shows the changes, runs the tests (*CI*), and Mark reviews them. He may ask for
  changes, which are made as more commits on the same branch.
- **Merge:** adding a branch's commits to `main`, once the PR is approved and the
  tests pass. After that, the branch is finished; new work starts a new branch.

### One piece of work, start to finish

```text
main ──●──●──────────────────●── (after the merge)
           \                /
ftp-source  ●──●──●  → push → pull request → tests + review → merge
```

1. Bring your copy of `main` up to date (pull).
2. Make a new branch for the piece of work.
3. Change files, run the tests, and commit. Repeat as often as you like: small
   commits are easier to review.
4. Push the branch to GitHub and open a pull request.
5. Mark reviews it. Fix anything he asks about with more commits and another push.
6. Mark merges it. Go back to step 1 for the next piece of work.

### The commands

You rarely need to type these: Claude Code can run them for you, and will say what
each one does. They are here so you recognize them.

| Command | What it does |
|---|---|
| `git status` | Shows which branch you are on and which files have changed. Safe to run any time |
| `git switch main` then `git pull` | Go to `main` and bring it up to date |
| `git switch -c ftp-source` | Make a new branch called `ftp-source` and move to it |
| `git add <file>` then `git commit -m "message"` | Save a snapshot of the changes, with a message |
| `git push` | Send the branch's commits to GitHub |
| `git log --oneline` | List recent commits, one per line |
| `gh pr create` | Open a pull request (`gh` is GitHub's own command-line tool) |

### Good habits

- Run `git status` whenever you aren't sure where you are.
- One branch per piece of work, and a new branch after each merge.
- Run `uv run pytest` before every commit.
- Write commit messages that say *why*, not just *what*.
- Never commit passwords, personal details or the big image files. The repository
  is public: anyone can read it.
- If git says something you don't understand, stop and ask Claude Code or Mark
  before trying commands. Almost every mistake can be undone, but some fixes are
  easier before you try anything else.
