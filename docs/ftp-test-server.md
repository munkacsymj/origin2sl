# Test FTP server

The Origin shares its images over Wi-Fi using FTP, a simple, long-established way
of copying files between computers. In Phase 2, origin2sl will read images from the
telescope that way, instead of from a copy made with FileZilla. That code needs to be
tested, but the tests can't depend on a real telescope being switched on nearby.

`origin2sl.devtools.ftp_server` is a small FTP server that stands in for the Origin's.
It lets the FTP image source be written and tested without a telescope, in CI (the
automatic checks on GitHub) and on a laptop. It is built on [pyftpdlib](https://github.com/giampaolo/pyftpdlib),
a development dependency (`uv sync` installs it).

It serves a folder tree:

- **read-only:** listing and downloading only; uploads, deletes, renames and new
  folders are refused;
- **with anonymous login**, as the Origin uses (anonymous FTP arrived in firmware
  1.2.5094, per Celestron's release notes);
- **with the Origin's commands:** like the Origin, it doesn't offer `MLSD`, `MLST`
  or `MFMT` (section "What the real Origin does" below);
- **on this computer only** by default (address 127.0.0.1, which means "this
  computer"), so it is never exposed to the home network.

## Running it by hand

Serve the sample tree (or any folder of Origin images) on port 2121, with
`<sample-tree>` replaced by its folder. A port is a number that picks which service on
a computer to talk to; FTP normally uses 21, and 2121 avoids clashing with a real
server:

```bash
uv run python -m origin2sl.devtools.ftp_server <sample-tree> --port 2121
```

Then point any FTP client at `ftp://127.0.0.1:2121/` with anonymous login. FileZilla
works: host `127.0.0.1`, port `2121`, user `anonymous`, no password. Ctrl+C stops it,
and it prints how many commands it received and any that would have changed something.

`--throttle 500` limits downloads to 500 kB/s, to get a feel for slow Wi-Fi.

## Using it in tests

Two pytest fixtures in `tests/conftest.py`. A fixture is a piece of test setup that
pytest creates for each test that asks for it by name, and cleans up afterwards:

- `ftp_server`: a server for `origin_ftp_root`, a small synthetic tree laid out like
  the Origin's: two session folders in `Astrophotography/`, and a `Calibration/`
  folder with a camera's folder of darks and biases.
- `make_ftp_server(root, **options)`: a server for any folder, with options. All
  servers a test starts are stopped when it ends. A test can run several at once,
  for example to stand in for an Origin that comes back after being switched off:
  each server has its own thread and its own pyftpdlib I/O loop, so starting or
  stopping one doesn't touch the others.

```python
def test_downloads_a_folder(ftp_server):
    ftp = ftplib.FTP()
    ftp.connect(ftp_server.host, ftp_server.port)
    ftp.login()
    ...
    assert ftp_server.unexpected_commands() == []  # D9: nothing but read-only commands
```

### Checking origin2sl never changes the Origin (D9)

Decision D9 says origin2sl must never change anything on the telescope: it may only
list and download files. The server records every command it receives. `unexpected_commands()` returns those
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
- Adding `stall_seconds=S` makes the failure silent first, like an Origin switched
  off mid-transfer: the whole server freezes for `S` seconds, sending nothing and
  answering no one, and then the download fails. A client only notices through its
  own time limit, which is what this tests.

## What the real Origin does

Found in Phase 2 (task 3) with a small read-only Python script using `ftplib`, on an
Origin whose lights were from firmware 1.4.6084 (December 2026). Other firmware may
differ: check again when it changes.

### Login and address

- **Anonymous login** works (`230 Login successful`), on the usual FTP port, 21.
- The name **`origin.local`** finds the Origin on the network, so its numeric address
  isn't needed. (A name ending in `.local` is looked up on the local network itself,
  not on the internet.)
- The welcome line is `220 Welcome to the Origin Astrophotography FTP service.` The
  replies and listing look like those of *vsftpd*, a common Linux FTP server. That
  is a guess from their wording, not something the Origin states.

### Folders

You log in at `/`, which holds two folders:

```text
/Astrophotography/<session folders>     the image tree origin2sl converts
/Calibration/<camera>-<serial>/         the Origin's calibration library, per camera
/Calibration/Collimation/, HotSpots/    pictures from the alignment tools
```

The image tree starts at **`/Astrophotography`**. Each session folder is the same
as a FileZilla copy ([origin-data.md](origin-data.md) section 2).

`/Calibration` is visible over FTP. Each camera that has been used has a folder
named after its model and serial number (for example `Origin678C-…`). The folder
holds many numbered `bias*.fits` and `dark*.fits` files with their `.json` files,
and an `Original` subfolder; there is no `flat.fits`. Each session folder already
has its own master dark and bias (probably copied from here; not checked), so
origin2sl doesn't need this folder. **The FTP image source must start at `/Astrophotography`, not at `/`.**
Started at `/`, the camera folders would look like broken session folders (many
darks, no flat) and fail the run under D6 (one dark and one flat per folder).

### Commands

| Command | What it does | On the Origin |
|---|---|---|
| `LIST` | Lists a folder as text | Yes, Unix `ls -l` style (below) |
| `NLST` | Lists names only | Yes |
| `MLSD`, `MLST` | Lists in a standard machine-readable format | **No**: `500 Unknown command.` |
| `SIZE` | A file's size in bytes | Yes, exact |
| `MDTM` | A file's last-change time | Yes, in UTC (below) |
| `REST` | Start the next download part-way into a file | Yes, and the result is byte-for-byte right |
| `MFMT` | Sets a file's time (a change, so never used) | Not offered |

`FEAT` (the list of extra commands a server offers) says: `EPRT`, `EPSV`, `MDTM`,
`PASV`, `REST STREAM`, `SIZE`, `TVFS`, `UTF8`.

Python's `ftplib` switches the connection to text (ASCII) mode for every listing,
and some servers refuse `SIZE` in that mode. Send `TYPE I` (binary) again after
listing. This is a precaution: the test server (pyftpdlib) refuses `SIZE` in ASCII
mode, but the Origin was never asked, because the probe always switched to binary
first.

### Listing format

```text
drwxrwsr-x    4 1000     1001        12288 Aug 30 01:52 Astrophotography
-rw-rw-r--    1 1000     1001     16819200 Aug 30 00:43 Light0001.fits
drwxrwsr-x    2 1000     1001         4096 Mar 05  2025 Collimation
```

The columns are: type and permissions (`d` for a folder, `-` for a file), link
count, owner, group, size in bytes, date, name. As usual for this format, a file
changed in the last six months shows a time and no year, and an older one shows a
year and no time. So `LIST` never gives a full date and time. Use `MDTM` when the
exact time matters.

### File times are UTC

`MDTM`, and the times in `LIST`, are in **UTC** (the world time standard, the
same everywhere), as the FTP standard says they should be. A light is written
when its exposure ends, so its `MDTM` is its exposure start (`DATE-OBS`, in local
time, converted to UTC by taking off `TIMEZONE`) plus its exposure time plus about
a second. For example, `DATE-OBS` 20:43:43 with `TIMEZONE` -0400 and a 10 s
exposure would give an `MDTM` time of about 00:43:54 UTC the next day.

### Speed

About **7 MB/s** over one connection: a light (16.8 MB) in about 2.5 s, a session
of 31 files (521 MB) in about 75 s. A night of about 6 GB would take about 15
minutes. This depends on the Wi-Fi.

### The power button pressed mid-transfer

A whole session folder was being downloaded when the Origin's power button was
pressed, and the Origin was switched back on straight away.

| Seconds after the press | What a client sees |
|---|---|
| 0 | Data stops arriving. **No error, and the connection isn't closed**: it just goes silent |
| 20 | The client's own read time limit (20 s) gives up on the transfer |
| up to about 35 | The name `origin.local` can't be found (`getaddrinfo failed`) |
| about 35 to 55 | The Origin is back on the network but refuses connections: FTP isn't running yet |
| about 75 | FTP works again. The download resumed with `REST` where it stopped |

Every file arrived complete. The resumed light was byte-for-byte identical to a
fresh full download of it.

A second try, two days later, during a conversion with origin2sl's own FTP source
(`origin2sl convert ftp://...`), went differently:

- The Origin **closed the connection** ("connection forcibly closed by the remote
  host") rather than going silent.
- `origin.local` still couldn't be found **more than 3 minutes** after the press,
  although the Origin had been switched back on. Whether the Origin was slow to
  restart or the Wi-Fi was slow to reconnect isn't known.
- The source, which then retried for 3 minutes, stopped with "lost contact". The 9
  lights converted before the press were recorded; nothing else was. Run again once
  the Origin was back, it converted exactly the 21 remaining lights: 30 `.star`
  files, each light recorded once.

So a switched-off Origin may go silent or close the connection, and may take
anywhere from about 75 s to several minutes to serve files again. The source now
retries for 10 minutes.

### A session being recorded

A session folder was watched over FTP while the Origin recorded it
([origin-data.md](origin-data.md), "While a session is recording"). The dark and
flat are written first. Each light is written in place over a few seconds, so a
light can be listed, even at 0 bytes, and downloaded before it is finished: 2 of
33 were read short. `info.json` is there from the start and rewritten, so it can't
be a "finished" signal.

Neither the listing nor a file's size says a light is finished. The FITS file
itself does: origin2sl checks that the header and every pixel are there
(`fits_is_complete`) and skips a light that is cut short, to convert it on a later
run. That check caught both short reads, so origin2sl doesn't copy sessions into a
staging folder first (decision D12 in `PLAN.md`).
`tests/test_ftp_source.py` tests lights cut short in the pixels, after the header
only, and empty.

### What the FTP image source needs from this

For task 4 ([phase2-tasks.md](phase2-tasks.md)):

- Start at `/Astrophotography`.
- List with `NLST` or `LIST`, never `MLSD`. Take sizes from `SIZE` and exact times
  from `MDTM`.
- Put a time limit on every read. A connection to an Origin that has gone away may
  just go silent, so without a time limit the download would wait forever.
- Treat "name not found", "connection refused" and "connection closed" as
  temporary while the Origin restarts, and keep retrying for several minutes (the
  source uses 10) before reporting it offline.
- Resume part-done files with `REST`.
- Don't trust the listing to say a light is finished: check the downloaded FITS
  file is complete, and leave a short one for a later run.

### Still not known

- Whether the Origin goes to sleep on its own when idle, and if so whether FTP keeps
  working while it sleeps.
- Whether an idle FTP connection is dropped after a while.
- Whether several connections at once are allowed, and whether they are faster.
- Whether the address behind `origin.local` changes.

### What the test server copies, and what it doesn't yet

The test server now copies the Origin's commands: no `MLSD`, `MLST` or `MFMT`
(`ORIGIN_LACKS` in `ftp_server.py`). The `ftp_server` fixture serves a tree laid out
like the Origin's. `Faults(stall_seconds=...)` copies the silent stall of an
Origin switched off mid-transfer. The FTP image source (`ftp_source.py`) is tested
against all of these in `tests/test_ftp_source.py`.

It doesn't copy the Origin disappearing from the network and refusing connections
while it restarts. The source treats those as "try again", like a timeout, and a
test stops the server outright to check that the source gives up in the end.
