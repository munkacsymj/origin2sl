# origin2sl

Converts raw image frames from a Celestron Origin smart telescope into AAVSO
starlist (`.star`) files.

For each `Light*.fits` frame, origin2sl:

1. calibrates it with the session's dark and flat frames, and
2. photometers the calibrated frame with [bandaid](https://github.com/mwcraig/bandaid)
   and writes one `.star` file.

Output goes to a local folder tree that mirrors the telescope's folder structure.
A local record of converted frames lets an interrupted run pick up where it stopped.

**Status:** early development. Only save-only mode (no upload to AAVSO) is planned
for the first release.

## Development

origin2sl uses [uv](https://docs.astral.sh/uv/) and needs Python 3.12 or newer.

```bash
uv sync                  # create .venv and install origin2sl plus dev tools
uv run pytest            # run the tests
uv run ruff check        # lint
uv run ruff format       # format
uv run origin2sl --help  # run the command-line program
```

CI runs the lint job and the tests on Ubuntu, Windows and macOS with Python 3.12
and 3.13 for every pull request and every push to `main`.
