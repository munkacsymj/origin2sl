# What the Origin saves

A reference to the files a Celestron Origin saves for each session, what is in
them, and how they differ between firmware versions. Everything here was seen on
real data: mainly the 2026 sample tree (firmware 1.4.6084, 678 camera), plus one
2024 session on old firmware (1.0.4194). Data from other firmware may differ. Check
it against this page, and update the page when it does.

Terms such as *header*, *light* and *Bayer pattern* are in the
[glossary](glossary.md). [calibration.md](calibration.md) section 2 has the
measurements behind the firmware differences.

## 1. Session folders

The Origin makes one folder per session, named after the target and the session's
start time (local time):

```text
V426_Ophiuchi_2026-08-29_20-43-40
<target>_<YYYY-MM-DD>_<HH-MM-SS>
```

Old firmware named folders differently, such as
`Stephan's_Quintet_08-06-24_00_18_13`. origin2sl takes a session's date from its
folder name when it can, otherwise from its oldest light.

On the Origin itself, as its FTP server shows them, the session folders are in
`/Astrophotography`. Next to it, `/Calibration` holds the Origin's calibration
library: one folder per camera used, with many numbered darks and biases. Each
session folder already has its own master dark and bias, probably copied from
there (the names match, but this hasn't been checked). origin2sl doesn't read
`/Calibration`. [ftp-test-server.md](ftp-test-server.md) has the
details.

## 2. Files in a session folder

From the sample (`V426_Ophiuchi_2026-08-29_20-43-40`):

| File | What it is | Size | Used by origin2sl |
|---|---|---|---|
| `Light0001.fits` … `Light0120.fits` | The lights: one raw image each, numbered from 0001 | 16.8 MB each | Yes: each is converted |
| `dark0003.fits` | Master dark (an average of 12 darks) | 16.8 MB | Yes |
| `bias0003.fits` | Master bias (an average of 9) | 16.8 MB | Yes, if present |
| `flat.fits` | Master flat (an average of 30) | 16.8 MB | Yes |
| `dark0003.json` | A description of the dark and bias | under 1 kB | No |
| `info.json` | A description of the session and its stacked image | about 1 kB | Yes, for missing time zone or position |
| `FinalStackedMaster.tiff` | The Origin's own stacked picture | about 50 MB | No |

A night of three 120-light sessions is about 6 GB. origin2sl requires exactly one
`dark*.fits` and one `flat.fits` per folder, and at most one `bias*.fits` (D6).
Files with other names, including ones a person added, are ignored.

In the sample the dark and bias are from the night before (ISO 500) and the flat
from the same night (ISO 100). In this sample the three folders' dark and flat
files are identical, but other Origin data has different calibration files in
different folders, which is why each folder uses its own (D10).

A light of the 678 camera is 16,819,200 bytes: a 5,760-byte header, then
16,812,160 bytes of pixels (3856 × 2180, 2 bytes each), then 1,280 bytes of
padding, because FITS files come in whole blocks of 2,880 bytes. origin2sl calls
a file complete when its header and all its pixels are there
(`fits_is_complete`); the padding doesn't count.

### While a session is recording

Watched on a real Origin by listing a session folder every 2 seconds over FTP, and
downloading each new light at once and again 20 seconds later (December 2026,
33 lights):

- The **dark, bias, their `.json` and the flat are written first**, in the
  session's first second, before the first light.
- **Lights are written in place, over a few seconds.** A new light can be listed at
  0 bytes, and a download that starts then gets a part-written file: 2 of the 33
  were read short, by 3,840 bytes of pixels in one case and by 10.6 MB in the
  other. Both were full size within about 10 s. The other 31 were complete when
  first read, and no light ever changed after reaching full size.
- **`info.json` is there from the start** and is rewritten during the session, so
  it can't tell that a session has finished.
- While recording, the folder also holds live-stack previews,
  `StackedMaster0.jpg` to `StackedMaster4.jpg`, rewritten in turn. At the end,
  `FinalStackedMaster.tiff` is written (it first appears at 8 bytes) and the
  previews are deleted.

So a session can be converted while it records. A light still being written is
cut short, so origin2sl skips it without recording it ("lights look unfinished")
and converts it on a later run. Every finished light is converted once (D11).
Only a run in a session's very first second could catch the dark or flat being
written, or not there yet. That run would report a folder error for it (the dark
or flat is cut short, or D6: one dark and one flat per folder), skip the folder
and end with a failure. Nothing is recorded, and the next run converts the folder
normally.

## 3. FITS headers of the lights

Firmware 1.4.6084. Values are from `Light0001.fits` of the sample; the GPS position
and camera serial are left out here.

| Keyword | Example | Meaning | Used for |
|---|---|---|---|
| `NAXIS1`, `NAXIS2` | 3856, 2180 | Image width and height in pixels | Checks; camera identification |
| `BZERO` | 32768 | Standard FITS trick for storing 0–65,535 | Read automatically |
| `CREATOR` | `'Origin 1.4.6084'` | Firmware version | Starlist `tel_model`, `tel_firmware` |
| `DATE-OBS` | `'2026-08-29T20:43:43'` | Start of exposure, **local time** | Starlist `obs_time`, after conversion to UTC |
| `TIMEZONE` | `'-0400'` | Local time's offset from UTC | Converting `DATE-OBS` to UTC |
| `EXPTIME` | 10.0 | Exposure, seconds | Starlist; dark scaling |
| `ISOSPEED` | 100 | ISO | Dark scaling |
| `EGAIN` | 2.793 | Gain as the header states it, in e-/ADU | **Not used**: it can't be right for these files ([calibration.md](calibration.md); PLAN open items) |
| `AUTOEXP` | T | Auto exposure on | — |
| `CAMERA` | `'Origin678C-…'` | Camera model and serial number | Frame key; checking calibration files match |
| `XBINNING`, `YBINNING` | 1 | Pixel binning | — |
| `XPIXSZ`, `YPIXSZ` | 2.0 | Pixel size, microns | — |
| `APERTURE`, `FOCALLEN` | 152.4, 335 | Telescope aperture and focal length, mm | — |
| `TELESCOP`, `MOUNT` | `'RASA6'`, `'Origin'` | Telescope and mount model | — |
| `CCD-TEMP` | 27.1 | Sensor temperature, °C | Warning if the dark's differs by more than 5 °C |
| `LATITUDE`, `LONGITUD` | (degrees) | GPS position of the telescope | Starlist site position (D1) |
| `ALTITUDE` | 0.0 | GPS altitude: **always 0** | Not used; elevation comes from the settings file |
| `OBJECT` | `'V426 Ophiuchi'` | Target name | — |
| `IMAGETYP` | `'LIGHT'` | Kind of frame: LIGHT, DARK, BIAS, FLAT | Checking files are what their names say |
| `RA`, `DEC`, `CRVAL1/2`, `CRPIX1/2`, `CDELT1/2`, `CROTA1/2`, `CTYPE1/2`, … | | Approximate *WCS* from the mount's pointing | bandaid's starting point for plate solving |
| `AIRMASS` | 1.25 | How much air the light passed through (1 = straight up) | — |
| `FILTER` | `'Clear'` | Filter | Starlist `block_filter` |
| `BAYERPAT` | `'GBRG'` | Bayer pattern | Calibration; bandaid's color channels |

Calibration frames have the same layout, plus `NSTACK` (how many frames were
averaged), and from firmware 1.2.5282 on no WCS keywords.

## 4. `info.json`

One per session folder, describing the session and its stacked picture. Its fields
are under `StackedInfo`:

| Field | Example | Notes |
|---|---|---|
| `dateTime` | `'2026-08-29T20:43:40-0400'` | Session start, with UTC offset. origin2sl's time-zone fallback |
| `gps.latitude`, `gps.longitude`, `gps.altitude` | | origin2sl's position fallback |
| `objectName` | `'V426 Ophiuchi'` | |
| `captureParams` | `exposure` 10.0, `iso` 100, `binning` 1, `autoExposure`, `temperature` 27.2 | Old firmware also has white-balance values here (section 6) |
| `bayer` | `'gbrg'` | |
| `imageWidth`, `imageHeight` | 3856, 2180 | |
| `stackedDepth` | 120 | Lights in the stacked picture. **Not** a reliable count of lights in the folder (35 vs 36 in the 2024 session) |
| `totalDurationMs`, `fovX`, `fovY`, `orientation`, `celestial`, `filter`, `uuid`, `stretch…` | | Not used |

## 5. `dark*.json`

Describes the master dark and its bias: `fileName`, `biasFileName`, `cameraID`,
`cameraType` (`Origin678C`), `iso`, `exposureTimeMS`, `numberOfExposures`,
`captureTemperatureC`, `dateTaken`, `bayerPattern`, `bitDepth`, and the average and
spread of the dark and bias. origin2sl doesn't read it; the FITS headers say the
same.

## 6. Differences between firmware versions and cameras

| | Firmware 1.0.4194 (2024) | Firmware 1.4.6084 (2026 sample) |
|---|---|---|
| Camera | probably the 178 (3056×2048) | 678 (3856×2180) |
| Bayer pattern | BGGR, not in the header | GBRG, in `BAYERPAT` |
| Header | Only the basic layout: no `DATE-OBS`, `TIMEZONE`, position, `EXPTIME`, `ISOSPEED`, `FILTER`, `CAMERA` | Everything in section 3 |
| `info.json` time | `08-06-24 00_18_13`, no UTC offset | `2026-08-29T20:43:40-0400` |
| White balance | Applied to the raw data: each color multiplied by its own factor (values in `info.json`) | None |
| Saturation | Green stops at 59,384; other colors at 65,535 | All colors stop at 65,535 |
| Master dark | Already bias-subtracted (most pixels exactly 0) | Includes the pedestal |
| Supported by origin2sl | No: bandaid's Origin profile doesn't accept these frames | Yes |

Other changes listed in Celestron's release notes
([calibration.md](calibration.md) section 2.3): fuller FITS headers (1.2.5029),
image orientation corrected (1.2.5139), `CAMERA` added (1.2.5227), calibration
frames without WCS (1.2.5282), and a cancelled session's folder deleted (1.2.5282).
In darks and biases before 1.2.5227, `DATE-OBS` is a month off.

Cameras can reportedly be swapped by the owner, so the camera is identified from
each frame (`CAMERA`, or failing that the image size), not from the firmware.

## 7. Checking data from a new firmware or camera

Before trusting origin2sl with data from a firmware version or camera not listed
above:

1. Compare a light's header with section 3: which keywords are new, missing or
   different?
2. Compare `info.json` with section 4.
3. Check the folder's files against section 2.
4. Run origin2sl with `--dry-run`, then on one session folder, and look for
   warnings.
5. Tell Mark, and add what you found to this page.

[calibration.md](calibration.md) sections 2 and 9 describe deeper checks
(saturation level, white balance) that new firmware may need.
