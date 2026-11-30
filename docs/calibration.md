# Calibration design note

Status: draft for review, 2026-11-30 · Phase 1 milestone 3

This note describes how origin2sl calibrates a Celestron Origin light frame before
bandaid measures it. It records the formula, the reasons for each step, what the
sample data shows, and the known limitations. The calibration module (milestone 4)
implements what this note settles.

Symbols used below:

| Symbol | Meaning |
|--------|---------|
| `L` | raw light frame, in ADU |
| `D` | master dark (`dark*.fits`) |
| `B` | master bias (`bias*.fits`) |
| `F` | master flat (`flat.fits`) |
| `iso_X`, `t_X` | ISO (`ISOSPEED`) and exposure (`EXPTIME`) of frame `X` |
| `C` | calibrated frame handed to bandaid |

## 1. What is in a session folder

Each session folder holds its own calibration files (D10). The sample has:

| File | `IMAGETYP` | `ISOSPEED` | `EXPTIME` | `NSTACK` | Median |
|------|-----------|-----------|-----------|----------|--------|
| `Light0001.fits` … | LIGHT | 100 | 10 s | — | ~5,700 |
| `dark0003.fits` | DARK | 500 | 10 s | 12 | 4,975 |
| `bias0003.fits` | BIAS | 500 | 0.001 s | 9 | 4,989 |
| `flat.fits` | FLAT | 100 | 0.011 s | 30 | 33,740 |

All frames are 3856×2180, 16-bit, `BAYERPAT=GBRG`. The dark, bias and flat are
masters: `NSTACK` gives the number of frames the Origin combined. The dark and bias
were taken the night before the lights; the flat was taken that night too.

The bias is not mentioned in the top-level description, so D6 (exactly one dark and
one flat) says nothing about it. This note treats it as optional (section 3.4).

## 2. What the sample data shows

Measured on folder `V426_Ophiuchi_2026-08-29_20-43-40`.

**Pedestal.** Every frame sits on a pedestal of about 4,990 ADU. The bias median is
4,989 and the darkest light pixels are about 5,025. The pedestal must be removed from
both the light and the flat.

**The dark is not just a pedestal.** The dark and bias medians agree to 13 ADU, but
pixel by pixel they don't. The dark's standard deviation is 383 ADU against the
bias's 19 ADU. About 335,000 pixels (4% of the sensor) are more than 200 ADU above
the bias, and 176 dark pixels are at 65,535. The sensor was at about 28 °C. Dark
subtraction matters pixel by pixel, even though the medians match.

**Dark signal scales with ISO.** Hot pixels in the ISO 100 lights are about 0.19×
their height in the ISO 500 dark. This holds from 300 ADU to 40,000 ADU hot pixels
(ratios 0.17–0.19; a straight-line fit gives a slope of 0.17). That is close to the
expected 100/500 = 0.2. Subtracting the ISO 500 dark unscaled would over-subtract
every hot pixel by about five times, leaving thousands of deep negative holes in each
calibrated frame.

**The flat is raw.** The flat still contains the pedestal: its median is 33,740 with
about 4,990 of that being pedestal. Its exposure is 0.011 s, so it carries no
measurable dark signal; the bias is the right thing to subtract from it.

**The flat's channels differ a lot.** After the pedestal is removed, the channel
medians are G 35,000, R 23,300 and B 18,800. Within each channel the flat varies by
only about ±5% (0.1th percentile at 0.96 of the median). The worst pixel in R is at
0.86, probably dust. Normalizing by one median over all pixels (as image2sl does)
leaves blue pixels at about 0.65 and green at about 1.2.

**Saturation.** Every light frame reaches 65,535, the top of the 16-bit range. The
bandaid profile currently uses 50,000 as the largest usable raw value. Where the
sensor stops being linear has not been measured.

## 3. Proposed calibration

### 3.1 Dark scaled to the light's ISO and exposure

```
D_L = B + (D − B) · (iso_L / iso_D) · (t_L / t_D)
```

`D − B` is the dark signal alone, without the pedestal. It is scaled to the light's
ISO and exposure, and put back on the pedestal. When the ISO and exposure match, the
factor is 1 and `D_L = D`.

This replaces part of D3. The quiet warning stays, but origin2sl corrects for the
mismatch instead of only reporting it. The warning text changes from "ISO doesn't
match" to "dark scaled from ISO 500 to ISO 100". Scaling by exposure time is standard
practice and is included for completeness. All the sample frames use 10 s, so the
exposure ratio has not been tested.

### 3.2 Flat with the pedestal removed, normalized per Bayer channel

```
F' = F − B
F_n[c] = F'[c] / median(F'[c])     for each Bayer channel c (G1, B, R, G2)
```

Each channel is normalized to a median of 1 separately. Reasons:

- bandaid measures each Bayer channel separately, against comparison stars in the
  same frame. A constant factor per channel cancels out of differential photometry,
  so per-channel normalization doesn't change any magnitude.
- It keeps each channel's ADU scale close to the raw ADU scale. The camera gain
  (e-/ADU) then still describes the calibrated data, so bandaid's noise estimates stay
  right. With one global median, blue values would be multiplied by about 1.5, and
  noise estimates computed from them with the raw gain would be wrong.
- It makes the saturation ceiling (section 3.5) nearly the same for all channels.

Flat pixels that are zero, negative, or below 0.5 after normalization are treated as
bad pixels (section 3.6) instead of being divided by. The sample has none.

### 3.3 Calibrated light

```
C = (L − D_L) / F_n
```

The result is floating point. bandaid converts its input to float64 anyway.

### 3.4 When there is no bias file

The bias is used for two things: the dark's pedestal (3.1) and the flat's pedestal
(3.2). Without it, origin2sl uses a single number, `p = median(D)`, in place of `B`
in both formulas. This works because the dark and bias medians agree to 13 ADU in the
sample. Hot pixels still get scaled correctly, because `D − p` still contains them.

When the ISOs match and there is no bias, `D_L = D` exactly, and `p` is used only for
the flat.

### 3.5 Saturation

bandaid and the starlist format both describe saturation with one number,
`largest_usable_adu_value`. Downstream users compare each star's `peak_count` with it.
After calibration, a single raw saturation level no longer corresponds to a single
calibrated value: each pixel is shifted by its own dark and divided by its own flat
value.

image2sl's `flat_scaled_saturation` divides the raw level by the mean flat value of
each color. That is approximate in both directions. A saturated pixel with an
above-average flat value lands below the threshold and is missed, and an unsaturated
pixel with a below-average flat value can land above it. It also ignores the
pedestal subtracted with the dark.

Proposal:

1. Find saturated pixels in the **raw** light: `L ≥ S_raw`, where `S_raw` is the
   profile's raw largest usable value (now 50,000).
2. Compute a ceiling that no unsaturated pixel can reach:
   `S_cal = ceil((S_raw − min(D_L)) / min(F_n)) + 1`, using the good pixels only.
3. Set every saturated pixel (and every bad pixel that should count as saturated,
   section 3.6) to `S_cal` in `C`.
4. Pass `S_cal` to bandaid as `largest_usable_adu_value` for that frame, so it is
   also the value written to the `.star` file.

With this, a star whose core was saturated in the raw frame always has
`peak_count ≥ S_cal`, and an unsaturated star never does. In the sample, `S_cal` would
be about 45,000 / 0.86 ≈ 52,000.

This needs bandaid to accept a per-frame `largest_usable_adu_value` instead of only
the profile value. That is a small change on the fork (it fits with the per-color
saturation item already in milestone 2b, which this replaces).

### 3.6 Bad pixels

- **Saturated in the dark** (176 pixels in the sample): the true dark signal is
  unknown, so the calibrated value can't be trusted. Treat as saturated (set to
  `S_cal`), so any star on one is flagged instead of quietly measured wrong.
- **Bad flat values** (section 3.2): treat the same way.

These are rare (under 0.01% of pixels). Setting them to `S_cal` is crude but safe.
Using NaN instead would be cleaner, but bandaid's handling of NaN pixels has not been
checked.

## 4. Checks before calibrating

Per folder, before any light is calibrated:

- Exactly one dark and one flat (D6). At most one bias.
- Every frame has the same shape and the same `BAYERPAT`; otherwise a loud error.
- `IMAGETYP` matches the file name (DARK, BIAS, FLAT); otherwise a loud error.
- `ISOSPEED` of the dark and bias differs from the lights: dark scaled, quiet warning
  (D3).
- `ISOSPEED` of the flat differs from the lights: quiet warning. A flat's shape
  doesn't depend on ISO, so no correction is needed.
- `CCD-TEMP` of the dark differs from the lights by more than 5 °C: quiet warning.
  Dark signal roughly doubles every 6 °C, so this is the next biggest source of error
  after ISO. (The sample differs by 1.4 °C.)

Each master is loaded once per folder. A master is reused in another folder only if
its checksum matches (D10).

## 5. What gets recorded

For each frame, the conversion record stores: the dark, bias and flat file names and
checksums; the dark scale factor; `S_cal`; and the warnings raised. That's enough to
trace a result and to redo it if a calibration file changes.

## 6. Known limitations

- **Bias level at the light's ISO is assumed equal to the bias at the dark's ISO.**
  Only ISO 500 bias frames exist. If the pedestal depends on ISO, every pixel gets a
  constant offset. A constant offset has almost no effect on photometry, because the
  sky background is measured and subtracted around each star. Settled by the open item
  on bias vs. ISO.
- **Dark scaling assumes dark signal is proportional to ISO and exposure.** Measured
  only for ISO 500 → 100 at equal exposure. Amplifier glow, if any, may not scale this
  way.
- **No temperature correction**, only a warning.
- **`S_raw` = 50,000 is provisional.** The sensor's linear range hasn't been measured.
- **Gain.** Per-channel normalization keeps the ADU scale, but the gain itself is
  still provisional (see the PLAN open item on photon transfer).
- **Noise from the masters** is ignored. The dark is the average of 12 frames and is
  scaled by 0.2, so its noise is small compared with the light's.

## 7. How it will be tested

Unit tests on small synthetic arrays (milestone 4), each with known answers:

- Pedestal, hot pixels and vignetting put in by hand come out exactly.
- A dark at 5× the light's ISO is scaled by 0.2; at equal ISO it is unchanged.
- Without a bias, the dark median is used as the pedestal.
- Per-channel normalization gives each channel a median of 1.
- Every raw-saturated pixel ends at `S_cal`, and no unsaturated pixel reaches it,
  including in the most vignetted corner.
- Pixels saturated in the dark and bad flat pixels end at `S_cal`.
- Each folder check in section 4 raises the right error or warning.

Plus one check on real data: on the sample, the calibrated frame has no hot-pixel
holes (no pixels far below the sky), and the sky is flat to within a few percent
across the frame in each channel.

## 8. Decisions needed

1. **Scale the dark by ISO (3.1)** instead of only warning. Recommended: yes; the
   sample shows unscaled subtraction is badly wrong.
2. **Per-channel flat normalization (3.2)** instead of image2sl's global median.
   Recommended: yes.
3. **Exact saturation ceiling (3.5)**, which needs a per-frame
   `largest_usable_adu_value` in bandaid. Recommended: yes; it replaces milestone 2b.
4. **Bad pixels set to the saturation ceiling (3.6)** for now, revisited once
   bandaid's NaN handling is checked.

## 9. Still to check

- Whether a star's `peak_count` in bandaid is the raw peak pixel or has the
  background subtracted. If the background is subtracted, a saturated star's
  `peak_count` would be `S_cal` minus the sky, just under the ceiling. Section 3.5
  would then have to set saturated pixels higher than `S_cal`.
- How bandaid handles NaN pixels (3.6).
- image2sl subtracts the bias **and** the dark when both are given. With a dark that
  includes the pedestal (as the Origin's does), that subtracts the pedestal twice.
  origin2sl doesn't port that behavior.
