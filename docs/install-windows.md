# Installing origin2sl on Windows

This guide sets up a Windows computer to run origin2sl and to work on its code. It
assumes you have never installed Python or used a terminal. Follow the steps in
order; each one ends with a check that it worked. It takes about half an hour,
mostly waiting for downloads.

If a step doesn't work, look in [troubleshooting.md](troubleshooting.md) section 1
before trying anything else. Words in *italics* are in the [glossary](glossary.md).

**You need:** Windows 10 or 11, an internet connection, and permission to install
programs on the computer.

## 1. Open a terminal

origin2sl is run by typing commands, in a window called a *terminal*. Windows has
one called **PowerShell**.

1. Press the Windows key, type `powershell`, and click **Windows PowerShell** (or
   **Terminal**, on newer Windows).
2. A window opens with a line ending in `>`, such as `PS C:\Users\you>`. This is the
   *prompt*: type a command after it and press Enter.

**Check:** type `echo hello` and press Enter. The window prints `hello`.

Throughout this guide, a grey box like the one below is a command to type (or paste
with a right-click) at the prompt, followed by Enter:

```powershell
echo hello
```

**Whenever a step says "open a new terminal"**, close the PowerShell window and open
a fresh one. Newly installed programs are only found by terminals opened after they
were installed.

## 2. Install git

*git* keeps the project's history and downloads its code
([start_here.md](../start_here.md) section 8). origin2sl also needs it to download
bandaid.

```powershell
winget install --id Git.Git -e
```

`winget` is Windows' own installer. If Windows asks whether to allow changes, say
yes. (If `winget` isn't found, download "Git for Windows" from
<https://git-scm.com/downloads/win> instead and run the installer, accepting every
default.)

Then open a new terminal and tell git your name and email address. They are written
into each commit you make, and are public on GitHub, so you may prefer the private
email address GitHub offers in its settings (Settings → Emails):

```powershell
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
```

**Check:** `git --version` prints something like `git version 2.47.1.windows.1`.

## 3. Install uv

*uv* installs Python and everything else origin2sl needs, and runs origin2sl. You
don't need to install Python yourself; uv does it in step 5.

```powershell
winget install --id astral-sh.uv -e
```

(Without winget, use the command on uv's site, <https://docs.astral.sh/uv/>, under
"Installation", "Windows".)

**Check:** open a new terminal. `uv --version` prints something like `uv 0.9.5`.

## 4. Get the code

This copies (*clones*) the origin2sl repository into your Documents folder.

```powershell
cd $HOME\Documents
git clone https://github.com/munkacsymj/origin2sl.git
cd origin2sl
```

`cd` means "change directory": move into a folder. The prompt now ends in
`\Documents\origin2sl>`. **Every origin2sl command in these notes is typed from this
folder.** In a new terminal, get back to it with:

```powershell
cd $HOME\Documents\origin2sl
```

**Check:** `git status` says `On branch main` and `nothing to commit, working tree
clean`.

## 5. Install origin2sl and its dependencies

```powershell
uv sync
```

The first time, this downloads Python, bandaid and the packages they need (about 75
of them, roughly 500 MB in all), so it takes a few minutes. It puts them all in a folder called `.venv` inside the
project; nothing else on the computer changes.

**Check:** run the tests, then origin2sl itself:

```powershell
uv run pytest
uv run origin2sl --version
```

The tests end with a line such as `225 passed in 6.10s` (the number grows over
time; what matters is no `failed`). The second command prints `origin2sl, version`
and a number.

## 6. Create the settings file

origin2sl needs your *AAVSO observer code*. Put yours in place of `XYZ`:

```powershell
uv run origin2sl init-config --observer XYZ
```

It prints where it wrote the file, normally
`C:\Users\you\AppData\Roaming\origin2sl\config.toml`. Open it in Notepad:

```powershell
notepad $env:APPDATA\origin2sl\config.toml
```

Change `elevation_m = 1.0` to your observing site's height above sea level in metres
(a map site or GPS app can tell you), save, and close Notepad. The file explains the
other settings; you don't need them now. [metadata.md](metadata.md) section 3 has
the details.

**Check:** `uv run origin2sl paths` shows the settings file, and says the conversion
record is `(not created yet)`.

## 7. Install FileZilla

FileZilla copies the images off the Origin over Wi-Fi. If you already use it, skip
this step.

Download **FileZilla Client** (not Server) from <https://filezilla-project.org> and
run the installer. The installer may offer extra software; decline it.

## 8. Optional: GitHub's command-line tool

Only needed to open pull requests from the terminal. Claude Code uses it too.

```powershell
winget install --id GitHub.cli -e
```

Open a new terminal, then sign in to GitHub, answering the questions it asks:

```powershell
gh auth login
```

**Check:** `gh auth status` says you are logged in.

## 9. Optional: a desktop shortcut to the window

origin2sl also has a window (`uv run origin2sl gui`, [cli.md](cli.md) section 3).
To open it with a double-click, make a desktop shortcut to the program
`origin2sl-gui.exe`, which `uv sync` put in the `.venv\Scripts` folder. In
PowerShell, from the origin2sl folder:

```powershell
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut("$HOME\Desktop\origin2sl.lnk")
$shortcut.TargetPath = "$PWD\.venv\Scripts\origin2sl-gui.exe"
$shortcut.WorkingDirectory = "$PWD"
$shortcut.Save()
```

**Check:** double-clicking **origin2sl** on the desktop opens the window, with no
PowerShell window behind it.

## Done

You are ready for the [user guide](user-guide.md). To get the newest version of
origin2sl later:

```powershell
cd $HOME\Documents\origin2sl
git switch main
git pull
uv sync
```
