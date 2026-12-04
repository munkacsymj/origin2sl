# origin2sl

origin2sl turns the pictures a Celestron Origin smart telescope takes into starlists
for the AAVSO (American Association of Variable Star Observers). A starlist (`.star`
file) lists every star measured in one picture, with its brightness; the AAVSO uses
starlists to follow stars whose brightness changes.

**New to the project? Read [start_here.md](start_here.md) first.** Unfamiliar words
are explained in [docs/glossary.md](docs/glossary.md).

For each light (a `Light*.fits` picture of the sky), origin2sl:

1. calibrates it with its session folder's dark, flat and bias frames, which removes
   the camera's own effects, and
2. measures every star in it with [bandaid](https://github.com/mwcraig/bandaid)
   and writes one `.star` file.

The `.star` files go into a folder tree that mirrors the telescope's session folders.
A conversion record lets an interrupted run pick up where it stopped, and makes sure
no light is ever converted twice ([docs/conversion-record.md](docs/conversion-record.md)).

**Status:** Phase 1 (the command-line converter) is nearly complete. Only save-only
mode exists: origin2sl saves `.star` files, and the observer uploads them to the
AAVSO. Sending them automatically (upload mode) is planned for Phase 3.

## Use

To install on Windows, follow [docs/install-windows.md](docs/install-windows.md). The
[user guide](docs/user-guide.md) walks through converting a night, and
[docs/troubleshooting.md](docs/troubleshooting.md) explains the messages.

origin2sl is run from a terminal (on Windows, PowerShell). For now it is run from the
repository folder after `uv sync` (see Development below), so each command starts
with `uv run`:

```bash
uv run origin2sl init-config --observer XYZ   # once: write the settings file
uv run origin2sl convert <copy-of-origin-images> -o <star-folder>
uv run origin2sl paths                        # where the settings and record are
```

`XYZ` stands for your AAVSO observer code. On Windows the folders look like
`C:\Users\you\Origin` and `C:\Users\you\stars`.

Copy the night's images off the Origin (for example with FileZilla) and **let the copy
finish before running `convert`**. It needs a network connection: bandaid downloads
star catalogs from Gaia. [docs/cli.md](docs/cli.md) lists the options, such as
`--since` and `--dry-run`.

## Development

origin2sl uses [uv](https://docs.astral.sh/uv/) and needs Python 3.12 or newer.

```bash
uv sync                  # create .venv and install origin2sl plus dev tools
uv run pytest            # run the tests
uv run ruff check        # lint
uv run ruff format       # format
uv run origin2sl --help  # run the command-line program
```

`uv sync` needs git installed, because bandaid is downloaded from GitHub.

CI (automatic checks on GitHub) runs the lint job and the tests on Ubuntu and Windows
with Python 3.12 and 3.13 for every pull request and every push to `main`. macOS has
a weekly run, but GitHub's macOS machines are often unavailable, so macOS is
effectively untested ([start_here.md](start_here.md) section 5).

A local FTP server that stands in for the Origin's is included for testing; see
[docs/ftp-test-server.md](docs/ftp-test-server.md):

```bash
uv run python -m origin2sl.devtools.ftp_server <folder> --port 2121
```
