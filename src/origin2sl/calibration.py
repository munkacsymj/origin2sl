"""Dark and flat calibration of raw Bayer light frames.

This module implements the calibration described in ``docs/calibration.md``:

- the dark is scaled to the light's ISO and exposure (section 3.1),
- the flat has the pedestal removed and is normalized per Bayer position
  (section 3.2),
- the calibrated light is ``(light - scaled dark) / normalized flat``
  (section 3.3),
- saturation is detected in the raw light and reported as one calibrated
  ceiling per frame (section 3.5),
- bad pixels are treated as saturated (section 3.6).

Everything here works on in-memory arrays and plain values. Finding the files
in a session folder and reading their headers is the caller's job; the header
checks of section 4 are in `check_calibration_headers`.

Bayer positions are the four ``(row, column)`` offsets ``(0, 0)``, ``(0, 1)``,
``(1, 0)`` and ``(1, 1)`` of each 2x2 cell, counted from the first row of the
array as stored.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

import numpy as np

logger = logging.getLogger(__name__)

#: The four Bayer positions of a 2x2 cell, as (row, column) offsets.
POSITIONS: tuple[tuple[int, int], ...] = ((0, 0), (0, 1), (1, 0), (1, 1))

#: Normalized flat values below this are bad pixels (section 3.2).
BAD_FLAT_LIMIT = 0.5

#: A dark with more than this fraction of pixels exactly 0 is taken to be
#: already bias-subtracted (section 4).
BIAS_SUBTRACTED_ZERO_FRACTION = 0.5

#: Dark and light sensor temperatures further apart than this get a warning.
HOT_DARK_FRACTION = 0.15
"""Dark pixels hotter than this fraction of the dark's headroom are bad pixels.

The headroom is the dark's ceiling minus the pedestal. On the 2026 sample the
hottest pixels don't scale with ISO the way the rest do (0.17 against 0.19 from
ISO 500 to 100), so the scaled dark over-subtracts them. The error passes the
sky noise at about 10,000 ADU above the pedestal, 15% of the headroom.
"""
TEMPERATURE_WARNING_C = 5.0

# Pile-up rule for "auto" ceilings (section 3.5).
PILEUP_MIN_PIXELS = 3
PILEUP_CONTRAST = 5
PILEUP_WINDOW = 50


class CalibrationError(Exception):
    """A calibration set that cannot be used, reported as a loud error."""


def bayer_positions(pattern: str) -> dict[str, list[tuple[int, int]]]:
    """Map each color of a Bayer pattern to its positions in the 2x2 cell.

    Parameters
    ----------
    pattern : str
        Four letters read row by row from the first row of the array, such as
        ``"GBRG"`` or ``"RGGB"``. Case is ignored.

    Returns
    -------
    dict of str to list of tuple of int
        ``"R"``, ``"G"`` and ``"B"`` to their ``(row, column)`` positions.
        Green has two.

    Raises
    ------
    ValueError
        If the pattern is not one red, two green and one blue.
    """
    letters = pattern.strip().upper()
    if len(letters) != len(POSITIONS) or sorted(letters) != ["B", "G", "G", "R"]:
        msg = f"not a Bayer pattern: {pattern!r}"
        raise ValueError(msg)
    colors: dict[str, list[tuple[int, int]]] = {"R": [], "G": [], "B": []}
    for letter, position in zip(letters, POSITIONS, strict=True):
        colors[letter].append(position)
    return colors


def _channel(array: np.ndarray, position: tuple[int, int]) -> np.ndarray:
    """Return a view of one Bayer position of an array."""
    row, column = position
    return array[row::2, column::2]


def is_bias_subtracted(dark: np.ndarray) -> bool:
    """Tell whether a dark has already had its bias removed.

    Firmware 1.0.4194 saves darks with the bias subtracted and negative values
    clipped to 0, so most of their pixels are exactly 0 (86% in the 2024 data).
    A dark that still holds the pedestal has almost none.

    Parameters
    ----------
    dark : numpy.ndarray
        The master dark.

    Returns
    -------
    bool
        True if more than half of the pixels are exactly 0.
    """
    return float(np.mean(dark == 0)) > BIAS_SUBTRACTED_ZERO_FRACTION


def dark_scale(
    *,
    light_iso: float | None,
    dark_iso: float | None,
    light_exposure: float | None,
    dark_exposure: float | None,
) -> float:
    """Factor that scales the dark signal to a light's ISO and exposure.

    Dark signal is taken to be proportional to ISO and to exposure time
    (section 3.1). A missing value on either side leaves that ratio at 1.

    Parameters
    ----------
    light_iso, dark_iso : float or None
        ISO (``ISOSPEED``) of the light and of the dark.
    light_exposure, dark_exposure : float or None
        Exposure time (``EXPTIME``) of the light and of the dark, in seconds.

    Returns
    -------
    float
        ``(light_iso / dark_iso) * (light_exposure / dark_exposure)``.

    Raises
    ------
    CalibrationError
        If an ISO or exposure is zero or negative.
    """
    factor = 1.0
    for light, dark, name in (
        (light_iso, dark_iso, "ISO"),
        (light_exposure, dark_exposure, "exposure"),
    ):
        if light is None or dark is None:
            continue
        if light <= 0 or dark <= 0:
            msg = f"{name} must be positive (light {light}, dark {dark})"
            raise CalibrationError(msg)
        factor *= light / dark
    return factor


def normalize_flat(
    flat: np.ndarray, pedestal: np.ndarray | float
) -> tuple[np.ndarray, np.ndarray]:
    """Remove the pedestal from a flat and normalize each Bayer position.

    Parameters
    ----------
    flat : numpy.ndarray
        The raw master flat, pedestal included.
    pedestal : numpy.ndarray or float
        The bias frame, or one number standing in for it.

    Returns
    -------
    normalized : numpy.ndarray
        The flat with each Bayer position divided by its own median, so each
        position has a median of 1. Bad pixels are set to 1.0.
    bad : numpy.ndarray of bool
        True where the normalized flat was not finite or below
        `BAD_FLAT_LIMIT`.

    Raises
    ------
    CalibrationError
        If a Bayer position of the flat has no signal above the pedestal.
    """
    signal = np.asarray(flat, dtype=float) - pedestal
    normalized = np.empty_like(signal)
    for position in POSITIONS:
        values = _channel(signal, position)
        median = float(np.median(values))
        if not median > 0:
            msg = f"flat has no signal above the pedestal at Bayer position {position}"
            raise CalibrationError(msg)
        _channel(normalized, position)[...] = values / median
    bad = ~np.isfinite(normalized) | (normalized < BAD_FLAT_LIMIT)
    normalized[bad] = 1.0
    return normalized, bad


@dataclass(frozen=True)
class Masters:
    """The calibration masters of one session folder, ready to apply.

    Build it with `build_masters`.

    Attributes
    ----------
    pedestal : numpy.ndarray or float
        The bias frame, or one number standing in for it (section 3.4).
    dark_signal : numpy.ndarray
        The dark with the pedestal removed: ``dark - bias``.
    flat : numpy.ndarray
        The normalized flat (`normalize_flat`).
    bad : numpy.ndarray of bool
        Pixels that can't be calibrated: bad flat values and pixels saturated
        in the dark (section 3.6).
    dark_iso, dark_exposure : float or None
        ISO and exposure of the dark, for `dark_scale`.
    pedestal_is_scalar : bool
        True when no bias was given and the dark's median stands in for it.
    """

    pedestal: np.ndarray | float
    dark_signal: np.ndarray
    flat: np.ndarray
    bad: np.ndarray
    dark_iso: float | None
    dark_exposure: float | None
    pedestal_is_scalar: bool


def build_masters(
    *,
    dark: np.ndarray,
    flat: np.ndarray,
    bias: np.ndarray | None = None,
    dark_iso: float | None = None,
    dark_exposure: float | None = None,
    dark_ceiling: float | None = None,
    hot_fraction: float | None = HOT_DARK_FRACTION,
    allow_scalar_pedestal: bool = True,
) -> Masters:
    """Prepare a session folder's dark, flat and bias for calibration.

    Parameters
    ----------
    dark : numpy.ndarray
        The master dark. It may still hold the pedestal, or (old firmware) be
        already bias-subtracted; `is_bias_subtracted` tells which.
    flat : numpy.ndarray
        The raw master flat.
    bias : numpy.ndarray or None
        The master bias, if the folder has one.
    dark_iso, dark_exposure : float or None
        ISO and exposure time of the dark.
    dark_ceiling : float or None
        Raw value at which a dark pixel is saturated. Such pixels become bad
        pixels. None skips this check and the `hot_fraction` check.
    hot_fraction : float or None
        Dark pixels whose signal above the pedestal exceeds this fraction of
        the headroom (``dark_ceiling`` minus the pedestal's median) become bad
        pixels, because their dark doesn't scale reliably. None skips it.
    allow_scalar_pedestal : bool
        Whether the dark's median may stand in for a missing bias. It can't on
        firmware whose pedestal differs by color (1.0.4194), so the caller
        passes False there.

    Returns
    -------
    Masters
        The prepared masters.

    Raises
    ------
    CalibrationError
        If the frames have different shapes, or the bias is missing and can't
        be replaced (section 3.4).
    """
    dark = np.asarray(dark, dtype=float)
    shapes = {dark.shape, np.shape(flat)}
    if bias is not None:
        shapes.add(np.shape(bias))
    if len(shapes) != 1:
        msg = f"calibration frames have different shapes: {sorted(shapes)}"
        raise CalibrationError(msg)

    subtracted = is_bias_subtracted(dark)
    pedestal: np.ndarray | float
    if bias is not None:
        pedestal = np.asarray(bias, dtype=float)
        dark_signal = dark if subtracted else dark - pedestal
    elif subtracted:
        msg = "the dark is already bias-subtracted, and no bias gives the pedestal"
        raise CalibrationError(msg)
    elif not allow_scalar_pedestal:
        msg = "no bias, and this firmware's pedestal differs by color"
        raise CalibrationError(msg)
    else:
        pedestal = float(np.median(dark))
        dark_signal = dark - pedestal
        logger.info("no bias: using the dark's median, %.1f, as the pedestal", pedestal)

    normalized_flat, bad = normalize_flat(flat, pedestal)
    if dark_ceiling is not None and not subtracted:
        bad = bad | (dark >= dark_ceiling)
    if dark_ceiling is not None and hot_fraction is not None:
        headroom = dark_ceiling - float(np.median(pedestal))
        bad = bad | (dark_signal >= hot_fraction * headroom)

    return Masters(
        pedestal=pedestal,
        dark_signal=dark_signal,
        flat=normalized_flat,
        bad=bad,
        dark_iso=dark_iso,
        dark_exposure=dark_exposure,
        pedestal_is_scalar=bias is None,
    )


@dataclass(frozen=True)
class SaturationSettings:
    """How saturation is detected in raw frames (section 3.5, step 1).

    Attributes
    ----------
    ceilings : dict of str to float
        Each color's raw ceiling (``"R"``, ``"G"``, ``"B"``): the profile value,
        or the pile-up found by `pileup_ceilings` for "auto".
    linear_fraction : float
        Margin below the ceiling: a pixel is saturated at
        ``linear_fraction * ceiling`` and above.
    grow_radius : int
        Pixels within this many pixels of a saturated pixel are also marked.
    """

    ceilings: Mapping[str, float]
    linear_fraction: float = 0.9
    grow_radius: int = 1

    def thresholds(self, pattern: str) -> dict[tuple[int, int], float]:
        """Return the raw saturation threshold of each Bayer position.

        Parameters
        ----------
        pattern : str
            The frame's Bayer pattern, such as ``"GBRG"``.

        Returns
        -------
        dict of tuple of int to float
            Bayer position to its threshold, ``linear_fraction * ceiling``.
        """
        result = {}
        for color, positions in bayer_positions(pattern).items():
            for position in positions:
                result[position] = self.linear_fraction * self.ceilings[color]
        return result


def pileup_ceilings(
    frames: Iterable[np.ndarray],
    pattern: str,
    fallback: Mapping[str, float],
) -> tuple[dict[str, float], list[str]]:
    """Find each color's raw ceiling from the pile-up at the top of a folder.

    The counts of each color's values are pooled over all the frames, because
    a single frame may have only one or two pixels at the ceiling. A color's
    highest value ``M`` is a pile-up if at least `PILEUP_MIN_PIXELS` pixels sit
    on it and it has at least `PILEUP_CONTRAST` times the count of any of the
    `PILEUP_WINDOW` values just below it.

    Parameters
    ----------
    frames : iterable of numpy.ndarray
        The raw integer light frames of one session folder.
    pattern : str
        Their Bayer pattern.
    fallback : dict of str to float
        Each color's profile ceiling, used when no pile-up is found.

    Returns
    -------
    ceilings : dict of str to float
        Each color's ceiling.
    warnings : list of str
        One message for each pile-up found below the profile ceiling, which
        may mean a firmware change.
    """
    colors = bayer_positions(pattern)
    counts: dict[str, dict[int, int]] = {color: {} for color in colors}
    for frame in frames:
        for color, positions in colors.items():
            values = np.concatenate(
                [_channel(np.asarray(frame), p).ravel() for p in positions]
            )
            top = values.max()
            near = values[values >= top - PILEUP_WINDOW].astype(np.int64)
            found, number = np.unique(near, return_counts=True)
            pooled = counts[color]
            for value, count in zip(found.tolist(), number.tolist(), strict=True):
                pooled[value] = pooled.get(value, 0) + count

    ceilings: dict[str, float] = {}
    warnings: list[str] = []
    for color, pooled in counts.items():
        ceiling = float(fallback[color])
        if pooled:
            top = max(pooled)
            below = [pooled.get(top - k, 0) for k in range(1, PILEUP_WINDOW + 1)]
            at_top = pooled[top]
            if at_top >= PILEUP_MIN_PIXELS and at_top >= PILEUP_CONTRAST * max(below):
                if top < ceiling:
                    warnings.append(
                        f"{color} pile-up at {top}, below the profile ceiling "
                        f"{ceiling:g}; using {top}"
                    )
                ceiling = float(top)
        ceilings[color] = ceiling
    return ceilings, warnings


def raw_saturation_mask(
    light: np.ndarray,
    thresholds: Mapping[tuple[int, int], float],
    grow_radius: int = 0,
) -> np.ndarray:
    """Mark the pixels of a raw light at or above their color's threshold.

    Parameters
    ----------
    light : numpy.ndarray
        The raw light frame.
    thresholds : dict of tuple of int to float
        Each Bayer position's threshold (`SaturationSettings.thresholds`).
    grow_radius : int
        Also mark pixels within this many pixels (in rows and columns) of a
        saturated pixel.

    Returns
    -------
    numpy.ndarray of bool
        True at saturated pixels and their neighbors.
    """
    light = np.asarray(light)
    mask = np.zeros(light.shape, dtype=bool)
    for position in POSITIONS:
        _channel(mask, position)[...] = (
            _channel(light, position) >= thresholds[position]
        )
    if grow_radius > 0 and mask.any():
        rows, columns = mask.shape
        padded = np.pad(mask, grow_radius)
        grown = np.zeros_like(mask)
        for dy in range(-grow_radius, grow_radius + 1):
            for dx in range(-grow_radius, grow_radius + 1):
                grown |= padded[
                    grow_radius + dy : grow_radius + dy + rows,
                    grow_radius + dx : grow_radius + dx + columns,
                ]
        mask = grown
    return mask


@dataclass(frozen=True)
class CalibratedFrame:
    """A calibrated light and what is needed to report it.

    Attributes
    ----------
    data : numpy.ndarray
        The calibrated frame, float64. Saturated and bad pixels hold `ceiling`.
    ceiling : int
        The calibrated saturation ceiling (section 3.5, step 2). Pass it to
        bandaid as the frame's ``largest_usable_adu_value``.
    saturated : numpy.ndarray of bool
        Pixels set to `ceiling`: saturated in the raw frame, or bad.
    dark_scale : float
        Factor the dark signal was multiplied by.
    warnings : list of str
        Quiet warnings for this frame, such as the dark being scaled. The
        caller logs them once per folder (D3), not once per frame.
    """

    data: np.ndarray
    ceiling: int
    saturated: np.ndarray
    dark_scale: float
    warnings: list[str] = field(default_factory=list)


def calibrate(
    light: np.ndarray,
    masters: Masters,
    *,
    pattern: str,
    saturation: SaturationSettings,
    light_iso: float | None = None,
    light_exposure: float | None = None,
) -> CalibratedFrame:
    """Calibrate one raw light frame.

    Parameters
    ----------
    light : numpy.ndarray
        The raw light frame.
    masters : Masters
        Its session folder's masters (`build_masters`).
    pattern : str
        The frame's Bayer pattern.
    saturation : SaturationSettings
        How saturation is detected in the raw frame.
    light_iso, light_exposure : float or None
        ISO and exposure time of the light, for scaling the dark.

    Returns
    -------
    CalibratedFrame
        The calibrated frame, its ceiling and its saturated pixels.

    Raises
    ------
    CalibrationError
        If the light's shape differs from the masters'.
    """
    light = np.asarray(light)
    if light.shape != masters.flat.shape:
        msg = f"light is {light.shape}, calibration frames are {masters.flat.shape}"
        raise CalibrationError(msg)

    warnings: list[str] = []
    scale = dark_scale(
        light_iso=light_iso,
        dark_iso=masters.dark_iso,
        light_exposure=light_exposure,
        dark_exposure=masters.dark_exposure,
    )
    if (
        light_iso is not None
        and masters.dark_iso is not None
        and light_iso != masters.dark_iso
    ):
        warnings.append(
            f"dark scaled from ISO {masters.dark_iso:g} to ISO {light_iso:g}"
        )

    scaled_dark = masters.pedestal + masters.dark_signal * scale
    data = (light.astype(float) - scaled_dark) / masters.flat

    thresholds = saturation.thresholds(pattern)
    good = ~masters.bad
    bound = -math.inf
    for position, threshold in thresholds.items():
        channel_good = _channel(good, position)
        dark_values = _channel(np.broadcast_to(scaled_dark, light.shape), position)
        lowest_dark = float(dark_values[channel_good].min())
        lowest_flat = float(_channel(masters.flat, position)[channel_good].min())
        bound = max(bound, (threshold - lowest_dark) / lowest_flat)
    ceiling = math.ceil(bound) + 1

    saturated = raw_saturation_mask(light, thresholds, saturation.grow_radius)
    saturated |= masters.bad
    data[saturated] = ceiling

    return CalibratedFrame(
        data=data,
        ceiling=ceiling,
        saturated=saturated,
        dark_scale=scale,
        warnings=warnings,
    )


def check_calibration_headers(
    light: Mapping,
    dark: Mapping,
    flat: Mapping,
    bias: Mapping | None = None,
) -> list[str]:
    """Check that a folder's calibration frames fit its lights (section 4).

    Parameters
    ----------
    light : mapping
        The header of one light frame (an `astropy.io.fits.Header` works).
    dark, flat : mapping
        The headers of the master dark and master flat.
    bias : mapping or None
        The header of the master bias, if there is one.

    Returns
    -------
    list of str
        Quiet warnings: flat or bias ISO, or temperature mismatches. A dark
        at another ISO isn't reported here: `calibrate` scales it and says so.

    Raises
    ------
    CalibrationError
        Loud errors: a different size, Bayer pattern or camera, or an
        ``IMAGETYP`` that doesn't match the frame's role.
    """
    frames = {"dark": dark, "flat": flat}
    if bias is not None:
        frames["bias"] = bias

    for name, header in frames.items():
        for key in ("NAXIS1", "NAXIS2", "BAYERPAT", "CAMERA"):
            if key in light and key in header and header[key] != light[key]:
                msg = f"{name} {key} is {header[key]!r}, the lights' is {light[key]!r}"
                raise CalibrationError(msg)
        kind = header.get("IMAGETYP")
        if kind is not None and str(kind).strip().upper() != name.upper():
            msg = f"the {name} frame's IMAGETYP is {kind!r}"
            raise CalibrationError(msg)

    warnings = []
    light_iso = light.get("ISOSPEED")
    for name, header in frames.items():
        iso = header.get("ISOSPEED")
        # The dark's ISO is reported by `calibrate`, which scales it.
        if name != "dark" and None not in (iso, light_iso) and iso != light_iso:
            warnings.append(
                f"{name} is ISO {iso}, lights are ISO {light_iso} "
                "(no correction needed)"
            )
    light_temp = light.get("CCD-TEMP")
    dark_temp = dark.get("CCD-TEMP")
    if (
        light_temp is not None
        and dark_temp is not None
        and abs(light_temp - dark_temp) > TEMPERATURE_WARNING_C
    ):
        warnings.append(
            f"dark was at {dark_temp} C, lights at {light_temp} C "
            "(no temperature correction)"
        )
    return warnings
