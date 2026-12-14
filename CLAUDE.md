# CLAUDE.md

Briefing for Claude Code sessions in this repository. It is not user documentation.

## What this is

origin2sl converts raw light frames (`Light*.fits`) from a Celestron Origin smart
telescope into AAVSO starlist (`.star`) files. For each light it calibrates the
frame with its session folder's dark, flat and bias (`calibration.py`), then runs
bandaid photometry in memory (`photometry.py`) and writes one `.star` file. A
conversion record (SQLite) makes sure no light is ever converted twice.

Overview and reading order for people: `start_here.md`. Code map: `docs/architecture.md`.
Phase 2 tasks and their "done when" checks: `docs/phase2-tasks.md`. Workflow:
`docs/developer-workflow.md`. Origin files and headers: `docs/origin-data.md`. Terms: `docs/glossary.md`. Plan, decision log (D1–D14), milestones and open items:
`PLAN.md`.
Original brief (background only; the plan wins where they differ):
`docs/original-description.md`.

## Who you are working with

- **Mark** owns the repository (`munkacsymj/origin2sl`), built Phase 1 on Ubuntu,
  and reviews and merges every PR. He has no telescope; Phase 1 was developed against
  a copied sample tree that is not in the repo.
- **The Phase 2 developer** owns an Origin and works on Windows, mostly through
  Claude Code. They are new to astronomy and photometry and have limited Python
  experience. With them:
  - Explain astronomy, photometry and software terms in plain words the first time
    they come up, and point to `docs/glossary.md`. Add any new term to the glossary.
  - Work in small steps, say what each command does before running it, and run the
    tests after each change.
  - Give Windows commands (PowerShell). `uv run ...` works the same on every OS.
  - Explain *why* a project rule exists when it blocks something they want to do.
- **The repo is public.** Never write anyone's personal details into it: no names
  other than Mark's, no home-folder paths, no details of the Phase 2 developer's
  home, equipment or schedule, no real camera serials or GPS positions from their
  data. Refer to people by role. Keep such details in conversation or local notes.

## Rules that must not be broken

- **D9: never change anything on the Origin.** The FTP source may only list and
  download. No delete, rename, upload or mkdir. Every FTP-source test ends with
  `assert ftp_server.unexpected_commands() == []`.
- **D11: a light is converted at most once, ever.** Never reconvert a recorded light
  automatically: not because its `.star` file is missing (observers delete them after
  uploading), not because calibration files changed, not on a re-copy or a different
  root or output folder. The frame key is camera ID + session folder name + light
  name. The record is per user, never pruned. Any redo must be an explicit user
  option. A duplicate starlist wastes the observer's time.
- **D10: calibration is per folder.** Each folder's lights use that folder's own dark
  and flat. Real Origin data has different calibration files in different folders,
  even though the sample's are identical. Reuse a loaded master only when its
  checksum matches.
- **D6: a folder without exactly one `dark*.fits` and one `flat.fits` is a loud
  error.** It skips that folder and fails the run at the end.
- Only failures that belong to the light itself (too few stars, no plate solution
  and the other bandaid errors listed in `docs/conversion-record.md` section 1) are
  recorded as `unusable`. Anything that might go away (network, settings, metadata)
  is not recorded, so it is retried.
- `.star` files are written to a temp name and renamed, so a partial file is never
  left behind.

## Commands

```bash
uv sync                  # install origin2sl and the dev tools into .venv
uv run pytest            # all tests (fast; synthetic data, no network)
uv run ruff check        # lint (CI fails on any finding)
uv run ruff format       # format (CI checks it)
uv run origin2sl --help  # the program
uv run origin2sl gui     # the window (tkinter)
uv run python -m origin2sl.devtools.ftp_server <folder> --port 2121   # test FTP server
```

Run `uv run ruff check`, `uv run ruff format` and `uv run pytest` before every
commit. CI runs lint and the tests on Ubuntu and Windows, Python 3.12 and 3.13, on
every PR. macOS is a target but effectively untested: its weekly run
(`macos-weekly.yml`) is unreliable on GitHub and not required. Keep Windows green: Mark can't test Windows locally.

Code style: ruff with numpy-style docstrings required (`D` rules) outside `tests/`,
line length 88, `pathlib` over `os.path`.

## Layout

| Path | What |
|---|---|
| `src/origin2sl/cli.py` | Command line: `convert`, `gui`, `init-config`, `paths` (`docs/cli.md`); `run_conversion` is shared with the GUI |
| `src/origin2sl/gui.py` | The window (`tkinter`): `Window`, and `Job`, which runs a conversion in a background thread (`docs/cli.md` section 3) |
| `src/origin2sl/runner.py` | Drives a run: folders, record, calibration, photometry, output |
| `src/origin2sl/sources.py` | Image-source layer: `LocalSource` (a folder), `walk` |
| `src/origin2sl/ftp_source.py` | `FTPSource`: reads the Origin over FTP (`ftp://` address), retries and resumes |
| `src/origin2sl/raw_copy.py` | `--save-raw`: saves the raw files a run downloads, in the Origin's layout (D14) |
| `src/origin2sl/folders.py` | Session-folder checks and file classification (D6) |
| `src/origin2sl/calibration.py` | Dark/flat/bias calibration and saturation (`docs/calibration.md`) |
| `src/origin2sl/photometry.py` | bandaid calls (`prepare_batch`, `process_frame`), unusable-light errors |
| `src/origin2sl/metadata.py`, `config.py` | Per-frame metadata and the settings file (`docs/metadata.md`) |
| `src/origin2sl/record.py` | Conversion record (`docs/conversion-record.md`) |
| `src/origin2sl/devtools/ftp_server.py` | Test FTP server (`docs/ftp-test-server.md`) |
| `tests/` | pytest; `conftest.py` has the synthetic image tree and FTP fixtures |

## bandaid

bandaid (upstream `mwcraig/bandaid`) comes from the fork `munkacsymj/bandaid`,
pinned to one commit on its `origin-support` branch in `pyproject.toml`. Don't wait
for upstream: put needed changes on the fork, as separate topic commits that can each
become an upstream PR, and move the pin deliberately (then `uv lock`). bandaid needs a
network connection at run time (Gaia queries; the centroiding model on first use).
Prefer passing per-frame values through `process_frame`'s user metadata over changing
bandaid.

## Git and PRs

- `main` is protected (owner approval and passing CI). Never commit to `main`. Start
  each piece of work on a new branch from an up-to-date `main`.
- Mark merges quickly. Before pushing more commits to a PR's branch, check that the
  PR is still open (`gh pr view <n> --json state`). If it has merged, start a new
  branch from the updated `main`. Report what a PR actually contains.
- Commit and open PRs only when asked.

## Documentation

- Notes are in `docs/`; each is the reference for its topic. When behavior changes,
  update the note in the same PR.
- New project decisions go in `PLAN.md`'s decision table with the next D number and
  the date. Mark milestone status there when work lands.
- Write plainly for a reader new to the subject: short sentences, a term defined or
  linked to the glossary on first use, a decision number glossed the first time a
  note uses it (for example "D6 (one dark and one flat per folder)").
