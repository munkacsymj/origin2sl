"""Photometry with bandaid: turning a calibrated light into a ``.star`` file.

`BandaidProcessor` is the frame processor `origin2sl.runner.convert_tree`
calls for each calibrated light. For each light it:

1. assembles the frame's user metadata (`origin2sl.metadata.frame_metadata`)
   and adds the frame's calibrated saturation ceiling as
   ``largest_usable_adu_value`` (``docs/calibration.md`` 3.5), which replaces
   the Origin profile's fixed 50000 in the ``.star`` file;
2. prepares a bandaid batch for the light's session folder, once per folder:
   the Gaia catalog for the field, the Bayer masks, and the time zone. This
   needs a network connection;
3. photometers the calibrated pixels in memory (no calibrated FITS file is
   written) and returns the ``.star`` file's text, in the same format as
   bandaid's own writer.

The centroiding model's weights are downloaded the first time bandaid runs on
a computer, and cached after that.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from origin2sl.metadata import describe_site, frame_metadata
from origin2sl.runner import FrameSkippedError, FrameUnusableError

if TYPE_CHECKING:
    from origin2sl.config import UserConfig
    from origin2sl.runner import FrameJob

logger = logging.getLogger(__name__)

#: bandaid's instrument profile for the Origin (from the origin2sl fork).
INSTRUMENT = "Origin"

#: How many of a folder's frames may fail to prepare photometry (a cloudy
#: frame, say) before the rest of the folder is given up for this run.
PREP_ATTEMPTS = 5

_NETWORK_HINT = (
    "couldn't download the Gaia star catalog or the centroiding model "
    "(is this computer online?)"
)


class PhotometryError(FrameSkippedError):
    """bandaid couldn't photometer a frame; it is tried again next run."""


class UnusableFrameError(PhotometryError, FrameUnusableError):
    """The light itself can't give a starlist; recorded, never tried again."""


def unusable_error_types() -> tuple[type[BaseException], ...]:
    """Return the bandaid errors that mean the light itself is unusable.

    Too few stars, no star image to measure, no plate solution, no star left
    after the quality cuts: what clouds, wind or a slew do to a frame. Errors
    that may go away (a header bandaid doesn't understand yet, an ambiguous
    clock-change hour, an invalid starlist) are not among them, so those
    lights are tried again by a later, fixed version.
    """
    from bandaid.exceptions import (
        CentroidPlaneError,
        DegenerateBayerChannelError,
        NoUsableStarsError,
        PSFFitError,
        TooFewStarsError,
        WCSSolveError,
    )

    return (
        TooFewStarsError,
        PSFFitError,
        WCSSolveError,
        NoUsableStarsError,
        CentroidPlaneError,
        DegenerateBayerChannelError,
    )


def starlist_text(by_filter: dict) -> str:
    """Return a frame's ``.star`` text, as bandaid's own writer makes it.

    Each filter's table is cut to the stars that pass bandaid's quality checks;
    a filter with none left is dropped, with a warning.

    Parameters
    ----------
    by_filter : dict of str to astropy.table.Table
        bandaid's photometry tables for the frame, one per filter.

    Returns
    -------
    str
        The ``StarListSet`` JSON document.

    Raises
    ------
    UnusableFrameError
        If no filter has a usable star.
    """
    from aavso_starlist_schema import SCHEMA_VERSION, StarListSet
    from bandaid.photometry import eloy_to_starlist
    from bandaid.writers import usable_filters

    usable = usable_filters(by_filter)
    if not usable:
        msg = "no stars survived photometry filtering in any filter"
        raise UnusableFrameError(msg)
    dropped = [name for name in by_filter if name not in usable]
    if dropped:
        logger.info("filters with no usable stars, left out: %s", ", ".join(dropped))
    star_lists = [
        eloy_to_starlist(
            table, table.meta["full_image_meta"], min_snr=table.meta.get("min_snr")
        )
        for name, table in by_filter.items()
        if name in usable
    ]
    # The schema (1.0.0 on) requires each document to state its version.
    star_list_set = StarListSet(schema_version=SCHEMA_VERSION, star_lists=star_lists)
    return star_list_set.model_dump_json(indent=2) + "\n"


class BandaidProcessor:
    """Photometers calibrated lights with bandaid.

    Parameters
    ----------
    config : UserConfig
        The user's settings (observer code, elevation, fallbacks).
    weights : str or Path or None
        A centroiding-model weights file. None downloads bandaid's default
        weights the first time, then uses the cached copy.
    cnn : object or None
        A ready-made centroider, for tests. None builds bandaid's ``Ballet``
        from `weights`, when the first frame needs it.
    photometry_config : bandaid.PhotometryConfig or None
        bandaid's settings. None uses its defaults with the Origin profile.
    """

    def __init__(
        self,
        config: UserConfig,
        *,
        weights: str | Path | None = None,
        cnn: Any = None,
        photometry_config: Any = None,
    ) -> None:
        self.config = config
        self.weights = weights
        self._cnn = cnn
        self._photometry_config = photometry_config
        self._folder: object = None
        self._prep: Any = None
        self._prep_failures = 0
        self._prep_error: str | None = None
        self._warned: set[str] = set()

    @property
    def cnn(self) -> Any:
        """The centroider, built when first needed."""
        if self._cnn is None:
            from bandaid.ballet import Ballet

            self._cnn = Ballet(model_file=str(self.weights) if self.weights else None)
        return self._cnn

    @property
    def photometry_config(self) -> Any:
        """The bandaid settings, with the Origin instrument profile."""
        if self._photometry_config is None:
            from bandaid.config import PhotometryConfig
            from bandaid.instruments import load_instrument

            self._photometry_config = PhotometryConfig(
                instrument=load_instrument(INSTRUMENT)
            )
        return self._photometry_config

    def _prep_for(self, job: FrameJob, frame: Any, values: dict, label: str) -> Any:
        """Return the folder's bandaid batch, preparing it on its first frame.

        If preparing fails on one frame (too few stars on a cloudy frame, say),
        the folder's next frame tries again, up to `PREP_ATTEMPTS` frames. If
        the Gaia catalog can't be fetched (no network), the rest of the folder
        fails at once rather than asking again for every frame.
        """
        if self._folder != job.folder.path:
            self._folder, self._prep, self._warned = job.folder.path, None, set()
            self._prep_failures, self._prep_error = 0, None
        if self._prep is not None:
            return self._prep
        if self._prep_error is not None:
            raise PhotometryError(self._prep_error)

        from bandaid.exceptions import BandaidError, GaiaQueryError
        from bandaid.scripts import prepare_batch

        try:
            self._prep = prepare_batch(
                [label],
                cnn=self.cnn,
                config=self.photometry_config,
                frame=frame,
                user_specific_metadata=values,
            )
        except (GaiaQueryError, OSError) as error:
            self._prep_error = f"{_NETWORK_HINT}: {error}"
            raise PhotometryError(self._prep_error) from error
        except BandaidError as error:
            if isinstance(error.__cause__, GaiaQueryError | OSError):
                self._prep_error = f"{_NETWORK_HINT}: {error.__cause__}"
                raise PhotometryError(self._prep_error) from error
            self._prep_failures += 1
            cause = error.__cause__
            cause = f": {getattr(cause, 'reason', None) or cause}" if cause else ""
            message = f"couldn't prepare photometry from this frame: {error}{cause}"
            if self._prep_failures >= PREP_ATTEMPTS:
                self._prep_error = (
                    f"couldn't prepare photometry from any of {PREP_ATTEMPTS} "
                    f"frames; the last said: {error}{cause}"
                )
            if isinstance(error.__cause__, unusable_error_types()):
                raise UnusableFrameError(message) from error
            raise PhotometryError(message) from error
        logger.info("%s: photometry prepared from %s", job.folder.path, job.light.name)
        return self._prep

    def __call__(self, job: FrameJob) -> str:
        """Photometer one calibrated light and return its ``.star`` text.

        Parameters
        ----------
        job : FrameJob
            The calibrated light.

        Returns
        -------
        str
            The ``.star`` file's text.

        Raises
        ------
        origin2sl.metadata.MetadataError
            If the frame's metadata can't be completed.
        UnusableFrameError
            If the light itself is unusable (too few stars, no plate
            solution, ...).
        PhotometryError
            If bandaid skips the frame for another reason, such as no network.
        """
        from bandaid.photometry import LoadedFrame
        from bandaid.scripts import process_frame

        metadata = frame_metadata(job.header, job.session, self.config)
        values = {
            **metadata.values,
            "largest_usable_adu_value": int(job.frame.ceiling),
        }
        label = str(job.folder.path / job.light.name)
        frame = LoadedFrame(data=job.frame.data, header=job.header)
        prep = self._prep_for(job, frame, values, label)
        for text in metadata.warnings:
            if text not in self._warned:
                self._warned.add(text)
                logger.warning("%s: %s", job.folder.path, text)
        site = describe_site(job.header, metadata)
        if site not in self._warned:  # once per folder, and when it changes
            self._warned.add(site)
            logger.info("%s: site %s", job.folder.path, site, extra={"site": site})

        result = process_frame(
            label, prep, user_specific_metadata=values, frame=frame, label=label
        )
        if not result.ok:
            reason = getattr(result.error, "reason", None) or result.error
            message = f"{result.reason_type}: {reason}"
            if isinstance(result.error, unusable_error_types()):
                raise UnusableFrameError(message)
            raise PhotometryError(message)
        return starlist_text(result.by_filter)
