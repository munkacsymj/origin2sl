"""Unit tests for origin2sl.calibration on small synthetic frames.

Each test builds frames whose answer is known: a pedestal, hot pixels and a
vignetted, color-dependent flat put in by hand must come back out exactly.
"""

from typing import ClassVar

import numpy as np
import pytest

from origin2sl.calibration import (
    POSITIONS,
    CalibrationError,
    SaturationSettings,
    bayer_positions,
    build_masters,
    calibrate,
    check_calibration_headers,
    dark_scale,
    is_bias_subtracted,
    normalize_flat,
    pileup_ceilings,
    raw_saturation_mask,
)

SHAPE = (40, 60)
PATTERN = "GBRG"
PEDESTAL = 5000.0
SKY = 800.0
HIGH = {"R": 1e9, "G": 1e9, "B": 1e9}  # ceilings nothing reaches


def channel(array, position):
    return array[position[0] :: 2, position[1] :: 2]


@pytest.fixture
def rng():
    return np.random.default_rng(1)


@pytest.fixture
def bias(rng):
    """A bias with a little fixed pattern around the pedestal."""
    return PEDESTAL + rng.normal(0, 20, SHAPE)


@pytest.fixture
def hot(rng):
    """Dark signal at ISO 500: mostly near 0, a few hot pixels."""
    signal = np.abs(rng.normal(0, 30, SHAPE))
    signal[5, 7] = 20000
    signal[20, 31] = 3000
    return signal


@pytest.fixture
def vignette():
    """A flat shape: darker toward the corners, different per color."""
    rows, columns = np.indices(SHAPE)
    dy = (rows - SHAPE[0] / 2) / SHAPE[0]
    dx = (columns - SHAPE[1] / 2) / SHAPE[1]
    r2 = dy**2 + dx**2
    shape = 1.0 - 0.3 * r2
    color = np.empty(SHAPE)
    for position, level in zip(POSITIONS, (35000, 19000, 23000, 35000), strict=True):
        channel(color, position)[...] = level
    return shape * color


def light_from(bias, hot, vignette, *, scale=0.2, sky=SKY):
    """A light whose calibrated value is exactly `sky` everywhere."""
    flat_n, _ = normalize_flat(vignette + bias, bias)
    return bias + hot * scale + sky * flat_n


def masters_for(bias, hot, vignette, **kwargs):
    return build_masters(
        dark=bias + hot,
        flat=vignette + bias,
        bias=bias,
        dark_iso=500,
        dark_exposure=10.0,
        **kwargs,
    )


class TestBayerPositions:
    def test_gbrg(self):
        assert bayer_positions("GBRG") == {
            "R": [(1, 0)],
            "G": [(0, 0), (1, 1)],
            "B": [(0, 1)],
        }

    def test_case_and_spaces_ignored(self):
        assert bayer_positions(" rggb ")["R"] == [(0, 0)]

    @pytest.mark.parametrize("pattern", ["RGB", "RRGB", "GGGG", "XGGB"])
    def test_rejects_non_bayer(self, pattern):
        with pytest.raises(ValueError, match="Bayer"):
            bayer_positions(pattern)


class TestDarkScale:
    def test_iso_500_to_100(self):
        assert dark_scale(
            light_iso=100, dark_iso=500, light_exposure=10, dark_exposure=10
        ) == pytest.approx(0.2)

    def test_exposure_scales_too(self):
        assert dark_scale(
            light_iso=100, dark_iso=100, light_exposure=30, dark_exposure=10
        ) == pytest.approx(3.0)

    def test_missing_values_leave_ratio_at_one(self):
        assert dark_scale(
            light_iso=None, dark_iso=500, light_exposure=None, dark_exposure=10
        ) == pytest.approx(1.0)

    def test_rejects_zero(self):
        with pytest.raises(CalibrationError, match="ISO"):
            dark_scale(light_iso=0, dark_iso=500, light_exposure=10, dark_exposure=10)


class TestNormalizeFlat:
    def test_each_position_has_median_one(self, bias, vignette):
        flat_n, bad = normalize_flat(vignette + bias, bias)
        for position in POSITIONS:
            assert np.median(channel(flat_n, position)) == pytest.approx(1.0)
        assert not bad.any()

    def test_low_and_dead_pixels_are_bad(self, bias, vignette):
        flat = vignette + bias
        flat[3, 4] = bias[3, 4]  # no signal
        flat[10, 10] = bias[10, 10] + 100  # far below its neighbors
        flat_n, bad = normalize_flat(flat, bias)
        assert bad[3, 4]
        assert bad[10, 10]
        assert flat_n[3, 4] == 1.0
        assert bad.sum() == 2

    def test_flat_without_signal_is_an_error(self, bias):
        with pytest.raises(CalibrationError, match="no signal"):
            normalize_flat(bias.copy(), bias)


class TestBuildMasters:
    def test_with_bias(self, bias, hot, vignette):
        masters = masters_for(bias, hot, vignette)
        np.testing.assert_allclose(masters.dark_signal, hot)
        assert not masters.pedestal_is_scalar

    def test_without_bias_uses_dark_median(self, hot, vignette):
        masters = build_masters(dark=PEDESTAL + hot, flat=vignette + PEDESTAL)
        assert masters.pedestal_is_scalar
        assert masters.pedestal == pytest.approx(np.median(PEDESTAL + hot))

    def test_without_bias_can_be_forbidden(self, hot, vignette):
        with pytest.raises(CalibrationError, match="differs by color"):
            build_masters(
                dark=PEDESTAL + hot,
                flat=vignette + PEDESTAL,
                allow_scalar_pedestal=False,
            )

    def test_bias_subtracted_dark_is_used_as_is(self, bias, vignette):
        """Firmware 1.0.4194: the dark is already dark - bias, clipped at 0."""
        dark = np.zeros(SHAPE)
        dark[5, 7] = 20000
        masters = build_masters(dark=dark, flat=vignette + bias, bias=bias)
        np.testing.assert_array_equal(masters.dark_signal, dark)

    def test_bias_subtracted_dark_needs_a_bias(self, vignette):
        with pytest.raises(CalibrationError, match="bias-subtracted"):
            build_masters(dark=np.zeros(SHAPE), flat=vignette + PEDESTAL)

    def test_shapes_must_match(self, bias, hot, vignette):
        with pytest.raises(CalibrationError, match="shapes"):
            build_masters(dark=bias + hot, flat=(vignette + bias)[:, :-2], bias=bias)

    def test_saturated_dark_pixels_are_bad(self, bias, hot, vignette):
        dark = bias + hot
        dark[8, 9] = 65535
        masters = build_masters(
            dark=dark,
            flat=vignette + bias,
            bias=bias,
            dark_ceiling=65535,
            hot_fraction=None,
        )
        assert masters.bad[8, 9]
        assert masters.bad.sum() == 1

    def test_very_hot_dark_pixels_are_bad(self, bias, hot, vignette):
        # Headroom is about 60,535, so the limit is about 9,080: the 20,000
        # pixel is bad, the 3,000 pixel is kept.
        masters = build_masters(
            dark=bias + hot, flat=vignette + bias, bias=bias, dark_ceiling=65535
        )
        assert masters.bad[5, 7]
        assert not masters.bad[20, 31]
        assert masters.bad.sum() == 1

    def test_hot_limit_scales_with_headroom(self, vignette):
        # A 12-bit camera with a pedestal of 200: headroom 3,895, limit ~584.
        bias = np.full(SHAPE, 200.0)
        dark = bias.copy()
        dark[2, 2] = 200 + 600
        dark[4, 4] = 200 + 500
        masters = build_masters(
            dark=dark, flat=vignette + bias, bias=bias, dark_ceiling=4095
        )
        assert masters.bad[2, 2]
        assert not masters.bad[4, 4]

    def test_hot_limit_needs_a_dark_ceiling(self, bias, hot, vignette):
        masters = build_masters(dark=bias + hot, flat=vignette + bias, bias=bias)
        assert not masters.bad.any()


class TestIsBiasSubtracted:
    def test_mostly_zero(self):
        dark = np.zeros(SHAPE)
        dark[:5] = 10
        assert is_bias_subtracted(dark)

    def test_with_pedestal(self, bias, hot):
        assert not is_bias_subtracted(bias + hot)


class TestCalibrate:
    def test_recovers_the_sky_exactly(self, bias, hot, vignette):
        light = light_from(bias, hot, vignette)
        result = calibrate(
            light,
            masters_for(bias, hot, vignette),
            pattern=PATTERN,
            saturation=SaturationSettings(HIGH),
            light_iso=100,
            light_exposure=10.0,
        )
        np.testing.assert_allclose(result.data, SKY)
        assert result.dark_scale == pytest.approx(0.2)
        assert result.warnings == ["dark scaled from ISO 500 to ISO 100"]
        assert not result.saturated.any()

    def test_unscaled_dark_leaves_hot_pixel_holes(self, bias, hot, vignette):
        """Why scaling matters: an ISO-500 dark subtracted at full strength."""
        light = light_from(bias, hot, vignette)
        result = calibrate(
            light,
            masters_for(bias, hot, vignette),
            pattern=PATTERN,
            saturation=SaturationSettings(HIGH),
        )
        assert result.dark_scale == 1.0
        assert result.data[5, 7] < -10000

    def test_equal_iso_needs_no_warning(self, bias, hot, vignette):
        light = light_from(bias, hot, vignette, scale=1.0)
        masters = masters_for(bias, hot, vignette)
        result = calibrate(
            light,
            masters,
            pattern=PATTERN,
            saturation=SaturationSettings(HIGH),
            light_iso=500,
            light_exposure=10.0,
        )
        np.testing.assert_allclose(result.data, SKY)
        assert result.warnings == []

    def test_scalar_pedestal_when_bias_is_flat(self, hot, vignette):
        """Without a bias, a uniform pedestal is still removed exactly."""
        dark = PEDESTAL + hot
        masters = build_masters(
            dark=dark, flat=vignette + PEDESTAL, dark_iso=500, dark_exposure=10
        )
        median_dark = np.median(dark)
        assert masters.pedestal == pytest.approx(median_dark)
        light = median_dark + (dark - median_dark) * 0.2 + SKY * masters.flat
        result = calibrate(
            light,
            masters,
            pattern=PATTERN,
            saturation=SaturationSettings(HIGH),
            light_iso=100,
            light_exposure=10.0,
        )
        np.testing.assert_allclose(result.data, SKY)

    def test_shape_mismatch_is_an_error(self, bias, hot, vignette):
        with pytest.raises(CalibrationError, match="light is"):
            calibrate(
                np.zeros((10, 10)),
                masters_for(bias, hot, vignette),
                pattern=PATTERN,
                saturation=SaturationSettings(HIGH),
            )


class TestSaturation:
    settings = SaturationSettings({"R": 65535, "G": 65535, "B": 65535}, 0.9, 0)

    def test_thresholds_per_position(self):
        settings = SaturationSettings({"R": 100, "G": 200, "B": 300}, 0.5)
        assert settings.thresholds("GBRG") == {
            (0, 0): 100,
            (0, 1): 150,
            (1, 0): 50,
            (1, 1): 100,
        }

    def test_raw_saturated_pixels_get_the_ceiling(self, bias, hot, vignette):
        light = light_from(bias, hot, vignette)
        light[12, 14] = 65535
        result = calibrate(
            light,
            masters_for(bias, hot, vignette),
            pattern=PATTERN,
            saturation=self.settings,
            light_iso=100,
            light_exposure=10.0,
        )
        assert result.data[12, 14] == result.ceiling
        assert result.saturated.sum() == 1

    def test_no_unsaturated_pixel_reaches_the_ceiling(self, bias, hot, vignette):
        """Every pixel just under the raw threshold stays below the ceiling.

        That includes the most vignetted corner, where dividing by the flat
        raises the value most, and the lowest dark.
        """
        masters = masters_for(bias, hot, vignette)
        threshold = 0.9 * 65535
        light = np.full(SHAPE, np.nextafter(threshold, 0))
        result = calibrate(
            light,
            masters,
            pattern=PATTERN,
            saturation=self.settings,
            light_iso=100,
            light_exposure=10.0,
        )
        assert not result.saturated.any()
        assert result.data.max() < result.ceiling
        # The ceiling is a bound, not far above the highest good pixel.
        assert result.data.max() > 0.99 * result.ceiling

    def test_per_color_ceilings(self, bias, hot, vignette):
        """Firmware 1.0.4194: green clips lower than red and blue."""
        settings = SaturationSettings({"R": 65535, "G": 59384, "B": 65535}, 1.0, 0)
        light = light_from(bias, hot, vignette)
        light[0, 0] = 59384  # green at the green ceiling: saturated
        light[1, 0] = 59384  # red, well below the red ceiling: not
        result = calibrate(
            light,
            masters_for(bias, hot, vignette),
            pattern=PATTERN,
            saturation=settings,
            light_iso=100,
            light_exposure=10.0,
        )
        assert result.saturated[0, 0]
        assert not result.saturated[1, 0]

    def test_grow_radius_marks_neighbors(self):
        light = np.zeros((9, 9))
        light[4, 4] = 100
        thresholds = dict.fromkeys(POSITIONS, 50)
        mask = raw_saturation_mask(light, thresholds, grow_radius=1)
        assert mask.sum() == 9
        assert mask[3:6, 3:6].all()

    def test_bad_pixels_get_the_ceiling(self, bias, hot, vignette):
        dark = bias + hot
        dark[8, 9] = 65535
        masters = build_masters(
            dark=dark,
            flat=vignette + bias,
            bias=bias,
            dark_iso=500,
            dark_exposure=10.0,
            dark_ceiling=65535,
        )
        light = light_from(bias, hot, vignette)
        result = calibrate(
            light,
            masters,
            pattern=PATTERN,
            saturation=self.settings,
            light_iso=100,
            light_exposure=10.0,
        )
        assert result.saturated[8, 9]
        assert result.data[8, 9] == result.ceiling


class TestPileupCeilings:
    fallback: ClassVar[dict] = {"R": 4095, "G": 4095, "B": 4095}

    def frames(self, rng, n, on_ceiling):
        """Frames of 12-bit noise with `on_ceiling` green pixels at 4095."""
        frames = []
        for _ in range(n):
            frame = rng.integers(200, 3000, SHAPE)
            frame[0, 1 : 2 * on_ceiling : 2] = 4095
            frames.append(frame)
        return frames

    def test_pooling_finds_a_sparse_pile_up(self, rng):
        """Like the Dwarf Mini: 1-2 pixels per frame, a clear pile-up in total."""
        ceilings, warnings = pileup_ceilings(
            self.frames(rng, 10, 2), "RGGB", {"R": 9999, "G": 9999, "B": 9999}
        )
        assert ceilings["G"] == 4095
        assert ceilings["R"] == 9999
        assert any("G pile-up at 4095" in w for w in warnings)

    def test_one_pixel_is_not_a_pile_up(self, rng):
        frames = self.frames(rng, 1, 1)
        ceilings, warnings = pileup_ceilings(frames, "RGGB", self.fallback)
        assert ceilings == self.fallback
        assert warnings == []

    def test_pile_up_at_the_profile_value_is_quiet(self, rng):
        ceilings, warnings = pileup_ceilings(
            self.frames(rng, 10, 2), "RGGB", self.fallback
        )
        assert ceilings["G"] == 4095
        assert warnings == []


class TestCheckCalibrationHeaders:
    light: ClassVar[dict] = {
        "NAXIS1": 3856,
        "NAXIS2": 2180,
        "BAYERPAT": "GBRG",
        "CAMERA": "Origin678C-abc",
        "ISOSPEED": 100,
        "CCD-TEMP": 27.1,
        "IMAGETYP": "LIGHT",
    }

    def headers(self, **changes):
        dark = {**self.light, "IMAGETYP": "DARK", "CCD-TEMP": 28.5}
        flat = {**self.light, "IMAGETYP": "FLAT"}
        bias = {**self.light, "IMAGETYP": "BIAS"}
        for key, value in changes.items():
            name, keyword = key.split("__")
            {"dark": dark, "flat": flat, "bias": bias}[name][keyword] = value
        return dark, flat, bias

    def test_matching_set_has_no_warnings(self):
        assert check_calibration_headers(self.light, *self.headers()) == []

    @pytest.mark.parametrize(
        ("change", "match"),
        [
            ({"dark__NAXIS1": 3056}, "NAXIS1"),
            ({"flat__BAYERPAT": "BGGR"}, "BAYERPAT"),
            ({"bias__CAMERA": "Origin678C-other"}, "CAMERA"),
            ({"dark__IMAGETYP": "FLAT"}, "IMAGETYP"),
        ],
    )
    def test_loud_errors(self, change, match):
        with pytest.raises(CalibrationError, match=match):
            check_calibration_headers(self.light, *self.headers(**change))

    def test_iso_mismatch_is_a_quiet_warning(self):
        warnings = check_calibration_headers(
            self.light, *self.headers(dark__ISOSPEED=500, bias__ISOSPEED=500)
        )
        # The dark's ISO is reported by calibrate(), which scales it.
        assert warnings == [
            "bias is ISO 500, lights are ISO 100 (no correction needed)"
        ]

    def test_temperature_difference_warns(self):
        warnings = check_calibration_headers(
            self.light, *self.headers(**{"dark__CCD-TEMP": 35.0})
        )
        assert any("no temperature correction" in w for w in warnings)

    def test_old_firmware_headers_skip_missing_keywords(self):
        """Firmware 1.0.4194 has no BAYERPAT, CAMERA, ISOSPEED or IMAGETYP."""
        bare = {"NAXIS1": 3056, "NAXIS2": 2048}
        assert check_calibration_headers(bare, bare, bare, bare) == []
