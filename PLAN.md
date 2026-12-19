# origin2sl — Project Plan

Status: agreed 2026-11-30, last updated 2026-12-04 · Owner: Mark

This is the project's plan and decision log. Terms are explained in
`docs/glossary.md`; `start_here.md` gives the overview.

`origin2sl` converts Celestron Origin raw frames (`Light*.fits`) into AAVSO `.star`
starlist files: dark/flat calibration (from image2sl) followed by photometry and
starlist writing (from bandaid). The top-level description is the original project
brief, `docs/original-description.md`.

## How images get off the telescope

The top-level description assumes a USB cable. That isn't how the first observer
works: images are copied from the Origin over **Wi-Fi using FTP** (the FileZilla
app). The Origin app and USB were both tried and found much slower. The plan
follows that practice (D8):

1. **Now:** the observer copies a night's images with FileZilla, then runs origin2sl on
   the local copy. This needs nothing beyond Phase 1.
2. **Later:** origin2sl reads directly from the Origin's FTP server, so no manual
   copy is needed.

Revised concept of operations: after a night of observing, the Origin and the
laptop are on the same home Wi-Fi. The observer starts origin2sl, which finds
the images it hasn't converted yet (on the Origin, or in a local copy),
calibrates and converts them, and saves the `.star` files. An interrupted run
finishes the next time it is started.

## Decisions so far

| # | Decision | Date |
|---|----------|------|
| D1 | Site position comes from the Origin's GPS (`LATITUDE`/`LONGITUD` header keywords). Elevation is fixed at **1.0 m** for now (the header reports `ALTITUDE=0`). The AAVSO sites pick-list waits for upload mode. | 2026-11-30 |
| D2 | Phase 1 delivers a **command-line program**. A thin GUI (site pick-list, progress, messages) is Phase 2 work. | 2026-11-30 |
| D3 | If the dark's ISO differs from the lights' ISO, calibrate anyway and log a **quiet warning** (one log line per session folder, not an interactive prompt). Mark is working on a procedure to make calibration frames at the right ISO. *Revised:* the dark is now also scaled to the lights' ISO (`docs/calibration.md` 3.1); the warning stays. | 2026-11-30 |
| D4 | Work from **our own bandaid branch** (`origin-support` on munkacsymj/bandaid). Submit PRs to `mwcraig/bandaid`, but don't block on them; origin2sl pins to a fork commit until they merge. | 2026-11-30 |
| D5 | Don't wait for Phase 2 (a telescope and its FTP server). Phase 1 reads images through an **image-source layer** whose first source is a plain local folder. | 2026-11-30 |
| D6 | A session folder without exactly one `dark*.fits` and one `flat.fits` is a **loud, fatal error** (from the description). | 2026-11-30 |
| D7 | Phase 1 supports save-only mode only. Upload mode (pushing `.star` files straight to the pipeline) is **Phase 3** (see `Starlist Push Utility Connecting to the Pipeline.md`). | 2026-11-30; Phase 3 added 2026-12-04 |
| D8 | Images come off the Origin by **FTP over Wi-Fi**, not USB. USB support is dropped from the plan. | 2026-11-30 |
| D9 | origin2sl **never changes anything on the Origin**. The FTP source may only list and download; it never deletes, renames, uploads or creates folders, and a test enforces this. | 2026-11-30 |
| D10 | Calibration is **per folder**: each folder's lights use that folder's own dark and flat. | 2026-11-30 |
| D11 | The conversion record exists to **prevent duplicate starlists** (the AAVSO pipeline rejects them, but they waste the observer's time). A light is converted **at most once, ever**. Key: camera ID + session folder name + light name. One record per user (location: `--record`/config, `ORIGIN2SL_RECORD`, or a platform default), never pruned for now. A first run (empty record) converts only the last 3 days unless `--since` is given. See `docs/conversion-record.md`. | 2026-11-30 |
| D12 | **No staging folder** for the FTP source. The Origin writes each light in place over a few seconds, so a download can catch one part-written. The FITS completeness check (`fits_is_complete`: the header and every pixel present) catches it; the light is skipped without being recorded and converted by a later run. Watching a live session showed the dark and flat are written first and 2 of 33 lights were read short, both caught (`docs/origin-data.md`, "While a session is recording"). Replaces the staging folder (`<name>.partial/`) planned for Phase 2 item 4. Agreed with Mark. | 2026-12-09 |
| D13 | The FTP source **keeps no raw frames**: each light is downloaded into memory, converted and discarded. Only the `.star` files and the conversion record are saved, so there is no local working area. Agreed with Mark. An observer can choose to keep them (D14). | 2026-12-09 |
| D14 | **Saving raw files is an option, off by default** (`--save-raw FOLDER`, and a checkbox in the GUI). With it, each file a run reads from the Origin for a conversion (the lights, dark, flat, bias and `info.json`) is also saved in that folder, in the Origin's layout, from the bytes already downloaded, so nothing is downloaded twice. Only complete files are saved; a saved file is never overwritten (except `info.json`, which the Origin rewrites); a different file with the same name is kept and reported. A file that can't be saved stops the run before that light is converted or recorded. A saved session converts later like a FileZilla copy, and its lights are recognized as converted (D11). Only lights converted in that run are saved. Asked for by the Phase 2 developer, so the Origin can be cleared after converting; Mark had no objection. Without it, D13 holds. See `docs/cli.md`. | 2026-12-13 |

## What the sample data shows (2026-11-30)

The sample tree, `V426_Ophi_Aug29_ISO_100` (not in the repo), has three session folders, `V426_Ophiuchi_2026-08-29_20-43-40`, `_21-40-36` and `_22-36-53`, with 120 lights each, about 6 GB in total (about 17 MB per frame). Firmware is Origin 1.4.6084.

- **Files in each session folder:** `Light0001.fits` … `Light0120.fits`, `FinalStackedMaster.tiff`, `info.json`, `dark0003.fits`, `dark0003.json`, `flat.fits` and **`bias0003.fits`** (the bias isn't mentioned in the description).
- **Time:** `DATE-OBS` is local time, and the header also has `TIMEZONE= '-0400'`. `info.json` `dateTime` includes the offset too. A manual time-zone setting is a fallback only. Older firmware (1.1.4233, in image2sl's notes) had neither.
- **Calibration frames in this sample:** the dark and flat are byte-identical in all three folders. This is not true of Origin data in general; other data sets have different calibration files in different folders (D10).
- **ISO and age:** the dark and bias are ISO 500, from the night before (2026-08-28). The flat and lights are ISO 100.
- **Dark vs bias:** the medians agree (4975 vs 4989), but pixel by pixel they don't: about 4% of pixels are hot. Hot pixels in the ISO 100 lights are about 0.19× their height in the ISO 500 dark, so the dark must be scaled by ISO (see `docs/calibration.md`).
- **The flat is raw:** median about 33,700 with the ~5,000 ADU pedestal still in it. The pedestal must be removed before normalizing. image2sl's code doesn't do this.
- **Camera:** 3856×2180, about 1.23″/pixel, `BAYERPAT=GBRG`, with an approximate WCS from the mount in the header. These values differ from image2sl's old Origin profile (3056×2048, 1.48″/pixel), so they come from the header or the optics.
- **Gain:** the header `EGAIN=2.793` can't be e-/ADU in file units; sky noise between two consecutive frames is about 30× larger than it implies. The bandaid profile uses a provisional 0.175 (EGAIN/16). Needs a photon-transfer measurement.
- **bandaid already fits this:** instrument profiles, local-time conversion (`obs_time_zone: "local"` plus a `time_zone`), and an in-memory `frame=` input. It needs Python ≥ 3.12 and a network connection (Gaia queries, plus the first download of the centroider weights from Hugging Face).

## Phase 1 — repository and merge of the two reuse sources (Mark, Ubuntu)

Milestones, roughly in order:

1. **Repository setup** — done (PR #1).
   - Public GitHub repo `origin2sl`, MIT license, copyright AAVSO.
   - `pyproject.toml` using `uv`, with ruff and pytest.
   - GitHub Actions CI on Ubuntu and Windows for every PR, macOS weekly (PR #3); `main` protected (owner approval and passing CI required).
2. **bandaid fork and branch** — started.
   - (a) `Origin` instrument profile — first draft on `origin-support`; origin2sl pins to it (PR #2, merged).
   - (b) per-frame `largest_usable_adu_value`, so origin2sl can pass the calibrated saturation ceiling. **Not needed as a fork change** (milestone 8): `process_frame`'s per-frame user metadata carries it. Saturation is detected in the raw frame with per-color ceilings (or `"auto"` pile-up detection), `linear_fraction` and `grow_radius`; see `docs/calibration.md` 3.5. Firmware 1.0.4194 and 1.4.6084 saturate differently.
   - (c) local time — probably already covered by upstream's `obs_time_zone`; origin2sl passes `TIMEZONE` as `time_zone`.
   - (d) if needed, a per-frame in-memory input to `process_batch`, so calibrated frames don't have to be written to disk.
3. **Calibration design note** — done (PRs #4, #6, #7), `docs/calibration.md`. Calibrated light = (light − dark scaled to the light's ISO and exposure) ÷ (flat − bias, normalized per Bayer channel). Saturation is detected in the raw frame and reported as one ceiling per frame, replacing image2sl's flat-scaled saturation. The ISO mismatch of D3 is corrected, not only warned about. Known limitations are recorded. All of its section 8 decisions were adopted.
4. **Calibration module** — done (PR #7). `src/origin2sl/calibration.py` works on in-memory arrays, with 47 unit tests on synthetic frames. Very hot dark pixels (above 15% of the dark's headroom) are bad pixels. Checked on the real frame Light0001 from the 20-43-40 folder.
5. **Image-source layer and folder handling** — done (PR #8) (`sources.py`, `folders.py`, `record.py`, `runner.py`). Photometry is a plug-in frame processor, wired to bandaid in milestones 7–8. A D6 folder error skips that folder and fails the run at the end, rather than stopping it. Conversion record per D11 (`docs/conversion-record.md`). Sample tree: 360 lights in 61–94 s; later runs 0.0 s.
   - An image source lists session folders and their files, and opens a file for reading. Everything else in origin2sl works through it, so the rest of the code doesn't care whether files are local or on the Origin.
   - First source: a **local folder** (for example, a FileZilla copy).
   - A source identifies each file by its path relative to the image root, plus size and modification time. The conversion record uses the same identity, so it works for any source.
   - Check each session folder (D6).
   - Each folder's lights are calibrated with **that folder's own** dark and flat, never one shared set (D10). Reusing a loaded master between folders is an optimization only, keyed on file checksum.
   - Keep the conversion record (SQLite, one per user, D11). For each frame it stores which dark, flat and bias were used (name and checksum), so a result can be traced. A frame is never redone automatically.
   - Cope with folders that vanish or arrive incomplete: some firmware discards a cancelled session's whole folder (release notes, 1.2.5282).
   - Resume after an interruption. Each `.star` file is written to a temp name and then renamed, so a partial file is never left behind.
   - Output tree mirrors the Origin's structure.
   - Tests include a tree whose folders have different calibration files.
6. **FTP test harness** — done (PR #9) (`origin2sl.devtools.ftp_server`, fixtures `ftp_server` / `make_ftp_server`, `docs/ftp-test-server.md`). Read-only, anonymous, 127.0.0.1; records every command for the D9 check; throttling and mid-download faults for Phase 2 robustness tests. It lets the FTP source be built and tested without a telescope. Building the FTP source itself is Phase 2 work (below), unless Phase 1 has time to spare.
7. **Metadata assembly** — done (PR #10) (`config.py`, `metadata.py`, `docs/metadata.md`). Settings file `config.toml` (observer, elevation_m, fallback time_zone / latitude / longitude, record). Time zone per frame from header `TIMEZONE`. bandaid's completeness check passes on the sample. Values are merged from the FITS header, `info.json` and the settings file.
8. **Command-line program** — done (PR #11) (`cli.py`, `photometry.py`, `docs/cli.md`). `origin2sl convert ORIGIN_ROOT -o OUTPUT` with `--since`, `--dry-run`, `--config`, `--record`, `--log-file`, `-v`; also `init-config` and `paths`. bandaid runs in memory through `prepare_batch` (once per folder) and `process_frame`; the per-frame `largest_usable_adu_value` goes in as user metadata, so **milestone 2b needs no fork change**. Lights photometry finds unusable (too few stars, no plate solution) are recorded with outcome `unusable` and never retried (record format 2, upgraded in place from 1); other failures (network, settings, metadata) are not recorded and are retried next run.
9. **Validation**
   - Small synthetic test files in CI.
   - A full-run test on the sample tree, opt-in through an environment variable.
   - Every `.star` file validated against `aavso-starlist-schema`.
   - Sanity check of comparison-star magnitudes against catalog values.
   - Per-frame timing.
10. **Handover documentation package** (below).

**Phase 1 exit gate:**
- CI is green on all three operating systems.
- The full sample tree converts cleanly from a local folder, and a second run is a no-op.
- An interrupted run resumes correctly.
- The `.star` files pass schema validation, and the magnitudes are sane.
- The FTP test server runs in CI.
- The documentation package is complete.

## Handover documentation package (end of Phase 1)

- **Install guide for Windows** (`docs/install-windows.md`, done): step by step, assuming no prior Python experience (Python 3.12+, `uv`, **git**, which the bandaid dependencies need).
- **User guide** (`docs/user-guide.md`, done): copying a night with FileZilla, running origin2sl on the copy, outputs, log messages, what each error means. It must say plainly: **finish the FileZilla copy completely before starting origin2sl.** origin2sl doesn't detect a folder that is still arriving (a missing dark or flat is a D6 error; a cut-short light is skipped until the next run). It must also cover the conversion record: where it lives, copying it to a new laptop, and the cautious first run (`docs/conversion-record.md`).
- **Architecture** (`docs/architecture.md`, done): module map, data flow, the image-source layer, how origin2sl relates to bandaid and to the fork branch.
- **Origin data notes** (`docs/origin-data.md`, done): file inventory, header and `info.json` keywords, firmware differences.
- **Calibration design note** (from Phase 1 milestone 3).
- **Developer workflow** (`docs/developer-workflow.md`, done): branches, PRs, running tests (including the FTP test server), how Mark reviews Phase 2 work.
- **Phase 2 task list** with acceptance criteria (`docs/phase2-tasks.md`, drafted; Mark to confirm).
- **Start-here page** (`start_here.md`, done): what the project is, reading order, the three target operating systems.
- **Troubleshooting** (`docs/troubleshooting.md`, done), **glossary** (`docs/glossary.md`, done; astronomy and software terms), and the decision log above.
- **`CLAUDE.md`** in the repo, so Claude Code sessions start with this context.
- **Original description** as `docs/original-description.md` (done): the top-level description, with personal details removed (people's names other than Mark's, home-folder paths, gendered references to the observer) and a note at the top marking it as the original brief, superseded where this plan differs (USB → FTP, D8; site pick-list, D1/D2; bias file and `Light0001` numbering).
- **Personal details out of the public repo:** refer to people by role (lead developer, Phase 2 developer, observer) in PLAN.md and the notes; no home-folder paths (`docs/ftp-test-server.md`); a made-up camera serial in `docs/conversion-record.md`'s example; nothing about the Phase 2 developer's home or equipment. Anything personal goes in material given to the Phase 2 developer directly, not in the repo.

## Phase 2 — telescope integration (Phase 2 developer, Windows + Origin)

`docs/phase2-tasks.md` expands this list into tasks with "done when" checks.

1. **Onboarding:** install from the guide, then reproduce the Phase 1 results on a subset of the sample data **before** working with the telescope's own data.
2. **Real telescope data, the FileZilla way:** copy a few nights with FileZilla and run origin2sl on the copies. Turn every loud error and firmware difference into a GitHub issue or PR. This is the first useful release for the observer.
3. **FTP reconnaissance:** answer the FTP questions under Open items, record the telescope's firmware version and camera, and capture a full listing of the Origin's FTP folders. The full listing is kept privately, outside the repo, because it holds the camera's serial number and the repo is public. *In progress:* the FTP server's login, folders, commands, file times, speed and behavior after a power-off are answered, and the test FTP server matches them (`docs/ftp-test-server.md`); the remaining open questions are under Open items.
4. **FTP image source:** read directly from the Origin's FTP server, using `ftplib` from Python's standard library. *In progress:* `FTPSource` (`ftp_source.py`) and `origin2sl convert ftp://origin.local` work against the test FTP server, with retries, `REST` resume and the D9 guard. Tried on the Origin: a 30-light session converted straight from it, a second run converted nothing, and after a power-button press mid-run the next run converted exactly the remaining lights. No staging folder (D12) and no raw frames kept (D13). Still to try on real data: a FileZilla copy of a night converted over FTP is recognized as already converted.
   - Developed and tested against the local FTP test server first, then against the Origin.
   - List and download only (D9), with a test that fails if any other FTP command is sent.
   - Survives Wi-Fi dropouts: retries, and resumes a frame or a night that was interrupted.
   - Downloads each light into memory and keeps no raw frames after conversion (D13).
   - No staging folder: a light still being written on the Origin is skipped unrecorded by the FITS completeness check and converted by a later run (D12). (Nothing on the Origin says a session is finished: `info.json` is there from the start and rewritten, and `stackedDepth` isn't the light count — 35 vs 36 lights in the 2024 folder.)
5. **Thin GUI** (D2): connecting to the Origin, site confirmation, progress, warnings. The toolkit is `tkinter`, agreed with Mark (2026-12-13). *In progress:* the option to save the raw files a run downloads (`--save-raw`, D14) is done and tried on the Origin (two sessions, 45 lights: 53 files saved, matching the Origin's sizes and times; a second run and a conversion of the saved copy converted nothing); the window (`origin2sl gui`, `gui.py`) is built on it, in a second PR: source, output, raw-file saving, `--since`, settings and site used, dry run, progress, Stop, messages and summary.
6. **Robustness:** large nights, interrupted runs, the Origin going to sleep mid-transfer.
7. **Packaging:** possibly a one-click install for other observers.

## Phase 3 — direct link to the starlist pipeline (upload mode)

*Background only for Phase 2: Phase 3 is later work, much of it in the pipeline's own code.*

origin2sl pushes `.star` files straight to the AAVSO starlist pipeline over HTTPS, with no browser, and reads the observer's registered sites (elevation, time zone). Today starlists reach the pipeline only by the observer uploading them in the browser webapp ("pull").

Sources: a design discussion about a pipeline starlist push utility (2026-11-29/30, held while working in the pipeline's `django-stwg` repository), and the utility developer's design note `Starlist Push Utility Connecting to the Pipeline.md` (not in the repo; also a claude.ai doc). Endpoint paths and field names in that note are placeholders until 3a publishes the OpenAPI spec.

**Architecture (agreed in that session):** a JSON web API at `/api/v1/` inside the pipeline's existing Django app, served by the existing web container behind the same nginx and TLS. **No new daemon**, no new compose service, and the database and RabbitMQ stay unreachable from the internet. The pipeline workers don't change.

### Phase 3a — pipeline webapp (`django-stwg`)

1. **Shared upload function.** Move the upload logic out of the `upload_starlist` and `finalize_upload` views (`views.py`) into one function that both the browser views and the API call: validate with `parse_starlist_upload()`, check the observer may upload it, store a `DBRawStarlist` row in `READY2INGEST`, send `ProcessRawStarlistMsg`; on finishing a session, send `SessionUploadDoneMsg`. This keeps the authorization rules, duplicate handling and size caps from drifting apart between the two paths.
2. **New app `src/api/`,** mounted at `/api/v1/` in `config/urls.py`. Uses the installed `djangorestframework`.
3. **Observer authentication: Auth0 device authorization flow.** An authentication class that checks the bearer token's signature against Auth0's public keys and its audience against `AUTH0_AUDIENCE`, then maps its identity to `auth_user` → `DBObserver`, as `src/auth/adapters.py` does at web login. Register origin2sl as its own Auth0 **native (public) application** with no client secret, and accept only listed client IDs. (A fallback considered: a "Connect a device" button that issues a personal DRF token to paste into the utility. It's quicker to build but leaves a long-lived secret on disk. Not the plan unless the device flow stalls.)
4. **Endpoints**, each scoped to the signed-in observer (as `observer_obs_code()` scopes the web views):
   - `GET /me`: `obs_code`, name, role.
   - `GET /sites`: the observer's rows from the existing `DBObserverSite` table (`name`, `lat`, `lon`, `elevation_m`, `tz`, `horizon`). Read only in this version; observers manage sites on the My Sites page.
   - `POST /starlists`: one `.star` file (multipart field `file`). Returns outcome `accepted`, `duplicate`, `empty` or `rejected` (with a `message` that can be shown to the observer), the starlist `id` and the pipeline's `session_date`.
   - `POST /sessions/done`: `{"observer_code", "session_date"}`, the API's `finalize_upload`.
   - `GET /starlists/{id}`: ingest state in plain words, like `upload_status`.
5. **Safety settings.** Set `IsAuthenticated` explicitly on every API view, because `REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"]` is currently `[]` and a view that forgets it would be open. Rate-limit the upload endpoint (DRF throttling, 429 with `Retry-After`). Check the `X-STWG-Client: <name>/<version>` header and refuse versions below a minimum (426). Every error is JSON with a showable `message`. Size caps, currently 50 MiB per file, 100 starlists per file and 20,000 star items, give 413.
6. **OpenAPI spec** from the installed `drf_spectacular`, published for 3b. Also a test (staging) base URL, the Auth0 domain, origin2sl's client ID and the audience.
7. **Tests:** the API and browser paths give the same outcome for the same file, scoping (one observer can't read another's sites or uploads), unauthenticated requests refused, the version gate and the throttle.

**3a exit gate:** spec published; staging deployed with the Auth0 application registered; a scripted client (curl or a small Python script) signs in by device flow, reads `/me` and `/sites`, uploads a sample `.star` file, gets `duplicate` on resending, and closes the session.

### Phase 3b — origin2sl upload mode

Needs 3a's spec and staging for the end-to-end work. Work against the draft spec can start earlier, using a fake API server in the tests, like the FTP test harness (milestone 6).

1. **Sign in and out.** `origin2sl login` runs the device flow (shows the URL and code; can open the browser or show a QR code) with a maintained OAuth library, not a hand-written flow. The refresh token goes in the OS credential store (`keyring`: Windows Credential Manager, macOS Keychain, Secret Service), never in a file or the log. Refresh before each run and on a 401, storing each rotated refresh token. `origin2sl logout` deletes it.
2. **Sites replace D1.** Read `GET /sites`, and have the observer choose a site (a `site = "<name>"` setting, or the GUI pick-list from Phase 2 item 5). The site's `elevation_m` replaces the 1.0 m default and the settings' `elevation_m`. Its `tz` becomes the time-zone fallback after the frame's own `TIMEZONE`. Warn if the frame's GPS position is far from the chosen site. Save-only mode keeps working without signing in, using the settings file as now.
3. **Check before sending.** Validate each `.star` file against the `aavso-starlist-schema` version the pipeline names. Check that its observer code matches `/me`'s `obs_code` and that it is within the size and count limits.
4. **Outbox.** A local queue of files waiting to go, which survives restarts. A file leaves only on `accepted`, `duplicate` or `empty`. A `rejected` file moves to a needs-attention folder with the pipeline's message beside it. Send one file per request. Retry network errors, timeouts, 429 and 5xx with exponential backoff and jitter (5 s doubling, up to about 10 min), honouring `Retry-After`; never retry other 4xx. Send `POST /sessions/done` once per session, after all its files have left the outbox, using the `session_date` the pipeline returned (never computed locally).
5. **The conversion record and uploads.** Record each light's upload outcome and starlist `id` next to its conversion row, so a run knows what is waiting, sent or rejected. D11 is unchanged: a light is still converted at most once. In upload mode the `.star` file can be removed after `accepted`, or kept, as the observer chooses. `duplicate` counts as success, so resending after a crash is safe.
6. **Command line and GUI.** `origin2sl convert --upload` (convert, then send), `origin2sl upload` (send what's in the outbox), and `origin2sl status` (outbox contents, optionally `GET /starlists/{id}`). The thin GUI (Phase 2) gets sign-in, site choice and upload progress.
7. **Errors the observer sees.** Only things they can act on: sign in again (refresh refused), update origin2sl (426: pause uploads), fix or discard a rejected file (400/403/413). Network retries stay quiet unless a file has waited more than a few hours. Every request and outcome is logged locally, without tokens.
8. **Identify origin2sl.** Send `X-STWG-Client: origin2sl/<version>` on every request, and sign the Windows installer (Phase 2 packaging).

**3b exit gate:** against staging, a night converts and uploads unattended; a Wi-Fi dropout mid-upload resumes with no lost or duplicate starlists; a rejected file lands in needs-attention with its message; `sessions/done` is sent once per session. Then the same on production, for the first observer.

**Phase 3 open questions** (from the design note):
- Which schema version origin2sl writes, and how the pipeline team announces a new one. (For now it writes the version of the schema package bandaid is pinned with: 1.0.0 since #20, 2026-12-18.)
- Production and staging base URLs, the Auth0 domain, origin2sl's client ID and the API audience.
- Whether origin2sl should add or edit sites, or only read them.
- Whether one installation may upload for more than one observer code.
- Whether the pipeline will offer an endpoint for the current upload limits, so they aren't hard-coded.
- Who builds 3a and who builds 3b.

## Future

- Calibration frames at the correct ISO, replacing D3.
- Other operating systems as supported targets.
- Purging conversion-record rows whose light is gone everywhere (`docs/conversion-record.md` section 5).
- An explicit option to convert frames again on purpose.

## Open items

- **FTP questions for Phase 2** (answers from task 3, 2026-12-08; details in `docs/ftp-test-server.md`, "What the real Origin does"):
  - What login does the Origin's FTP server use? **Answered: anonymous**, port 21.
  - How is the Origin's IP address found, and does it change? **Partly answered:** the name `origin.local` works, so the address isn't needed. Whether the address behind it changes is still open. Does the Origin need to be switched on and awake for FTP to work? **Partly answered:** pressing the power button mid-transfer stops the data at once and silently. After switching back on, FTP has come back after about 75 s in one test and more than 3 minutes in another, so the FTP source retries for 10 minutes; downloads resume correctly with `REST`. Whether it sleeps by itself when idle, and what FTP does then, is still open.
  - Is the calibration folder visible over FTP? **Answered: yes**, as `/Calibration`, with one folder per camera. origin2sl doesn't need it, and the FTP source must not walk it (its camera folders would fail D6).
  - What folder does the image tree start from on the FTP server? **Answered: `/Astrophotography`.**
  - About how long does a night's images take to transfer? **Answered: about 7 MB/s** on one connection, so about 15 minutes for a 6 GB night.
  - Also found: no `MLSD`; `SIZE`, `MDTM` and `REST` work; file times are UTC. The test FTP server now matches.
  - Are the raw frames kept on the computer after copying, or deleted? **Decided (D13):** origin2sl's FTP source keeps none. A FileZilla copy stays the observer's own business. **Later (D14):** an observer can choose to keep them with `--save-raw`.
  - Does FileZilla keep the files' original timestamps?
- A real Origin data set whose folders have different calibration files, to test per-folder calibration (D10).
- Whether bias level depends on ISO. This decides how much the D3 mismatch matters.
- The camera gain: a photon-transfer measurement per Bayer channel to replace the provisional bandaid value.
- Observer code: a setting in the settings file for now. Confirm the first observer's AAVSO observer code.
- **The Phase 2 telescope's firmware version and camera.** Celestron's release notes (`docs/calibration.md` 2.3) show two Origin cameras (178 and 678) and many firmware changes to FITS headers, image orientation and calibration files. The current stable firmware is 1.5.6286, newer than the sample's 1.4.6084. Its first data set gets the same checks as the sample before the profile is trusted.
- **The Phase 2 telescope's cameras.** An Origin owner reports that Celestron says cameras can be swapped by the owner, even night to night (unconfirmed). Which camera or cameras does it have (178, 678), and are they swapped? If both, frames from each on the same firmware would show whether the white balance belongs to the camera or the firmware.
- When the per-color white balance of firmware 1.0.4194 stopped, and whether it belongs to the firmware or the camera. The release notes don't say.
