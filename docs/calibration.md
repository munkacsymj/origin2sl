# Calibration design note

Status: written 2026-11-30 (Phase 1 milestone 3), and implemented in
`src/origin2sl/calibration.py` (milestone 4). The decisions in section 8 were all
adopted.

## In brief

A raw picture from the camera isn't a clean record of the sky. Every pixel sits on a
constant offset (the *pedestal*). Some pixels make signal of their own from heat
(*hot pixels*). The optics make the corners darker than the middle, and dust casts
faint shadows. Calibration removes those effects so that what is left is light from
the sky, which bandaid can then measure.

The Origin saves three calibration pictures in each session folder:

- a **bias**, with no exposure at all, which measures the pedestal;
- a **dark**, taken with no light reaching the sensor, which measures the heat signal
  and the hot pixels;
- a **flat**, of an evenly lit surface, which measures how sensitivity changes across
  the picture.

origin2sl subtracts the dark from each light and divides by the flat. The details in
this note come from what the sample data showed:

- the dark can be taken at a different ISO (amplification setting) from the lights,
  as in the sample, so it has to be scaled first (section 3.1);
- the flat still contains the pedestal, which has to be removed, and each color is
  normalized separately (section 3.2);
- saturated and untrustworthy pixels have to be found and marked (sections 3.5 and
  3.6).

**What to read.** Sections 1, 3 and 4 describe what origin2sl does. Section 2 is the
evidence: the measurements on real data behind each choice, including older Origin
firmware and another telescope (the Dwarf Mini). Sections 5 to 9 are records and
loose ends. Words in *italics*, and many more, are in the [glossary](glossary.md).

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

Each session folder holds its own calibration files, and each folder's lights are
calibrated with that folder's own files (decision D10). The sample has:

| File | `IMAGETYP` | `ISOSPEED` | `EXPTIME` | `NSTACK` | Median |
|------|-----------|-----------|-----------|----------|--------|
| `Light0001.fits` … | LIGHT | 100 | 10 s | — | ~5,700 |
| `dark0003.fits` | DARK | 500 | 10 s | 12 | 4,975 |
| `bias0003.fits` | BIAS | 500 | 0.001 s | 9 | 4,989 |
| `flat.fits` | FLAT | 100 | 0.011 s | 30 | 33,740 |

All frames are 3856×2180, 16-bit, `BAYERPAT=GBRG`. The dark, bias and flat are
masters: `NSTACK` gives the number of frames the Origin combined. The dark and bias
were taken the night before the lights; the flat was taken that night too.

The bias is not mentioned in the top-level description
(`docs/original-description.md`), so D6 (exactly one dark and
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

### 2.1 Older firmware (1.0.4194) applies white balance to every frame

Measured on `Stephan's_Quintet_08-06-24_00_18_13` (2024): 36 lights, `bias09.fits`,
`dark09.fits` and `flat.fits`. These files are 3056×2048, a different sensor from
the 2026 sample, and their FITS headers hold nothing beyond the basic layout keywords:
no `BAYERPAT`, `ISOSPEED`, `EXPTIME` or `TIMEZONE`.

**The factors are recorded in `info.json`.** Its `captureParams` hold `redBalance` 78,
`greenBalance` 58 and `blueBalance` 120. Relative to green, those match the bias
exactly:

| Color | From `info.json` | Bias median ratio | Bayer position |
|---|---|---|---|
| Blue | 120/58 = 2.069 | 2.069 | (0,0) |
| Green | 1 | 1 | (0,1), (1,0) |
| Red | 78/58 = 1.345 | 1.344 | (1,1) |

So the pattern is **BGGR**. The bias's noise scales by the same factors (spread ÷
median is 0.0084–0.0087 in every color), so the factor is applied after the pedestal.

**The lights and the dark carry the same factors.** Three independent tests:

1. *Hot pixels.* Dark current doesn't depend on the color filter, so hot-pixel
   heights per color show the multiplier. At the 99.9th percentile, relative to
   green: dark blue 1.98, red 1.44; lights blue 2.00, red 1.40.
2. *Lights compared with the dark, pixel by pixel.* At the dark's hot pixels, the
   light's height ÷ the dark's height is the same in every color (median 0.40–0.42),
   so both went through the same scaling.
3. *Sky noise.* Multiplying a color by `w` multiplies variance ÷ signal by `w`. From
   Light01/Light02, relative to green: blue 2.20, red 1.42 (expected 2.07 and 1.34;
   read noise, also multiplied by `w²`, pushes them slightly higher).

So in this firmware each color's **effective gain is the sensor's gain divided by
that color's factor**, which is what per-color gain measurements on 2024-era data
find.

**The ceilings follow from the factors.** If the factors are the balance values ÷ 64
(blue 1.875, green 0.906, red 1.219), green tops out at 65,535 × 58/64 ≈ 59,391, within
7 ADU of the observed 59,384. Blue and red would go past 65,535, so the 16-bit clip
stops them first. The ÷ 64 base fits well but isn't proven.

**`dark09.fits` is already bias-subtracted, with negatives clipped to zero.** 86% of
its pixels are exactly 0. Subtracting the bias from it again would remove the
pedestal twice. The clipping also lifts the dark's average slightly, because its
negative noise is gone.

**The two green positions differ in hot pixels.** At the 99.9th percentile, (1,0) is
about 30% higher than (0,1), in both the dark and the lights. Their balance factor
and bias medians are the same, so this is probably a sensor property, not white
balance.

**Fitting the factor from the histogram comb doesn't work.** The comb shows that a
multiplier is present, but several factors fit it about equally well. The hot-pixel
and noise tests are the reliable ones.

**The 2026 firmware has no balance settings.** The sample's `info.json`
`captureParams` hold only `autoExposure`, `binning`, `exposure`, `iso` and
`temperature`, plus `bayer: gbrg`. That fits everything measured in the 2026 frames:
equal bias medians, equal hot-pixel heights, and one ceiling for every color. When
these firmware versions changed hasn't been established.

**What an old-firmware profile needs:**

- the Bayer pattern (BGGR), since the header doesn't give it;
- per-color gain `g_G × 58 / balance_c`, where `g_G` is green's gain, with the balance
  values read from `info.json`;
- per-color raw ceilings, or `"auto"` (3.5);
- a dark treated as already bias-subtracted (3.4 and section 4);
- the time zone and other metadata from somewhere other than the header.

### 2.2 A second telescope: the Dwarf Mini fits the same pattern

To check that the model isn't Origin-specific, the same tests were run on Dwarf Mini
data (firmware 1.1.5.2, IMX662 sensor, 1920×1080, RGGB). The frames were X Ari, 10 s
at gain 60, 2026-11-22, shared through the AAVSO Smart Telescope Working Group with a
README from the observer. Tested: the vendor bias and flat (gain 2), the six library
darks (10 s, gain 60, 12 °C) and 10 consecutive lights.

| Test | Dwarf Mini result |
|---|---|
| Pedestal per color | about 200 in all four colors, in the darks and the lights. The vendor bias is about 199.5 everywhere with a spread of 0.5 ADU, so it is a heavily averaged master. |
| Hot pixels per color in the dark (99th / 99.9th / 99.99th percentile above neighbors) | R 3.0 / 7.0 / 17.5; G 3.0 / 7.0 / 19.3 and 3.0 / 7.0 / 17.5; B 3.0 / 7.0 / 18.5 |
| Light ÷ dark at hot pixels | 0.95–1.02 in every color (gain, exposure and temperature all match, so 1.0 is expected) |
| Gain per color, from consecutive light pairs | R 1.12; G 1.17 and 1.16; B 1.11 e-/ADU, using the README's read noise of about 2.8 ADU. The observer's photon-transfer value is 1.18. |
| Value steps | 1 ADU; values 0–4,095, all used. No quantization like the Origin's ×25. |
| Ceiling per color | R and G pile up at 4,095, the 12-bit limit. B never got above 3,850 in these frames. |
| Telescope-side calibration | none: hot pixels appear in the lights at full strength |

So the Dwarf Mini behaves like the 2026 Origin: **no per-color factors, one gain, one
ceiling for every color, and genuinely raw frames.** The flat's channel ratios (R 0.61
and B 0.56 of green, after subtracting the bias) are the sensor's own color response,
not multipliers. The pedestal, the hot pixels and the noise all show the same
conversion in every color.

Other points:

- The flat varies only ±3–4% across the field, and dark current is tiny (7 ADU at the
  99.9th percentile). That is probably why image2sl's flat-scaled saturation rule
  (3.5) worked well enough on this telescope: with a nearly flat field, the
  approximation barely matters.
- The flat and bias are taken at gain 2, the lights at gain 60. That doesn't matter
  for the flat's shape, and the pedestal is about 200 at both gains.
- The six library darks are nearly identical (the difference of two has a spread of
  only 0.3 ADU), probably copies of one master. Read noise can't be measured from
  them.
- The observer's README calibrates exactly as section 3 proposes: bias subtracted from
  the flat, each Bayer channel normalized to its own median, then
  `(raw − dark) / flat`.
- Not calibration, but needed for its bandaid profile: `DATE-OBS` is the **end** of the
  exposure, in local time, with no time-zone keyword.

### 2.3 What Celestron's release notes say

Celestron lists every Origin firmware release at
<https://www.celestron.com/pages/origin-release-notes> (read 2026-11-30: stable
releases 1.0.4192 to 1.5.6286, beta 1.6.6328). The entries that bear on calibration
and file handling:

| Version (beta first, if earlier) | Release note | Meaning for origin2sl |
|---|---|---|
| 1.0.4194 | — | The 2024 data set (2.1): before every header change below, hence its sparse FITS headers |
| 1.2.5029 | "FITS file now contain more useful header information for post processing" | Probably where `MOUNT`, `BAYERPAT`, `EXPTIME` and the rest arrived |
| 1.2.5029 | "Subtract bias from flat during calibration" | A change to the telescope's own stacking. The saved 2026 `flat.fits` still contains the pedestal, so origin2sl must still subtract it (3.2). |
| 1.2.5139 | "Correct FITS image orientation" | The image orientation changed, which can change the Bayer pattern. (BGGR mirrored left to right is GBRG, the 2026 pattern, but the two data sets also use different sensors.) |
| 1.2.5139 | "Ensure dark frames always contain at least four averaged subframes" | Darks are averages, matching `NSTACK` = 12 in the 2026 dark |
| 1.2.5216 / 1.2.5227 | "Fix problem with DATE-OBS in dark and bias FITS headers being off by one month" | Before this, a dark's or bias's `DATE-OBS` is a month off. Any check on calibration age must allow for it. |
| 1.2.5211 / 1.2.5227 | "Add camera ID to FITS files" | When `CAMERA` (bandaid's `system_id`) appeared |
| 1.2.5282 | "Redoes calibration for 178 camera" | **Some Origins have a 178 camera** (probably the 3056×2048 sensor of the 2024 data), others the 678 ("Origin678C", 3856×2180) |
| 1.2.5282 | "Don't save WCS info in FITS headers for calibration frames" | Darks, biases and flats carry no WCS from here on |
| 1.2.5282 | "discard entire image directory on cancellation" | A cancelled session's folder can vanish. Beta 1.6.6328 also fixes raws from cancelled targets being deleted. The image-source layer must cope with folders disappearing or arriving incomplete. |

Nothing in the notes mentions white balance, so they don't say when the per-color
factors of 2.1 stopped. Candidates: beta 1.2.4352 ("Update QHY SDK", suggesting the
camera uses QHY's software kit), 1.2.5029 ("Massive under the hood improvements"),
and the color fixes in 1.2.5183 and 1.2.5195. The change may also belong to the
camera, not the firmware: a 678 camera may never have applied it.

Consequences:

- An Origin profile must be chosen by **camera and firmware**, not by `MOUNT` alone:
  the 178 and 678 cameras differ in size, plate scale, Bayer pattern and possibly
  white balance.
- **The camera can't be inferred from the firmware.** An Origin owner reports that
  Celestron says owners can swap cameras, even from night to night (unconfirmed:
  secondhand, not yet found in Celestron's documentation). So the camera is
  identified from each frame: from `CAMERA` (model and serial, e.g.
  `Origin678C-0123456789abcdef0`, present since 1.2.5227), or from the frame size
  when `CAMERA` is missing (3856×2180 for the 678; 3056×2048, probably the 178). The
  firmware (`CREATOR`) then only says what the firmware does to the data: headers,
  white balance, orientation.
- If cameras can be swapped, one telescope on one firmware version could take frames
  with both cameras. That would settle whether the white balance of 2.1 belongs to
  the camera or the firmware.
- The current stable firmware (1.5.6286) is newer than the 2026 sample (1.4.6084).
  The first data from a 1.5.x telescope should get the same tests as section 2
  before the profile is trusted for it.

## 3. Proposed calibration

### 3.1 Dark scaled to the light's ISO and exposure

```
D_L = B + (D − B) · (iso_L / iso_D) · (t_L / t_D)
```

`D − B` is the dark signal alone, without the pedestal. It is scaled to the light's
ISO and exposure, and put back on the pedestal. When the ISO and exposure match, the
factor is 1 and `D_L = D`.

This replaces part of decision D3, which said to calibrate anyway and log a warning
when the dark's ISO differs from the lights'. The quiet warning (one log line) stays, but origin2sl corrects for the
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

**This fallback doesn't work on old firmware (2.1).** There the pedestal differs by
color (5,997 / 2,898 / 2,899 / 3,896 in the 2024 bias), so one number can't stand in
for it. A per-color median of the dark would work only if the dark still contained
the pedestal, and the 2024 dark doesn't. So on old firmware a missing bias is a loud
error.

**A dark that is already bias-subtracted** (like `dark09.fits`) is used as `D − B`
directly: `D_L = B + D_sub · (iso_L/iso_D) · (t_L/t_D)`. It can't be calibrated
without a bias, since nothing else gives the pedestal.

### 3.5 Saturation

#### The problem

Saturation behaves differently on different telescopes, and on different firmware
for the same telescope (section 2). Each telescope has its own processing chain:
sensor full well, ADC limit, per-color multipliers, scaling, pedestal, a 16-bit clip.
Saturation can happen at any step of it. So a single raw number, adjusted by the flat
the way image2sl does, can't describe every telescope.

image2sl's `flat_scaled_saturation` divides one raw level by the mean flat value of
each color. It was designed around the Dwarf mini, where the flat is nearly uniform
(2.2), so the approximation did little harm there. As a general rule it is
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

| Parameter | What it covers | Origin, firmware 1.4.6084 | Origin, firmware 1.0.4194 | Dwarf Mini, firmware 1.1.5.2 |
|---|---|---|---|---|
| `raw_ceiling` — one value, one per color, or `"auto"` | where each color stops | 65,535 for all, or `"auto"` | about 59,384 for green, 65,535 for the others, or `"auto"` | 4,095 for all, or `"auto"` |
| `linear_fraction` | margin below the ceiling until linearity is measured: `T_c = linear_fraction × ceiling_c` | 0.9 for now | 0.9 for now | 0.9 for now |
| `grow_radius` | neighbors of a saturated pixel are also suspect (bandaid's Seestar code uses ±2 pixels) | 1 | 1 | 1 |
| `frame_kind` | `raw`, `precalibrated` (the telescope already applied its own flat) or `stacked` | `raw` | `raw` | `raw` |

**`"auto"`: find the ceiling from a folder's frames.** For each color, pool the
counts of the highest values over all the light frames in a session folder, and take
the highest value `M`. It is a pile-up if at least 3 pixels sit exactly on `M` and `M`
has at least 5× the count of any of the 50 values just below it. Pooling matters: the
Dwarf Mini has only 1.6 to 2.3 pixels per frame on 4,095, too few for a per-frame
test, but 16 to 23 over 10 frames. The Origin data passes either way (2026: 5 to 14
pixels per frame on 65,535, with 1 or 2 on each value below it; 2024: several hundred
per frame). If the folder has a pile-up, that color's ceiling is `M` for every frame
in the folder. If not, nothing in the folder reached the ceiling, and the profile's
fallback value is used. If a pile-up lands below the profile's fallback, origin2sl
uses the pile-up and logs a quiet warning. That catches a firmware change no one has
noticed yet.

**`frame_kind` covers the cases a per-color threshold can't:**

- **`raw`** (both Origin data sets and the Dwarf Mini): steps 1 and 2 as written.
- **`precalibrated`**: the telescope has already divided by its own flat, so the raw
  threshold really does vary pixel by pixel. Step 1 then uses
  `T_c / flat_pixel`, which is the rule image2sl approximates. None of the three data
  sets tested so far is precalibrated (the Dwarf Mini was the suspect; 2.2 shows its
  frames are raw).
- **`stacked`**: a pixel saturated in some of the subframes averages to a value below
  the ceiling, but is still corrupt. A stack can't show this. It needs either the
  subframes (bandaid's Seestar code builds its saturation mask from them) or a
  ceiling lowered by the stacking rule. origin2sl only processes single frames, so
  this is listed for completeness.

**Soft saturation**, where the response flattens before it clips, is covered by
`linear_fraction`, set from a linearity measurement instead of a guess.

#### What this needs from bandaid

- A per-frame `largest_usable_adu_value` (for `S_cal`), instead of only the
  profile value. This replaces milestone 2b's per-color saturation item. **Met
  without a fork change:** bandaid's `process_frame` lays per-frame user metadata
  over the header values, so origin2sl passes `S_cal` there
  (`src/origin2sl/photometry.py`), and it is what the `.star` file reports. Only
  bandaid's batch preparation (choosing stars for the FWHM) still uses the
  profile's 50000, which errs on the safe side.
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
- **Very hot in the dark:** dark signal above 15% of the dark's headroom (the
  dark's ceiling minus the pedestal; about 9,100 ADU on the sample). These pixels
  don't scale with ISO like the rest. Measured on the 20-43-40 folder (median of 10
  lights against the ISO 500 dark, sky about 75–110 ADU of noise per pixel):

  | D − B in the dark | Pixels | Scale to ISO 100 | Typical over-subtraction | Worst 10% |
  |---|---|---|---|---|
  | 500 – 2,000 | 83,000 | 0.192 | 5–11 ADU | 70–90 ADU |
  | 3,000 – 7,500 | 3,700 | 0.18–0.185 | 80–90 ADU | 210–290 ADU |
  | 7,500 – 10,000 | 244 | 0.186 | 120 ADU | 375 ADU |
  | 10,000 – 20,000 | 300 | 0.183–0.188 | 210–220 ADU | 580–820 ADU |
  | 20,000 – 60,000 | 220 | 0.167 | 750–1,800 ADU | 1,000–2,300 ADU |

  The error passes the sky noise at about 10,000 ADU. The limit is a fraction of the
  headroom, not a fixed ADU value, so it carries over to other cameras and ISOs (on
  the Dwarf Mini, 15% of 4,095 − 200 is about 580 ADU). It marks 598 more pixels
  (0.007%) on the sample, and cuts the pixels more than 5σ below the sky in Light0001
  from 385 to 168, and the deepest from −5,659 ADU to −1,251 ADU. The ratios were
  measured at one temperature; the hottest pixels are probably the most
  temperature-sensitive, so they could shift on other nights. `hot_fraction` in
  `build_masters` sets the limit.
- **Bad flat values** (section 3.2): treat the same way.

These are rare (under 0.01% of pixels). Setting them to `S_cal` is crude but safe.
Using NaN instead would be cleaner, but bandaid's handling of NaN pixels has not been
checked.

## 4. Checks before calibrating

Per folder, before any light is calibrated:

- Exactly one dark and one flat (D6). At most one bias.
- Every frame has the same shape and the same `BAYERPAT`; otherwise a loud error.
- When `CAMERA` is present, the dark, bias and flat have the same `CAMERA` value
  (model **and** serial) as the lights; otherwise a loud error. Cameras may be
  swapped between nights (2.3), and a dark or flat from another camera, even of the
  same model and size, is wrong for these lights. Without `CAMERA`, only the size
  check applies.
- `IMAGETYP` matches the file name (DARK, BIAS, FLAT); otherwise a loud error.
  Old firmware has no `IMAGETYP`, so this check applies only when the keyword is
  present.
- Detect a bias-subtracted dark: if more than half of its pixels are exactly 0 (86%
  in the 2024 dark; none in the 2026 dark), treat it as `D − B` (3.4) and log which
  kind it was.
- `ISOSPEED` of the dark and bias differs from the lights: dark scaled, quiet warning
  (one log line, D3).
- `ISOSPEED` of the flat differs from the lights: quiet warning. A flat's shape
  doesn't depend on ISO, so no correction is needed.
- `CCD-TEMP` of the dark differs from the lights by more than 5 °C: quiet warning.
  Dark signal roughly doubles every 6 °C, so this is the next biggest source of error
  after ISO. (The sample differs by 1.4 °C.)

Each master is loaded once per folder. A master is reused in another folder only if
its checksum matches, so each folder really is calibrated with its own files (D10).

## 5. What gets recorded

For each light, the conversion record stores the dark, flat and bias used (path,
size, modification time and checksum), so a result can be traced to its calibration
files ([conversion-record.md](conversion-record.md) section 2). The dark scale factor,
`S_cal` and the warnings go to the log, not the record. A light is not redone when a
calibration file changes (decision D11).

## 6. Known limitations

- **Bias level at the light's ISO is assumed equal to the bias at the dark's ISO.**
  Only ISO 500 bias frames exist. If the pedestal depends on ISO, every pixel gets a
  constant offset. A constant offset has almost no effect on photometry, because the
  sky background is measured and subtracted around each star. Settled by the open item
  on bias vs. ISO.
- **The bias's fixed pattern is taken at the wrong ISO for the flat.** The ISO 500
  pattern is about five times stronger than the ISO 100 pattern, so the flat is
  over-corrected by about 0.3% on about 0.07% of its pixels. Calibration frames at the
  lights' ISO remove this; Mark is working on a procedure for making them (D3).
- **Dark scaling assumes dark signal is proportional to ISO and exposure.** Measured
  only for ISO 500 → 100 at equal exposure. Amplifier glow, if any, may not scale this
  way.
- **No temperature correction**, only a warning. Very hot pixels are probably the
  most sensitive to temperature, which is one more reason they are marked bad
  (section 3.6) rather than scaled.
- **Ordinary hot pixels scale at about 0.19, not 0.2.** The ISO ratio slightly
  over-scales the dark, leaving pixels below about 2,000 ADU of dark signal 5–10 ADU
  too low in the light. That is well under the sky noise, so it is left alone.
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
- `"auto"` finds a pile-up at the right value; finds one from a folder whose frames
  each have only 1–2 pixels on the ceiling (the Dwarf Mini case); finds none in a
  folder without one and falls back to the profile; and warns when a pile-up lands
  below the profile value.
- The `precalibrated` rule divides the threshold by the flat pixel by pixel.
- Pixels saturated in the dark, very hot dark pixels and bad flat pixels end at
  `S_cal`. The very-hot limit scales with the headroom (a 12-bit camera gets a lower
  limit in ADU).
- Each folder check in section 4 raises the right error or warning.

Plus one check on real data: on the sample, the calibrated frame has no hot-pixel
holes (no pixels far below the sky), and the sky is flat to within a few percent
across the frame in each channel.

## 8. Decisions

All four were adopted, and `src/origin2sl/calibration.py` follows them.

1. **Scale the dark by ISO (3.1)** instead of only warning: the sample shows
   unscaled subtraction is badly wrong.
2. **Per-channel flat normalization (3.2)** instead of image2sl's global median.
3. **Saturation detected in raw, reported as one number (3.5)**, with per-color
   ceilings, `"auto"` detection, `linear_fraction` and `grow_radius`. The
   parameters live in origin2sl (`SaturationSettings` in `calibration.py`), not in
   the bandaid profile. `frame_kind` isn't implemented: every data set so far is
   `raw`. The per-frame `largest_usable_adu_value` needed no bandaid change.
4. **Bad pixels set to the saturation ceiling (3.6)** for now, to be revisited once
   bandaid's NaN handling is checked.

## 9. Still to check

- Whether a star's `peak_count` in bandaid is the raw peak pixel or has the
  background subtracted. If the background is subtracted, a saturated star's
  `peak_count` would be `S_cal` minus the sky, just under the ceiling. Section 3.5
  would then have to set saturated pixels higher than `S_cal`.
- How bandaid handles NaN pixels (3.6).
- image2sl subtracts the bias **and** the dark when both are given. That is right for
  a bias-subtracted dark like the 2024 one (2.1), which is probably what it was built
  for. With a dark that includes the pedestal, like the 2026 one, it subtracts the
  pedestal twice. origin2sl decides per dark (section 4) instead.
- Which firmware version dropped the white balance, between 1.0.4194 and 1.4.6084.
  Data from versions in between would settle it, and show which kind the Phase 2
  telescope produces.
- Whether the old firmware's absolute factors are the balance values ÷ 64 (2.1).
  Only the ratios between colors are proven.
