# origin2sl

Converts raw image frames from a Celestron Origin smart telescope into AAVSO
starlist (`.star`) files.

For each `Light*.fits` frame, origin2sl:

1. calibrates it with the session's dark and flat frames, and
2. photometers the calibrated frame with [bandaid](https://github.com/mwcraig/bandaid)
   and writes one `.star` file.

Output goes to a local folder tree that mirrors the telescope's folder structure.
A record of converted frames lets an interrupted run pick up where it stopped, and
makes sure no frame is ever converted twice (see `docs/conversion-record.md`).

New to the project? Read [start_here.md](start_here.md) first.

**Status:** early development. Only save-only mode (no upload to AAVSO) is planned
for the first release.

## Use

```bash
origin2sl init-config --observer XYZ   # once: write the settings file
origin2sl convert <copy-of-origin-images> -o <star-folder>
origin2sl paths                         # where the settings and record are
```

Copy the night's images off the Origin (for example with FileZilla) and let the copy
finish before running `convert`. It needs a network connection (bandaid downloads Gaia
star catalogs). See `docs/cli.md` for the options, such as `--since` and `--dry-run`.

## Development

origin2sl uses [uv](https://docs.astral.sh/uv/) and needs Python 3.12 or newer.

```bash
uv sync                  # create .venv and install origin2sl plus dev tools
uv run pytest            # run the tests
uv run ruff check        # lint
uv run ruff format       # format
uv run origin2sl --help  # run the command-line program
```

CI runs the lint job and the tests on Ubuntu and Windows with Python 3.12 and 3.13
for every pull request and every push to `main`, and on macOS once a week.

A local FTP server that stands in for the Origin's is included for testing; see
`docs/ftp-test-server.md`:

```bash
uv run python -m origin2sl.devtools.ftp_server <folder> --port 2121
```
