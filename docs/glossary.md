# Glossary

The words this project uses, in plain language. The terms are in four groups:

1. [Astronomy and photometry](#1-astronomy-and-photometry): the science.
2. [Images and calibration](#2-images-and-calibration): what is in an image file, and how it is cleaned up.
3. [The AAVSO and this project](#3-the-aavso-and-this-project): organizations, tools and project words.
4. [Software and tools](#4-software-and-tools): programming and computer words.

Terms are in alphabetical order within each group. A word in *italics* has its own
entry. When a note uses a word that isn't here, it should be added.

## 1. Astronomy and photometry

**Aperture photometry.** A way to measure a star's brightness: add up the light in a
small circle (the aperture) around the star, then subtract the *sky background*,
measured in a ring around the circle. *bandaid* does this for every star it finds.

**Arcsecond (″).** A unit of angle on the sky: 1/3600 of a degree. The full Moon is
about 1,800″ across. See *plate scale*.

**Centroid.** The exact center of a star's image, usually between pixels. bandaid
finds centroids with a small trained model (the "centroiding model"), which it
downloads the first time it runs on a computer.

**Comparison star.** A star of known, steady brightness in the same image as the
star being measured. See *differential photometry*.

**Differential photometry.** Measuring a star's brightness by comparing it with
*comparison stars* in the same image, instead of measuring it absolutely. Anything
that dims or brightens every star equally (thin cloud, the camera's sensitivity)
cancels out. This is why some calibration details, such as a constant factor per
color, don't change the results.

**Field.** The patch of sky an image shows.

**FWHM (full width at half maximum).** How wide a star's image is, measured where its
brightness falls to half its peak. It depends on focus and on how steady the air
is. bandaid measures it once per *session folder*, from the first good light.

**Gaia.** A European Space Agency spacecraft that measured the positions and
brightnesses of more than a billion stars. bandaid downloads the part of the Gaia
catalog that covers each *field*, to recognize the stars and get their known
brightness. That is why origin2sl needs a network connection.

**ICRS.** The standard system of sky coordinates that star catalogs such as Gaia
use. Starlists say they use it (`refframe`).

**Magnitude.** Astronomers' brightness scale. Bigger numbers are fainter: a
magnitude 10 star is fainter than a magnitude 8 star. A difference of 5 magnitudes
is a factor of 100 in brightness.

**Photometry.** Measuring how bright things are. For this project, measuring the
brightness of every star in an image.

**Plate scale.** How much sky one pixel covers, in *arcseconds* per pixel. About
1.23″ per pixel for the Origin's 678 camera.

**Plate solution (plate solving).** Working out exactly which part of the sky an
image shows, by matching its pattern of stars to a catalog. The result is a *WCS*.
A light with no plate solution (often because of cloud) can't be measured; origin2sl
records it as *unusable*.

**Session.** One continuous observation of one target, from start to stop. The Origin
saves each session in its own *session folder*.

**Sky background.** The faint glow of the night sky (moonlight, city light, the
air itself) that is in every pixel. Photometry subtracts it.

**Smart telescope.** A small, fully automatic telescope with a built-in camera,
controlled from a phone or tablet. It finds its target, tracks it and takes images by
itself. The Celestron Origin, the Seestar S50 and the Dwarf Mini are examples.

**Target.** The object a session points at, usually a *variable star*. The Origin
puts its name in the session folder's name (for example `V426_Ophiuchi_...`).

**Variable star.** A star whose brightness changes. Measuring those changes is what
the *AAVSO* collects data for. V426 Ophiuchi, the target of the sample data, is one.

## 2. Images and calibration

**ADU (analog-to-digital unit).** The number a camera records for one pixel. It is
proportional to the light that pixel collected (plus offsets). The Origin's files use
16-bit numbers, so every pixel is between 0 and 65,535 ADU.

**Bad pixel.** A pixel origin2sl can't trust after calibration: saturated in the
dark, very hot in the dark, or nearly zero in the flat. origin2sl sets it to *S_cal*,
so a star that falls on it is marked as saturated instead of being measured wrongly.

**Bayer pattern.** Color cameras put a grid of tiny red, green and blue filters over
the pixels, repeating every 2×2 pixels. The pattern is named by reading its top two
rows left to right: the 2026 Origin data is `GBRG` (green, blue / red, green). Each
color's pixels form a *Bayer channel*; the two greens are often called G1 and G2.
bandaid measures each channel separately.

**Bias (bias frame).** An image with essentially no exposure time (0.001 s). It shows
the *pedestal* and any fixed pattern the camera adds to every image. File:
`bias*.fits`.

**Calibration.** Removing the camera's own effects from a *light* so that what
remains is light from the sky: subtract the *dark*, divide by the *flat*. In short,
`calibrated = (light − dark) / flat`; `docs/calibration.md` has the details.

**Calibration frames (calibration files).** The *dark*, *flat* and *bias* together.

**Dark (dark frame).** An image taken with no light reaching the sensor, with the
same exposure as the lights. It shows the signal the sensor makes by itself from
heat (dark current), which is strongest in *hot pixels*. Subtracting it removes that
signal from the lights. File: `dark*.fits`.

**Exposure (exposure time).** How long the camera collects light for one image, in
seconds. FITS keyword `EXPTIME`. The sample's lights are 10 s each.

**FITS.** The standard file format for astronomical images (`.fits`). A FITS file has
a *header* followed by the pixel values.

**Flat (flat frame, flat field).** An image of an evenly lit surface. It shows how
the sensitivity changes across the image: darker corners (*vignetting*), dust
shadows, pixels that respond a little more or less. Dividing a light by a normalized
flat evens these out. File: `flat.fits`.

**Gain.** How many electrons (units of light detected) one *ADU* stands for, written
e-/ADU. bandaid needs it to estimate how uncertain each brightness measurement is.
The Origin's gain hasn't been measured properly yet; see *photon transfer*.

**Header, header keyword.** The text part of a FITS file: lines of `KEYWORD = value`,
such as `EXPTIME = 10.0` or `DATE-OBS = '2026-08-29T22:36:56'`. `docs/metadata.md`
lists the ones origin2sl uses.

**Hot pixel.** A pixel that makes much more dark current than the rest. Hot pixels
look like bright dots in a dark frame. Without dark subtraction they would look like
faint stars.

**ISO.** A camera's amplification setting. At a higher ISO the same light gives
bigger ADU numbers. FITS keyword `ISOSPEED`. Dark signal grows with ISO, so a dark
taken at a different ISO from the lights has to be scaled (D3).

**Largest usable ADU value.** The highest pixel value in a frame that can still be
trusted. bandaid flags stars brighter than this as saturated, and the value is
written into each starlist (`largest_usable_adu_value`). origin2sl sets it to
*S_cal* for each frame.

**Light (light frame).** An image of the sky: the images origin2sl converts. On the
Origin they are named `Light0001.fits`, `Light0002.fits`, and so on. "Frame" on its
own usually means a light.

**Linearity.** Whether a pixel's value is proportional to the light it receives.
Near the top of its range a sensor may stop being linear before it *saturates*.
`linear_fraction` in `docs/calibration.md` is the safety margin for this.

**Master (master frame).** A calibration frame made by averaging many frames, which
reduces noise. The Origin saves masters; the header keyword `NSTACK` says how many
frames went into one.

**Median.** The middle value of a set of numbers when they are sorted. The notes use
it as a typical value that a few extreme pixels can't pull off.

**Normalize.** Divide by a typical value so the typical value becomes 1. The flat is
normalized so that dividing by it doesn't change the overall brightness.

**Pedestal.** A constant offset (about 5,000 ADU on the Origin) that the camera adds
to every pixel so noise never pushes a value below zero. It isn't light and has to be
removed. The *bias* measures it.

**Percentile.** The value below which a given percentage of the numbers fall. The
99.9th percentile of a frame is brighter than 99.9% of its pixels.

**Photon transfer.** A standard measurement of a camera's *gain*, made from pairs of
flats at different brightness levels. An open item for the Origin.

**Pile-up.** Many pixels on exactly the same highest value, with nothing above it.
It shows where a camera's values stop (its ceiling). origin2sl's `"auto"`
saturation setting looks for it.

**Raw frame.** A frame exactly as the telescope saved it, before origin2sl
calibrates it.

**Read noise.** Noise the camera electronics add each time an image is read out,
even with no light.

**S_cal.** origin2sl's name for the saturation ceiling of one calibrated frame. Every
saturated or bad pixel is set to it, and it is passed to bandaid as the frame's
*largest usable ADU value*. `docs/calibration.md` section 3.5.

**Saturation.** A pixel that received more light than it can record stops at a
maximum value, so its true brightness is lost. A star whose brightest pixels are
saturated can't be measured accurately and has to be flagged.

**Stacking, stacked image.** Lining up and combining many lights into one cleaner
picture. The Origin saves one as `FinalStackedMaster.tiff`. origin2sl ignores it and
converts each light on its own.

**Standard deviation (σ, "sigma").** A measure of how spread out numbers are around
their average. "5σ below the sky" means much darker than noise alone would explain.

**Vignetting.** Darkening toward the corners of an image, caused by the optics. The
flat corrects it.

**WCS (world coordinate system).** Header keywords that say which point on the sky
each pixel looks at. The Origin writes an approximate WCS from the mount's pointing;
bandaid's *plate solution* makes it exact.

**White balance.** Multiplying each color by its own factor so a picture's colors
look natural. Old Origin firmware (1.0.4194) did this to the raw data, which changes
how it has to be calibrated (`docs/calibration.md` 2.1).

## 3. The AAVSO and this project

**AAVSO.** The American Association of Variable Star Observers: an international
organization that collects brightness measurements of variable stars, mostly from
volunteers, and makes them available to researchers.

**AAVSO observer code.** A short code (1 to 6 letters or digits) that the AAVSO gives
each observer. Every starlist carries one. It is the only setting origin2sl requires.

**bandaid.** The Python package that does origin2sl's *photometry*: it finds the
stars, *plate solves* the image, measures every star against *Gaia*, and writes the
*starlist*. It was written for the Seestar S50 smart telescope
(<https://github.com/mwcraig/bandaid>). origin2sl uses a *fork* of it; see
*origin-support*.

**Camera (178, 678).** Origins come with one of two cameras. The 678 makes
3856×2180-pixel images and is the one in the 2026 sample; the 178 probably makes
3056×2048 images. The `CAMERA` header keyword gives the model and serial number,
for example `Origin678C-` followed by a serial.

**Celestron Origin.** The smart telescope this project is for. Celestron is the
company that makes it.

**Conversion record.** origin2sl's list of every light it has converted, kept in one
*SQLite* file per user. It makes sure a light is converted **at most once, ever**
(D11), so the observer never sends the AAVSO a duplicate starlist.
`docs/conversion-record.md`.

**Converted, unusable (outcomes).** The two results the conversion record stores
for a light. *Converted*: a starlist was written. *Unusable*: the light can't give a
starlist (too few stars, no plate solution, usually because of cloud), so it isn't
tried again. Other failures, such as no network, aren't recorded and are retried on
the next run.

**Decision (D1, D2, …).** A numbered project decision, listed with its date in the
decision table in `PLAN.md`. The notes refer to decisions by number, for example D6.

**Dwarf Mini, Seestar S50.** Two other smart telescopes. bandaid was written for the
Seestar; Dwarf Mini data was used to check that the calibration design isn't
Origin-specific.

**Firmware.** The software inside the telescope. Origin firmware versions look like
`1.4.6084`; the header keyword `CREATOR` gives it (`Origin 1.4.6084`). Different
versions write different headers and can process the data differently.

**Fork, `origin-support`.** origin2sl uses its own copy (*fork*) of bandaid, at
<https://github.com/munkacsymj/bandaid>, so it can add what the Origin needs
without waiting for bandaid's authors. The Origin changes are on that fork's
`origin-support` *branch*. origin2sl is *pinned* to one commit there
(`pyproject.toml`). The changes are offered back to bandaid as pull requests.

**Frame key.** How the conversion record names a light:
`<camera>/<session folder name>/<light file name>`. It doesn't depend on where the
files were copied to, so copying a night again doesn't cause a second conversion.

**Image root (`ORIGIN_ROOT`).** The folder origin2sl reads images from: the top of a
copy of the Origin's images, containing the session folders.

**Image source (image-source layer).** The part of origin2sl that lists and reads the
image files. Today the only source is a local folder. Phase 2 adds an FTP source that
reads straight from the telescope. The rest of origin2sl works the same with either.

**image2sl.** An earlier AAVSO STWG tool that calibrates images and makes starlists.
origin2sl took some calibration ideas from it.

**`info.json`.** A small file the Origin writes in each session folder, describing
the session (time, GPS position, camera settings). origin2sl uses it when a frame's
header lacks a value.

**Instrument profile.** A description, inside bandaid, of one kind of telescope: its
camera, which header keywords hold which values, its default settings. origin2sl uses
the `Origin` profile from the fork.

**Loud error, quiet warning.** The notes' shorthand for two kinds of problem. A loud
error stops that folder and makes the run fail, so someone looks at it (D6). A quiet
warning is one line in the log, and the run carries on (D3).

**Metadata.** Information about an observation rather than the image itself: when,
where, who, with what equipment. `docs/metadata.md` says where each value comes from.

**Milestone.** One numbered step of Phase 1 work in `PLAN.md`.

**origin2sl.** This program: it turns Origin lights into AAVSO starlists.

**Output tree.** The folder origin2sl writes `.star` files to (`-o OUTPUT`). Its
folders mirror the session folders in the image root.

**Phase 1, 2, 3.** The project's stages (`PLAN.md`). Phase 1: the command-line
converter, built and tested without a telescope. Phase 2: working with a real Origin
(reading by FTP, a simple window-based program, robustness). Phase 3: sending
starlists to the AAVSO automatically (*upload mode*).

**Sample tree.** A copy of three real Origin sessions of V426 Ophiuchi, taken on the
night of 2026-08-29 at ISO 100, used to develop and check Phase 1. Its session
folders are `V426_Ophiuchi_2026-08-29_20-43-40`, `V426_Ophiuchi_2026-08-29_21-40-36`
and `V426_Ophiuchi_2026-08-29_22-36-53`, with 120 lights each (360 in all, about
6 GB). The copy is in a folder called `V426_Ophi_Aug29_ISO_100`. It is too large for
the repository.

**Save-only mode, upload mode.** In save-only mode (the only mode so far) origin2sl
saves `.star` files and the observer uploads them to the AAVSO in a web browser. In
upload mode (Phase 3) origin2sl will send them itself.

**Session folder.** The folder the Origin makes for one session, named after the
target and the start date and time, for example
`V426_Ophiuchi_2026-08-29_20-43-40`. It holds the lights and that session's
calibration frames. Each folder's lights use that folder's own dark and flat (D10).

**Settings file.** origin2sl's settings, in a *TOML* file called `config.toml`:
the observer code, the site's elevation and a few fallbacks. `docs/metadata.md`
section 3.

**Starlist (`.star` file).** A *JSON* file listing every star measured in one image:
its position and brightness measurements, plus the observation's *metadata*.
origin2sl makes one per light. The format is defined by the AAVSO's
*starlist schema*.

**Starlist pipeline.** The AAVSO STWG's server system that receives starlists and
turns them into variable-star measurements. It rejects a starlist it has already
received (a duplicate).

**Starlist schema (`aavso-starlist-schema`).** The formal definition of what a
valid starlist must contain. Each starlist states the schema version it follows
(`schema_version`; 1.0.0 since December 2026). origin2sl writes the version of
the schema package bandaid is pinned with.

**STWG.** The AAVSO's Smart Telescope Working Group, which this project belongs to.

**User metadata.** Values origin2sl hands to bandaid for each frame (observer code,
time zone, *S_cal* and so on). bandaid uses them in place of what the header says.

## 4. Software and tools

**`127.0.0.1`, localhost.** The address a computer uses for itself. A server on
127.0.0.1 can only be reached from that computer, not from the network.

**Anonymous login.** Signing in to an FTP server as `anonymous`, with no password.
The Origin's FTP server works this way.

**Branch.** A separate line of work in a *git* repository. New work is done on a
branch and joins `main` through a *pull request*.

**Checksum (SHA-256).** A long number computed from a file's contents. Two files
with the same checksum are, for practical purposes, identical. The conversion record
stores the checksums of the calibration files each light used.

**CI (continuous integration), GitHub Actions.** Automatic checks GitHub runs on every
pull request: *lint* and the tests, on Ubuntu (Linux) and Windows, with Python 3.12
and 3.13. A pull request can't be merged until they pass.

**Claude Code.** An AI coding assistant that reads the code, runs commands and makes
changes when asked. `CLAUDE.md` is its project briefing.

**Command line, terminal.** A text window for typing commands (on Windows,
PowerShell or Windows Terminal). origin2sl is run from one for now.

**Commit.** A saved snapshot of changes in git, with a message saying what changed.

**Dependency.** Another package a program needs. origin2sl's are listed in
`pyproject.toml`.

**Dry run (`--dry-run`).** Running a command so it only reports what it would do,
without doing it.

**Environment variable.** A named setting the operating system passes to programs,
such as `ORIGIN2SL_CONFIG`. Mostly used for testing.

**Exit status.** A number a program returns when it finishes: 0 means success, other
numbers mean kinds of failure. `docs/cli.md` lists origin2sl's.

**FileZilla.** A free program for copying files to and from FTP servers. It is the
current way to copy images off the Origin.

**Fixture (pytest).** A piece of test setup that pytest creates for a test and
cleans up afterwards, such as a temporary folder or a running test FTP server.

**FTP (File Transfer Protocol).** An old, simple way to copy files between computers
over a network. The Origin runs an FTP server on Wi-Fi. *D9*: origin2sl only ever
lists and downloads; it never changes anything on the telescope.

**FTP commands (`LIST`, `NLST`, `MLSD`, `SIZE`, `MDTM`, `REST`, `RETR`).** The short
words an FTP client sends to the server. `LIST` and `NLST` list a folder (as text, or
names only); `MLSD` lists it in a machine-readable format (the Origin lacks it);
`SIZE` and `MDTM` ask for a file's size and last-change time; `RETR` downloads a
file; `REST` makes the next download start part-way in, to resume one that broke.
`docs/ftp-test-server.md` lists what the Origin supports.

**git, repository (repo).** git keeps the full history of a project's files. A
repository is one project under git. origin2sl's is public, at
<https://github.com/munkacsymj/origin2sl>.

**GitHub.** The website that hosts the repository, its pull requests and its CI.

**Glob.** A file-name pattern with wildcards: `dark*.fits` matches `dark0003.fits`.

**GUI (graphical user interface).** A program used through windows, buttons and
menus instead of typed commands. Phase 2 adds a simple one ("thin GUI") to origin2sl;
the notes also call it the window-based program. Open it with `origin2sl gui`.

**In memory.** Kept in the computer's working memory instead of written to disk.
origin2sl hands calibrated frames to bandaid in memory.

**JSON.** A common text format for structured data. Starlists and `info.json` use it.

**Lint, ruff.** A linter checks code for likely mistakes and style problems without
running it. *ruff* is the linter (and formatter) this project uses: `uv run ruff check`
and `uv run ruff format`.

**Log, log file.** A running list of what a program did, with times.
origin2sl appends each run's log to `origin2sl.log` in the output folder.

**Markdown.** The simple text format these notes are written in (`.md`). GitHub
shows it with headings, tables and links.

**Option (flag).** Something added to a command to change what it does, such as
`--since 2026-08-01` or `-v`.

**Package.** A bundle of Python code that can be installed and imported, such as
bandaid or numpy.

**Pin.** Fixing a dependency to one exact version or commit, so everyone gets the
same code. origin2sl pins bandaid to one fork commit.

**Port.** A number that picks which service on a computer to talk to. FTP normally
uses port 21; the test FTP server uses 2121.

**Pull request (PR).** A proposal on GitHub to merge a branch into `main`. Mark
reviews and merges each one; CI must pass first.

**pytest.** The test runner: `uv run pytest` runs every test in `tests/`.

**Python.** The programming language origin2sl is written in. It needs version 3.12
or newer.

**SQLite.** A small database kept in a single file. The conversion record is one.

**Timeout (time limit).** How long a program waits for an answer before deciding
the other side is gone. An Origin switched off mid-download sends no error, it
just goes quiet, so origin2sl's FTP source gives up waiting after 30 seconds and
reconnects.

**tkinter.** The toolkit for windows that comes with Python, so it needs nothing
extra installed. origin2sl's window uses it.

**Thread (background thread).** A second line of work inside one program, running
at the same time as the first. origin2sl's window converts in a background thread,
so the window can still be moved, scrolled and stopped while lights are measured.

**TOML.** A simple text format for settings files: `name = value` lines, with `#` for
comments.

**UTC, time zone.** UTC is the world time standard astronomers use. The Origin writes
local time (`DATE-OBS`) plus the offset from UTC (`TIMEZONE`, such as `-0400` for
four hours behind UTC); origin2sl converts to UTC.

**uv, `.venv`.** uv installs Python, the project's dependencies and its tools.
`uv sync` sets them up in a private folder, `.venv`, and `uv run <command>` runs a
command with them. See README.

**`%APPDATA%`, `%LOCALAPPDATA%`.** Windows folders where programs keep their settings
and data, inside the user's own folder. origin2sl keeps its settings file and
conversion record there by default.

## Phase 3 words

These appear only in the Phase 3 part of `PLAN.md`.

**API.** A way for one program to talk to another over the network: here, for
origin2sl to send starlists to the pipeline without a web browser.

**Device flow (Auth0).** A way to sign in a program that has no web page of its own:
the program shows a short code, and the observer types it into a browser to approve.
Auth0 is the sign-in service the AAVSO pipeline uses.

**Outbox.** In upload mode, the queue of starlists waiting to be sent.
