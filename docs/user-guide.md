# User guide

How to turn a night's Origin images into starlists, step by step. It assumes
origin2sl is installed ([install-windows.md](install-windows.md)) and the settings
file has your observer code and elevation. Words in *italics* are in the
[glossary](glossary.md); [cli.md](cli.md) lists every option.

Commands are typed in PowerShell, from the origin2sl folder:

```powershell
cd $HOME\Documents\origin2sl
```

## The short version

After a night of observing:

1. Copy the night's images off the Origin with FileZilla. **Wait until the copy has
   completely finished.**
2. Convert them:

   ```powershell
   uv run origin2sl convert C:\Users\you\Origin -o C:\Users\you\stars
   ```

3. Read the summary at the end.
4. Upload the new `.star` files to the AAVSO.

The rest of this guide explains each step, and what to do the first time.

**Prefer a window to typing commands?** Run `uv run origin2sl gui` (or the desktop
shortcut, [install-windows.md](install-windows.md) section 9). Choose where the
images are (the Origin, or the FileZilla copy) and where the `.star` files go, then
click **Convert**. It does the same as the commands below, shows the progress and
the same summary, and can read straight from the Origin and keep the raw files.
[cli.md](cli.md) section 3 explains each part of the window.

## 1. Copy the images

Copy the night's *session folders* from the Origin to the computer with FileZilla,
into one folder that holds all your copies, for example `C:\Users\you\Origin`. Keep
the Origin's folder names as they are: origin2sl uses them.

Each session folder, such as `V426_Ophiuchi_2026-08-29_20-43-40`, should contain the
lights (`Light0001.fits`, `Light0002.fits`, …), one dark (`dark*.fits`), one flat
(`flat.fits`), usually a bias (`bias*.fits`), and `info.json`.

**Finish the copy before running origin2sl.** origin2sl can't tell that a folder is
still arriving. If the dark or flat hasn't arrived yet, the folder is reported as an
error. If a light is only partly copied, it is skipped and tried again next run. In
both cases, running again after the copy finishes puts things right, but it is
simpler to wait.

You can copy new nights into the same folder each time. origin2sl remembers what it
has already converted, so old session folders cost nothing.

## 2. Convert

```powershell
uv run origin2sl convert C:\Users\you\Origin -o C:\Users\you\stars
```

- The first folder is where the copies are (the *image root*).
- `-o` is where the `.star` files go (the *output tree*). origin2sl creates it if
  needed, with one subfolder per session folder.

It needs an internet connection: bandaid downloads star positions from the *Gaia*
catalog for each session folder. Each light takes a while to measure, so a night of
a few hundred lights can take some time; one line per light shows the progress.

To see what would happen without converting anything, add `--dry-run`. It lists the
lights that would be converted and changes nothing.

### Converting straight from the Origin, and keeping the raw files

origin2sl can also read the images straight from the Origin over Wi-Fi, without
FileZilla: use `ftp://origin.local` instead of the folder. To keep the raw files
too, for example to free space on the Origin afterwards, add `--save-raw` and the
folder to keep them in:

```powershell
uv run origin2sl convert ftp://origin.local -o C:\Users\you\stars --save-raw C:\Users\you\Origin
```

The folder then holds each session as on the Origin, like a FileZilla copy. Before
deleting a session on the Origin (with the Origin's app; origin2sl never deletes
anything there), check the summary: only lights converted in that run are saved,
and a session listed under "weren't saved" isn't complete in the folder. Details:
[cli.md](cli.md), "Saving the raw files". A raw session takes about 0.5 GB, so a
night can take several GB.

### The first run on a computer

On a computer that has never run origin2sl (its *conversion record* is empty),
origin2sl converts only sessions from the **last 3 days**, and says so:

```text
WARNING: first run: the conversion record ... is empty, so only sessions from
2026-12-01 on are converted. If this computer is replacing another, copy that
computer's record here first; otherwise use --since to convert older sessions
```

This protects against converting old nights again on a new computer (section 5). To
convert older nights the first time, give the earliest session date to include:

```powershell
uv run origin2sl convert C:\Users\you\Origin -o C:\Users\you\stars --since 2026-08-01
```

After the first run, origin2sl converts every new light it finds, whatever its date.

## 3. Read the summary

At the end, origin2sl prints a summary, for example:

```text
Converted 358 lights.
2 lights were unusable (too few stars, no plate solution, ...); they won't be tried again:
  V426_Ophiuchi_2026-08-29_22-36-53/Light0119.fits: TooFewStarsError: ...
  V426_Ophiuchi_2026-08-29_22-36-53/Light0120.fits: WCSSolveError: ...
The .star files are under C:\Users\you\stars.
Log: C:\Users\you\stars\origin2sl.log
```

What the lines mean:

| Line | Meaning | What to do |
|---|---|---|
| `Converted N lights.` | N new `.star` files were written | Nothing |
| `N lights were converted in earlier runs.` | Already done; skipped | Nothing |
| `N lights were unusable ...` | Those lights can't give a starlist, usually because of cloud. They are remembered and never tried again | Nothing, unless a whole clear night is unusable: then see [troubleshooting.md](troubleshooting.md) |
| `N lights look unfinished (still being copied or written?)` | Those files are shorter than they should be: still being copied, or, when reading straight from the Origin, still being written by it | Let the copy or the session finish and run again |
| `N lights couldn't be converted: ... They will be tried again next run.` | Something got in the way, such as no internet | Read the reason, fix it, run again |
| `N session folders couldn't be used:` | A folder is missing its dark or flat, or its files don't match | See [troubleshooting.md](troubleshooting.md) section 2 |
| `N session folders from before ... were left alone` | First run only: older nights skipped | Use `--since` if you want them |
| `Saved N raw files under ...` | With `--save-raw`: N raw files were saved | Nothing |
| `N raw files weren't saved, because a different file ...` | With `--save-raw`: a file with that name was already in the folder, and differs | Keep those sessions on the Origin; see [troubleshooting.md](troubleshooting.md) section 3 |

If anything went wrong, the run ends with exit status 1 instead of 0
([cli.md](cli.md)), and the summary says what. Everything that happened, with times,
is in the log file, `origin2sl.log` in the output folder. It is the first thing to
look at, or to send to Mark, when something is unclear.

Running the same command again is always safe. It converts only what is new or what
failed for a reason that may have gone away.

## 4. Upload the starlists

In save-only mode, which is the only mode so far, origin2sl doesn't send anything to
the AAVSO. Upload the new `.star` files yourself, on the AAVSO starlist pipeline's
upload web page.

After uploading, you can delete the `.star` files. origin2sl will **not** make them
again: the conversion record remembers every light it has converted, whether or not
its `.star` file still exists (decision D11). That way no starlist is uploaded twice.

Keep the copied images for as long as you want to. origin2sl never changes or
deletes them, and never changes anything on the telescope (D9).

## 5. The conversion record

The conversion record is the file in which origin2sl remembers every light it has
converted. It is normally
`C:\Users\you\AppData\Local\origin2sl\conversion-record.sqlite`;
`uv run origin2sl paths` shows where it is and how many lights it holds.

- **Don't delete it.** Without it, origin2sl would convert old lights again, and the
  starlists would be duplicates.
- **Back it up.** That folder isn't included in most Windows backups or OneDrive. To
  keep the record somewhere that is backed up, such as Documents, set `record` in the
  settings file ([metadata.md](metadata.md) section 3) and move the file there.
- **Moving to a new computer:** copy the record file to the same place on the new
  computer (or wherever its settings file's `record` points) **before** the first
  run there. The settings file is worth copying too.

## 6. If something goes wrong

[troubleshooting.md](troubleshooting.md) lists the messages origin2sl prints, what
each means, and what to do.
