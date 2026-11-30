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

![Dark minus bias: block medians, hot-pixel fraction, a full-resolution crop and the histogram](figures/dark_minus_bias.png)

**Dark signal scales with ISO.** Hot pixels in the ISO 100 lights are about 0.19×
their height in the ISO 500 dark. This holds from 300 ADU to 40,000 ADU hot pixels
(ratios 0.17–0.19; a straight-line fit gives a slope of 0.17). That is close to the
expected 100/500 = 0.2. Subtracting the ISO 500 dark unscaled would over-subtract
every hot pixel by about five times, leaving thousands of deep negative holes in each
calibrated frame.

**The flat is raw.** The flat still contains the pedestal: its median is 33,740 with
about 4,990 of that being pedestal. Its exposure is 0.011 s, so it carries almost no
dark signal; the bias is the right thing to subtract from it (section 3.2).

**The dark's hot pixels barely show in the flat.** Scaled by ISO and exposure, a hot
pixel in the flat should be (100/500) × (0.011/10) ≈ 0.0002 of its height in the dark.
Measured against neighboring pixels of the same color:

| D − B in the dark | Pixels | Flat pixel above its neighbors | Expected |
|---|---|---|---|
| 200 – 1,000 | 307,601 | +1 ADU | +0.1 |
| 1,000 – 5,000 | 25,823 | +1 ADU | +0.3 |
| 5,000 – 20,000 | 1,349 | about 0 (noisy) | +1.5 |
| 20,000 – 65,535 | 406 | +20 ADU | +12 |
| saturated in the dark | 176 | +37 ADU | — |

The hottest pixels show about 3× the expected amount, but that is still under 0.1% of
a flat of about 35,000 ADU, well below the flat's pixel-to-pixel noise (about 200
ADU).

**The bias has a fixed pattern that seems to scale with ISO.** About 5,800 bias
pixels read more than 100 ADU above their neighbors (typically 132 ADU above). The
same pixels are +78 ADU above their neighbors in the dark (also ISO 500), so the
pattern is mostly real, not noise. In the ISO 100 flat they are only +22 ADU above,
about a fifth, close to the 100/500 ratio. So a bias taken at ISO 100 would probably
have a weaker pattern than the ISO 500 bias in the folder.

**The flat's channels differ a lot.** After the pedestal is removed, the channel
medians are G 35,000, R 23,300 and B 18,800. Within each channel the flat varies by
only about ±5% (0.1th percentile at 0.96 of the median). The worst pixel in R is at
0.86, probably dust. Normalizing by one median over all pixels (as image2sl does)
leaves blue pixels at about 0.65 and green at about 1.2.

**Saturation depends on the firmware.** Highest raw values in the light frames, per
Bayer position:

| Data set | Firmware | (0,0) | (0,1) | (1,0) | (1,1) |
|---|---|---|---|---|---|
| 2026 sample, 90 lights | 1.4.6084 | 65,535 | 65,535 | 65,535 | 65,535 |
| Stephan's Quintet 2024, 36 lights | 1.0.4194 | 65,535 | 59,384 | 59,384 | 65,535 |

- **2026:** all four colors stop at the 16-bit clip. Every other light value is a
  multiple of 25, but 65,535 isn't, so the clip comes after the ×25 scaling. The
  sensor's own limit is hidden behind the clip. Linearity near the top hasn't been
  measured.
- **2024:** that firmware multiplied each color by its own factor (visible in its bias
  as medians of 5,997 / 2,898 / 2,899 / 3,896). The green pair stops at 59,384, with
  hundreds of pixels per frame on exactly that value. That's probably the sensor's own
  limit after the green factor. The other two colors would pass 65,535 before the
  sensor saturates, so the 16-bit clip stops them first.

In both data sets, the ceiling shows up as a **pile-up**: many pixels on one exact
value, and nothing above it. The bandaid profile currently uses one value, 50,000,
for all colors. That's safe for both data sets but throws away the top 15–25% of the
range.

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

**Why the bias and not the dark.** The flat's exposure is too short to collect dark
signal (section 2). Subtracting the dark would remove up to 60,000 ADU of hot-pixel
signal that isn't in the flat. On the sample, the results are:

| Subtracted from the flat | Lowest normalized value | Below 0.9 | Below 0.5 | Zero or negative |
|---|---|---|---|---|
| Bias | 0.863 | 1 | 0 | 0 |
| Dark scaled to the flat's ISO and exposure | 0.863 | 1 | 0 | 0 |
| Unscaled dark (ISO 500, 10 s) | −2.26 | 6,262 | 553 | 330 |

The bias and a properly scaled dark give the same flat (largest difference 0.07%), so
the simpler bias is used. The unscaled dark creates thousands of false dim pixels, and
dividing a light by them would blow those pixels up or flip their sign.

Subtracting the ISO 500 bias from the ISO 100 flat over-corrects the bias's
fixed-pattern pixels by about 100 ADU, about 0.3% of the flat on about 0.07% of the
pixels. That is small enough to accept for now. A bias taken at the flat's ISO
removes it (section 6).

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

#### The problem

Saturation behaves differently on different telescopes, and on different firmware
for the same telescope (section 2). Each telescope has its own processing chain:
sensor full well, ADC limit, per-color multipliers, scaling, pedestal, a 16-bit clip.
Saturation can happen at any step of it. So a single raw number, adjusted by the flat
the way image2sl does, can't describe every telescope.

image2sl's `flat_scaled_saturation` divides one raw level by the mean flat value of
each color. It was designed around the Dwarf mini. As a general rule it is
approximate in both directions: a saturated pixel with an above-average flat value
lands below the threshold and is missed, and an unsaturated pixel with a
below-average flat value can land above it. It also ignores the pedestal subtracted
with the dark. On Origin 2024 data it would put green's threshold in the wrong place,
because green clips about 9% lower than the other colors.

#### The approach: detect in raw, report as one number

Saturation is handled in two separate steps.

**Step 1 — detect, in the raw frame (telescope-specific).** Whatever the chain does,
the result in the raw file is the same kind of thing: a pixel can't be trusted once
its value reaches a threshold for its color. Calibration comes later, so flats, darks
and normalization don't affect this step. All the telescope-specific behavior lives
here, described by the profile parameters below.

**Step 2 — report, after calibration (the same for every telescope).**

1. Calibrate as in 3.1–3.3.
2. Compute a ceiling that no good pixel can reach:
   `S_cal = ceil(max over colors c of (T_c − min(D_L[c])) / min(F_n[c])) + 1`,
   using good pixels only, where `T_c` is color c's raw threshold from step 1.
3. Set every pixel marked in step 1, and every bad pixel (3.6), to `S_cal` in `C`.
4. Pass `S_cal` to bandaid as the frame's `largest_usable_adu_value`, so it is also
   the value written to the `.star` file.

bandaid and the `.star` consumers then see one number per frame, whatever the
telescope did. A star whose core was saturated in the raw frame always has
`peak_count ≥ S_cal`, and an unsaturated star never does. For the 2026 sample, with
`T_c` = 65,535 × 0.9 ≈ 59,000, `S_cal` is about 54,000 / 0.86 ≈ 63,000.

#### Profile parameters for step 1

| Parameter | What it covers | Origin, firmware 1.4.6084 | Origin, firmware 1.0.4194 |
|---|---|---|---|
| `raw_ceiling` — one value, one per color, or `"auto"` | where each color stops | 65,535 for all, or `"auto"` | about 59,384 for green, 65,535 for the others, or `"auto"` |
| `linear_fraction` | margin below the ceiling until linearity is measured: `T_c = linear_fraction × ceiling_c` | 0.9 for now | 0.9 for now |
| `grow_radius` | neighbors of a saturated pixel are also suspect (bandaid's Seestar code uses ±2 pixels) | 1 | 1 |
| `frame_kind` | `raw`, `precalibrated` (the telescope already applied its own flat) or `stacked` | `raw` | `raw` |

**`"auto"`: find the ceiling in each frame.** For each color, take the frame's highest
value `M`. It is a pile-up if at least 3 pixels sit exactly on `M` and `M` has at
least 5× the count of any of the 50 values just below it. Both Origin data sets pass
this easily (2026: 5 to 14 pixels per frame on 65,535, with 1 or 2 on each value
below it; 2024: several hundred). If a frame has a pile-up, its ceiling for that
color is `M`. If not, nothing in the frame reached the ceiling, and the profile's
fallback value is used. If a pile-up lands below the profile's fallback, origin2sl
uses the pile-up and logs a quiet warning. That catches a firmware change no one has
noticed yet.

**`frame_kind` covers the cases a per-color threshold can't:**

- **`raw`** (both Origin data sets): steps 1 and 2 as written.
- **`precalibrated`**: the telescope has already divided by its own flat, so the raw
  threshold really does vary pixel by pixel. Step 1 then uses
  `T_c / flat_pixel`, which is the rule image2sl approximates. This is probably the
  Dwarf mini's case (to be confirmed).
- **`stacked`**: a pixel saturated in some of the subframes averages to a value below
  the ceiling, but is still corrupt. A stack can't show this. It needs either the
  subframes (bandaid's Seestar code builds its saturation mask from them) or a
  ceiling lowered by the stacking rule. origin2sl only processes single frames, so
  this is listed for completeness.

**Soft saturation**, where the response flattens before it clips, is covered by
`linear_fraction`, set from a linearity measurement instead of a guess.

#### What this needs from bandaid

- A per-frame `largest_usable_adu_value` (for `S_cal`), instead of only the
  profile value. This replaces milestone 2b's per-color saturation item.
- Where the step 1 parameters live: in the bandaid instrument profile, or in
  origin2sl's own profile. The bandaid profile would be the natural place if other
  telescopes are to use the same scheme. Until upstream agrees, origin2sl can keep
  them itself.

#### A standing diagnostic

The per-color maximum and pile-up survey used for section 2 should become a small
origin2sl command. Pointed at a folder of raw frames, it prints each color's ceiling,
the pile-up counts, and the bias medians per color. It's the first thing to run on a
new telescope or firmware version.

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
- **The bias's fixed pattern is taken at the wrong ISO for the flat.** The ISO 500
  pattern is about five times stronger than the ISO 100 pattern, so the flat is
  over-corrected by about 0.3% on about 0.07% of its pixels. Calibration frames at the
  lights' ISO (Mark's procedure, D3) remove this.
- **Dark scaling assumes dark signal is proportional to ISO and exposure.** Measured
  only for ISO 500 → 100 at equal exposure. Amplifier glow, if any, may not scale this
  way.
- **No temperature correction**, only a warning.
- **`linear_fraction` = 0.9 is a guess.** The sensor's linear range hasn't been
  measured for either firmware. Until it is, the top 10% below each ceiling is thrown
  away.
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
- Different ceilings per color (as in firmware 1.0.4194) are applied per color.
- `grow_radius` marks the neighbors of a saturated pixel.
- `"auto"` finds a pile-up at the right value; finds none in a frame without one and
  falls back to the profile; and warns when a pile-up lands below the profile value.
- The `precalibrated` rule divides the threshold by the flat pixel by pixel.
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
3. **Saturation detected in raw, reported as one number (3.5)**, with per-color
   ceilings, `"auto"` detection, `linear_fraction`, `grow_radius` and `frame_kind` in
   the profile. Needs a per-frame `largest_usable_adu_value` in bandaid.
   Recommended: yes; it replaces milestone 2b's per-color item. Also to decide:
   whether the step 1 parameters go in the bandaid profile or in origin2sl.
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
