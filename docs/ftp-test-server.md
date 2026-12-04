# Test FTP server

`origin2sl.devtools.ftp_server` is a small FTP server that stands in for the Origin's.
It lets the FTP image source (Phase 2) be written and tested without a telescope, in
CI and on a laptop. It is built on [pyftpdlib](https://github.com/giampaolo/pyftpdlib),
a development dependency (`uv sync` installs it).

It serves a folder tree:

- **read-only:** listing and downloading only; uploads, deletes, renames and new
  folders are refused;
- **with anonymous login**, as the Origin is expected to use (anonymous FTP arrived in
  firmware 1.2.5094, per Celestron's release notes);
- **on this computer only** by default (127.0.0.1), so it is never exposed to the home
  network.

## Running it by hand

Serve the sample tree (or any folder of Origin images) on port 2121, with
`<sample-tree>` replaced by its folder:

```bash
uv run python -m origin2sl.devtools.ftp_server <sample-tree> --port 2121
```

Then point any FTP client at `ftp://127.0.0.1:2121/` with anonymous login. FileZilla
works: host `127.0.0.1`, port `2121`, user `anonymous`, no password. Ctrl+C stops it,
and it prints how many commands it received and any that would have changed something.

`--throttle 500` limits downloads to 500 kB/s, to get a feel for slow Wi-Fi.

## Using it in tests

Two pytest fixtures in `tests/conftest.py`:

- `ftp_server`: a server for the small synthetic two-folder tree (`image_root`).
- `make_ftp_server(root, **options)`: a server for any folder, with options. All
  servers a test starts are stopped when it ends.

```python
def test_downloads_a_folder(ftp_server):
    ftp = ftplib.FTP()
    ftp.connect(ftp_server.host, ftp_server.port)
    ftp.login()
    ...
    assert ftp_server.unexpected_commands() == []  # D9: nothing but read-only commands
```

### Checking origin2sl never changes the Origin (D9)

The server records every command it receives. `unexpected_commands()` returns those
outside `READ_ONLY_COMMANDS` (login, navigation, listing, `SIZE`, `MDTM`, `RETR`,
`REST`, `ABOR`, and the like). Every test of the FTP source should end by asserting it
is empty. The server's permissions also refuse writes, so a mistake can't damage a
test tree either.

### Slow and dropped connections

- `throttle=<bytes per second>` limits download speed. pyftpdlib throttles by pausing
  once each second's quota is used, so the effect shows only on files several times
  larger than the limit.
- `faults=Faults(fail_after_bytes=N, files="Light0003.fits", times=1)` makes downloads
  of matching files (a glob on the file name) fail after `N` bytes, the given number
  of times per file, and then succeed. The client sees an error and keeps the bytes it
  got, so tests can check retries and resuming with `REST`.

## What isn't known about the real Origin

This server behaves like a standard FTP server. How the Origin's own FTP server
behaves is a Phase 2 reconnaissance question (PLAN.md open items):

- the login it expects, and the folder the image tree starts from;
- its listing format, and whether it supports `MLSD`, `SIZE`, `MDTM` and `REST`;
- whether timestamps are UTC, local time, or missing;
- how it behaves when the telescope goes to sleep mid-transfer.

When those answers are in, the test server should be changed to match the Origin
where it differs (for example, turning off `MLSD` if the Origin lacks it), so the
tests keep reflecting the real telescope.
