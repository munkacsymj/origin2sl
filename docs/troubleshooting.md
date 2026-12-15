# Troubleshooting

What to do when installing or running origin2sl goes wrong. Find the message you
see, or the closest one, in the tables below. Messages are shown as origin2sl prints
them; parts in `<angle brackets>` vary, such as a folder or file name.

If nothing here fits:

1. Look at the log, `origin2sl.log` in the output folder. It has every message, with
   times, including bandaid's.
2. Run the same command again with `-v`, which shows every message on screen.
3. Ask Claude Code to explain the message, or send the log to Mark.

Running origin2sl again is always safe: it never converts a light twice and never
changes the images or the telescope.

## 1. Installing

| What you see | What it means | What to do |
|---|---|---|
| `git`, `uv` or `gh` "is not recognized as the name of a cmdlet, function, script file, or operable program" | The terminal was opened before the program was installed, or the install didn't finish | Close PowerShell and open a new one. If it still fails, install the program again ([install-windows.md](install-windows.md)) |
| `winget` is not recognized | This Windows lacks winget | Use the download link given in that install step instead |
| "running scripts is disabled on this system" | PowerShell's safety setting blocks an installer script | Use the winget command in the install guide instead of a script |
| `uv sync` fails while fetching `bandaid`, mentioning git | git isn't installed, or this terminal can't find it | Install git (install guide step 2), open a new terminal, run `uv sync` again |
| `uv sync` fails with a network or timeout error | The internet connection dropped | Run `uv sync` again; it carries on where it stopped |
| `uv run pytest` reports `failed` tests on a fresh install | Something differs on this computer | Don't change any code. Send the end of the output to Mark |
| `error: No pyproject.toml found` or "could not find" a project | The terminal isn't in the origin2sl folder | `cd $HOME\Documents\origin2sl`, then try again |

## 2. Session folder errors

These stop one session folder. The rest of the run carries on, and the run ends
with exit status 1. They are deliberately loud (decision D6), so a strange folder
gets looked at instead of being calibrated wrongly.

| Message | What it means | What to do |
|---|---|---|
| `<folder>: needs exactly one dark frame, found <names>` (or `flat frame`) | The folder has no dark or flat, or more than one. Often the copy hadn't finished | Check the copy finished and compare the folder with the Origin's. If the Origin's folder is the same, tell Mark: it is new firmware behavior |
| `<folder>: more than one bias frame: <names>` | Two bias files in one folder | As above |
| `<folder>: the dark frame is cut short` (or flat, bias) | That file is only partly copied | Let the copy finish, or copy that file again, then run again |
| `<folder>: a file vanished (<name>)` | A file disappeared while origin2sl was reading it | Don't move or delete files during a run. Run again |
| `<folder>: calibration frames have different shapes` / `light is <size>, calibration frames are <size>` | The dark, flat or bias doesn't belong with these lights (a different camera or setting) | Tell Mark, with the folder name |
| `<folder>: <dark/flat/bias> CAMERA is '<…>', the lights' is '<…>'` (or `BAYERPAT`) | A calibration file came from another camera | Tell Mark. A swapped camera needs its own calibration files |
| `<folder>: the <name> frame's IMAGETYP is '<…>'` | A file's name says dark (or flat, bias) but its header says otherwise | Check the file wasn't renamed; tell Mark |
| `the dark is already bias-subtracted, and no bias gives the pedestal` / `no bias, and this firmware's pedestal differs by color` | Old firmware: the folder needs its bias file | Copy the bias file too, if the Origin has one; otherwise tell Mark |
| `flat has no signal above the pedestal at Bayer position <…>` | The flat is dark or broken | Tell Mark |

## 3. Lights that weren't converted

| Message | What it means | What to do |
|---|---|---|
| `<light>: unusable, not tried again: TooFewStarsError: …` (also `WCSSolveError`, `PSFFitError`, `NoUsableStarsError`, `CentroidPlaneError`, `DegenerateBayerChannelError`) | bandaid couldn't find or measure enough stars, or couldn't work out where in the sky the light points. Usually cloud, wind, or the telescope moving | Nothing for a few lights. If a whole clear night is unusable, tell Mark |
| `<light>: cut short, will try again next run` | The light is only partly copied | Let the copy finish; run again |
| `<folder>: can't read a light's header yet; next run` | The first light is still arriving | Let the copy finish; run again |
| `<light>: not converted: …` with a network or download error | No internet, or a catalog server didn't answer | Check the connection; run again |
| `couldn't prepare photometry from any of 5 …` | bandaid couldn't measure star sizes on the folder's first 5 good lights | Usually cloud at the start of the session. The folder is tried again next run; if it keeps failing, tell Mark |
| `couldn't save <file> to <path>: …` (with `--save-raw`) | A raw file couldn't be written: usually the disk is full, or a file stands where a folder should be. The run stopped; that light wasn't converted or recorded | Free some space or fix the folder; run the same command again |
| `<file>: not saved: a different file is already saved as …` (with `--save-raw`) | A file with that name is already in the save folder, but differs, such as an unfinished FileZilla copy. It is kept as it is; the light is still converted | Keep that session on the Origin. Check the saved file; if it is the broken one, delete it and save the session again (with FileZilla, for a light already converted) |
| `<folder>: <N> lights were converted with other calibration files; not converted again` | The folder's dark, flat or bias changed since those lights were converted. They are not redone, so no duplicate starlists are made (D11) | Nothing. Tell Mark if the calibration files were changed on purpose |

## 4. Settings and metadata

| Message | What it means | What to do |
|---|---|---|
| `no AAVSO observer code: add a line such as observer = "XYZ" to <file>` | No settings file yet, or it has no `observer` line | `uv run origin2sl init-config --observer XYZ`, with your code |
| `<file>: observer '<…>' doesn't look like an AAVSO observer code (1 to 6 letters or digits)` | A typing mistake in the code | Fix the `observer` line in the settings file |
| `<file>: unknown setting <name>; known settings are …` | A misspelled setting, such as `obsever` | Fix the spelling in the settings file |
| `<file>: <setting> must be a number, not '<…>'` | A number in quotes, or a stray letter | Write the number without quotes: `elevation_m = 312` |
| `<file>: latitude must be between -90 and 90 …`, `give both latitude and longitude, or neither` | A position setting is wrong or half missing | Fix or remove the `latitude` and `longitude` lines |
| `<file>: time_zone '<…>' is not a known zone …` | The zone name isn't recognized | Use a name such as `"America/New_York"`, or hours from UTC such as `-5` |
| `<file>: not a valid settings file: …` | The file isn't valid TOML: often a missing quote | Compare the line it names with the examples in [metadata.md](metadata.md) section 3 |
| `settings file <file> not found` | `--config` or `ORIGIN2SL_CONFIG` names a file that doesn't exist | Check the path |
| `the frame doesn't record its UTC offset … add a line such as time_zone = …` | Old firmware: the light doesn't say its time zone | Add a `time_zone` line to the settings file |
| `the frame has no GPS position: add latitude and longitude lines to <file>` | The telescope had no GPS fix | Add your site's `latitude` and `longitude` to the settings file |
| `<file> already exists; edit it instead` | `init-config` never overwrites a settings file | Open the file in Notepad and edit it |

## 5. Things that look wrong but aren't

| What you see | Why |
|---|---|
| A first run converts nothing, and says sessions before a date were left alone | The first run on a computer converts only the last 3 days ([user-guide.md](user-guide.md) section 2). Add `--since <date>` |
| A deleted `.star` file isn't made again | By design: the conversion record stops duplicate starlists (D11) |
| Copying a night again converts nothing | Same reason: lights are remembered by name, not by where they were copied |
| `dark scaled from ISO 500 to ISO 100` in the log | A note, not an error: the dark was taken at a different ISO, and origin2sl corrected for it ([calibration.md](calibration.md) 3.1) |
| `dark was at <…> C, lights at <…> C (no temperature correction)` | A note: the dark and lights were at different temperatures. Results may be slightly less accurate |

### The window

| What you see | What it means | What to do |
|---|---|---|
| `uv run origin2sl gui` says "this Python has no window toolkit (Tk)", or an error mentions `tkinter` or `Tcl` | The Python that `uv` chose has no Tk. `uv` uses a Python already on the computer if it is the right version (`.python-version` asks for 3.12), and some, such as Ubuntu's own, come without Tk | Make `uv` use its own Python, which includes Tk: `uv python install 3.12`, then `uv sync --managed-python`, from the origin2sl folder. On macOS with Homebrew's Python, `brew install python-tk@3.12` also works. If it persists, use the command line and tell Mark |
| The desktop shortcut (`origin2sl-gui`) does nothing | It has no console window, so it can't show what went wrong | Run `uv run origin2sl gui` in PowerShell from the origin2sl folder to see the message |
| "No settings file yet" under **Settings used** | There is no settings file | Create it: `uv run origin2sl init-config --observer XYZ` (your AAVSO code), then set your elevation in it |
| **Stop** doesn't stop at once | It finishes the light being measured first, which can take several seconds | Wait; every light done so far is recorded |
| Red message and "Stopped: see the message below" | The run had to stop: the Origin out of reach, a raw file not saved, a settings mistake | Read the message; fix it and click **Convert** again. Nothing done so far is lost |

## 6. Still stuck

Send Mark the command you ran, the summary it printed, and the log file. If a
session folder is involved, say which one, and whether its files on the Origin match
the copy.
