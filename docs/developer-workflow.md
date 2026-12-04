# Developer workflow

How a change to origin2sl gets made, checked, reviewed and merged. Read
[start_here.md](../start_here.md) section 8 ("git in one page") first, and set up the
computer with [install-windows.md](install-windows.md), including the optional `gh`
step. Mark gives you permission to push branches to the repository on GitHub.

## 1. The cycle

Every piece of work, large or small, goes the same way:

1. **Start from an up-to-date `main`.**

   ```powershell
   cd $HOME\Documents\origin2sl
   git switch main
   git pull
   uv sync
   ```

2. **Make a branch** named after the work, in lowercase with hyphens:

   ```powershell
   git switch -c ftp-source
   ```

3. **Make the change, in small steps.** After each step, run the checks (section 2)
   and commit:

   ```powershell
   git add <the files you changed>
   git commit -m "Read session folders from the Origin's FTP server"
   ```

4. **Push and open a pull request:**

   ```powershell
   git push -u origin ftp-source
   gh pr create
   ```

5. **Wait for the checks and Mark's review** (section 4). Answer each comment, with
   more commits on the same branch and another `git push`.
6. **Mark merges it.** Then go back to step 1 for the next piece of work. Don't add
   commits to a branch whose pull request has merged: they won't reach `main`. Check
   with `gh pr view --json state` if unsure.

One pull request should do one thing. Several small ones are easier to review than
one large one.

## 2. Checks before every commit

```powershell
uv run ruff format
uv run ruff check
uv run pytest
```

- `ruff format` tidies the code's layout. It changes files; that's expected.
- `ruff check` looks for likely mistakes and style problems. Fix everything it
  reports. Every function needs a docstring explaining it (in the numpy style the
  existing code uses).
- `pytest` runs the tests. All must pass.

The same checks run on GitHub for every pull request, on Ubuntu and on Windows. A
pull request can't be merged until they pass.

## 3. What a good change includes

- **Tests.** New behavior gets a test in `tests/`, in the file for the module it
  changes. Tests use small synthetic images and fakes, never the network or real
  image files ([architecture.md](architecture.md) section 8).
- **Documentation.** If what origin2sl does changes, update the note in `docs/` that
  describes it, in the same pull request. A new word goes in the
  [glossary](glossary.md).
- **The project's rules kept** ([start_here.md](../start_here.md) section 6): never
  change anything on the telescope (D9), never convert a light twice (D11), each
  folder uses its own calibration files (D10). If a change seems to need breaking
  one, stop and ask Mark.
- **A decision recorded.** A choice that shapes the design (not a detail of code)
  goes in `PLAN.md`'s decision table, with the next number and the date.

**Never commit** image files, `.star` files, logs, passwords, or personal details
such as names, addresses, GPS positions or camera serial numbers. The repository is
public. `.gitignore` already keeps FITS, TIFF and `.star` files out.

## 4. Pull requests and review

`gh pr create` asks for a title and a description. A good description has:

- a **summary**: what changed and why, in a few sentences or bullets;
- a **test plan**: what you checked, such as the tests passing, and any run on real
  data, with what it showed.

Then:

- GitHub runs the checks. A red cross means one failed: click **Details** to see
  which, fix it, commit and push again.
- Mark reviews the changes and may leave comments or ask questions. Answer every
  comment, either with a change or with a reply explaining why not.
- When Mark approves and the checks pass, he merges it. Only Mark merges into
  `main`.

## 5. Working with Claude Code

Claude Code reads `CLAUDE.md` at the start of every session, so it knows the
project's rules and commands. Some ways to use it well:

- **Ask it to explain** anything: a file, a test, an error, a word. As often as you
  like.
- **Describe the goal, not just the code.** "Make origin2sl read from the Origin's
  FTP server, using the test FTP server for tests" works better than "edit
  sources.py".
- **Work in small steps,** and ask it to run the tests after each one.
- **Read what it changed** before committing: `git diff` shows every change, or ask
  it to summarize. You are responsible for every commit, whoever typed it.
- **Let it run git and gh commands,** but read what each one does first. Ask it
  before anything that deletes or rewrites history.
- If it suggests breaking one of the project's rules, or changing bandaid, check
  with Mark first.

## 6. Data for testing by hand

The automatic tests never need real images. For trying origin2sl by hand, use your
own copies of Origin sessions, or the sample tree. Keep them outside the
repository folder (for example in `C:\Users\you\Origin`), so they can't be
committed by accident. Use a separate conversion record for experiments, so your
real record isn't filled with test runs:

```powershell
uv run origin2sl convert C:\Users\you\Origin -o C:\Users\you\test-stars --record C:\Users\you\test-record.sqlite --since 2026-01-01
```

Delete the test record when you want to start again; never delete your real one
([user-guide.md](user-guide.md) section 5).

The test FTP server serves a folder as if it were the Origin
([ftp-test-server.md](ftp-test-server.md)).

## 7. Changes to bandaid

bandaid is a separate project, used through a fork ([architecture.md](architecture.md)
section 7). If origin2sl needs a change in bandaid itself, talk to Mark first: it
has to go on the fork's `origin-support` branch, and later to bandaid's authors.
