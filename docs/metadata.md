# Starlist metadata

Every `.star` file carries *metadata*: facts about the observation rather than the
star measurements themselves. When was the picture taken, where on Earth, by which
observer, with what telescope and camera. The AAVSO needs these to use the
measurements. This note says where origin2sl gets each value, and describes the
settings file, where the observer supplies what the telescope can't know.

Code: `src/origin2sl/metadata.py` and `src/origin2sl/config.py`; bandaid is called
from `src/origin2sl/photometry.py`. Terms such as *header* and *UTC* are in the
[glossary](glossary.md).

## 1. Three sources

1. **The light's FITS header**, the text lines at the start of each image file.
   bandaid's Origin instrument profile (its description of the Origin) maps most
   values straight from it.
2. **The session folder's `info.json`.** A fallback for the time zone and the GPS
   position.
3. **The user's settings file** (`config.toml`). For what the telescope can't know,
   the observer code above all, and as a last fallback.

origin2sl passes its values to bandaid as *user metadata*, which bandaid uses in
place of the header values.

## 2. Where each value comes from

| Starlist field | Source | Notes |
|---|---|---|
| `obs_time` | header `DATE-OBS`, converted to UTC | `DATE-OBS` is local time; see `time_zone` below. It marks the exposure's start. |
| `time_zone` (for the conversion) | header `TIMEZONE` (e.g. `-0400`), else `info.json` `dateTime`, else the settings' `time_zone` | Per frame, so it is right on both sides of a daylight-saving change. If the settings name a zone that disagrees with the frame, the frame wins and a quiet warning is logged. |
| `site_lat`, `site_lon` | header `LATITUDE`, `LONGITUD` (the Origin's GPS) | Decision D1: the position comes from the telescope's GPS. If missing or 0, 0 (no GPS fix): `info.json` `gps`, else the settings' `latitude` and `longitude`. |
| `site_elev` | the settings' `elevation_m`, default **1.0 m** | Also D1, until the AAVSO's list of the observer's sites can be used (Phase 3). The header's `ALTITUDE` is always 0, so it isn't used. |
| `observer` | the settings' `observer` | Required. Capitalized; 1 to 6 letters or digits. |
| `block_filter` | header `FILTER` | |
| `exposure` | header `EXPTIME` | |
| `tel_manufac` | `"Celestron"` (profile) | |
| `tel_model`, `tel_firmware` | header `CREATOR` (`Origin 1.4.6084`) | |
| `adc_depth` | 16 (profile) | |
| `largest_usable_adu_value` | the frame's calibrated saturation ceiling | The highest pixel value that can be trusted. From calibration ([calibration.md](calibration.md) 3.5), passed per frame as user metadata. The profile's 50000 is used only while bandaid prepares a folder (finding stars to measure their size, the FWHM), where a lower ceiling is harmless. |
| `egain` | 0.175 (profile) | The camera's gain. Provisional until it is measured; see the profile's notes. |
| `refframe` | `"ICRS"` (profile) | The sky-coordinate system. |
| `stack` | header `STACKCNT`, else 1 | Raw lights have none, so 1. |

bandaid computes the rest itself (`width`, `height`, `filter`, `fwhm`, the stars).

Checked on the sample: for all three folders, bandaid's own completeness check
accepts the merged metadata, and `2026-08-29T22:36:56` local (UTC−4) becomes
`2026-08-30T02:36:56` UTC.

## 3. The settings file

A TOML file: plain text, one `name = value` per line, with `#` starting a comment.
Only `observer` is required:

```toml
observer = "XYZ"        # AAVSO observer code
elevation_m = 312       # site elevation above sea level, in metres

# Used only when a frame doesn't say:
# time_zone = "America/New_York"   # or hours from UTC, such as -5
# latitude = 42.0
# longitude = -73.0

# Where the conversion record lives (see conversion-record.md):
# record = "C:/Users/you/Documents/origin2sl/conversion-record.sqlite"
```

Where origin2sl looks for it, in order:

1. a file named with `--config`;
2. the `ORIGIN2SL_CONFIG` environment variable (mostly for testing);
3. the default place:
   - Windows: `%APPDATA%\origin2sl\config.toml`
   - macOS: `~/Library/Application Support/origin2sl/config.toml`
   - Linux: `~/.config/origin2sl/config.toml` (or under `$XDG_CONFIG_HOME`)

A missing file at the default place is not an error: every setting takes its default,
and the run stops with a clear message the first time it needs the observer code. A
file named with `--config` or the environment variable must exist.

`origin2sl init-config --observer XYZ` writes a commented starting file
(`write_config_template`), so a new user doesn't have to write TOML from scratch, and
`origin2sl paths` shows where it is ([cli.md](cli.md)).
Mistakes are reported with the file and the setting: an unknown key (a typo such as
`obsever`), a value of the wrong kind, a latitude out of range, an unknown zone name.

## 4. What isn't covered

- **Old firmware (1.0.4194).** Its headers have no `DATE-OBS`, `TIMEZONE`, position,
  `FILTER` or `EXPTIME`, and its `info.json` writes `dateTime` as `08-06-24 00_18_13`
  with no offset. bandaid's Origin profile doesn't accept these frames anyway
  ([calibration.md](calibration.md) 2.1).
- **Sites without GPS.** Handled through the settings' `latitude` and `longitude`, but
  not seen on real data yet.
- **The AAVSO sites list.** Choosing from the observer's registered sites waits for
  upload mode (D1; `PLAN.md` Phase 3b).
