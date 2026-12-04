# Origin Starlist Converter: the original description

> **Read this first.** This is the project's original brief, written by Mark before
> any work started (November 2026). It is kept for its background: what the project
> is for and where its pieces came from. Where it differs from `PLAN.md`, the plan
> wins. The main differences:
>
> - **No USB.** Images come off the Origin by FTP over Wi-Fi, copied with FileZilla
>   for now and read by origin2sl directly later (D8). The "Concept of Operations"
>   and "Input and Output" sections below describe USB; `PLAN.md` has the revised
>   version.
> - **No site pick-list yet.** Phase 1 is a command-line program (D2). The site comes
>   from the Origin's GPS, with the elevation from the settings file (D1). Choosing
>   from the observer's AAVSO sites waits for upload mode.
> - **Upload mode is Phase 3** (D7). Only save-only mode exists so far.
> - **The "local_conversion_record"** became the conversion record. Its purpose is to
>   prevent duplicate starlists: a light is converted at most once, ever (D11,
>   `docs/conversion-record.md`).
> - **Saturation.** image2sl's flat-based adjustment of `max_usable_adu_value` was
>   replaced by a different design, and it turned out not to need a change to bandaid
>   (`docs/calibration.md` section 3.5).
> - **bandaid changes** are made on a fork branch, offered to bandaid as pull requests
>   (D4).
> - **The files in a session folder** also include a bias file (`bias*.fits`), and
>   lights are numbered from `Light0001` (`docs/calibration.md` section 1).
>
> Personal details have been removed, and a few typing slips fixed. Otherwise the
> text is as written. Words such as *dark*, *flat* and *starlist* are explained in
> `docs/glossary.md`.

## Overview

This is a new project, resulting in a software product called `origin2sl`. This product converts telescope images from a Celestron Origin telescope into a JSON representation that lists all of the stars found in the image. One image file results in one "starlist" file. The following functions are performed in the product:

- The image file is "calibrated" using calibration dark and flat files to create a calibrated version of the original image file.

- The calibrated image file is converted into a starlist file using the "bandaid" tool available at https://github.com/mwcraig/bandaid, which becomes an integral element of `origin2sl`.

This program shall have two different modes in which it can run, named "upload mode" and "save only mode". In "save only mode" the program saves the resulting `.star` files on the local computer. In "upload mode" the program performs an online upload to a server at `aavso.org` to transfer the `.star` file for further processing in addition to saving the file on the local computer. Initially, only the "save only mode" will be supported, with "upload mode" designated as a future enhancement. There is a companion document that describes "upload mode", named `Starlist Push Utility Connecting to the Pipeline.md` (not in this repository; `PLAN.md`'s Phase 3 section summarizes it).

## Concept of Operations

After a night of observing with their Celestron Origin, the observer brings it into the house and connects it to their laptop computer. After verifying that the USB connection is seen by the laptop, the observer starts up the `origin2sl` program. It discovers the telescope as well as the record it made of what had been uploaded to the AAVSO after the last observing session. After finding images that it hasn't seen before, `origin2sl` pops up a message asking the observer to choose which observing site was used (from a pick-list that is populated with observing sites already loaded into the AAVSO website). Once that has been entered, `origin2sl` begins converting images into starlists, storing them onto the local computer. If the computer is interrupted, then it will finish converting images the next time it is run while the telescope is connected to the laptop.

## Input and Output

This product (`origin2sl`) is started by a person after a Celestron Origin telescope has been connected by USB to a computer. The product runs in the computer hosting the USB connection, and starts by using the USB link to browse the Origin's filesystem.

Each time this program runs, it will build or update a data file kept locally on the host computer that contains a record of all the image files previously converted, called the "local_conversion_record". This data file is used only by this program; the format of the data file is known only to this program.

As this program browses the Origin's filesystem, it compares the set of image files and directories found to the record kept in the local_conversion_record against the set of image files and directories in the Origin. As it finds new directories and images, it begins the conversion process, recording the results of the conversion into the local_conversion_record.

Newly-created starlist files are put into a directory structure on the local computer that is to mimic the structure of the Origin's directory structure, except that the directories hold `.star` files instead of `.fits` images.

## Sample Image Directory

There will be two developers working on this capability: Mark and a second developer. The second developer has an Origin telescope and can connect to it directly. Mark does not. On Mark's computer is a small directory tree that has been copied from an Origin (the sample tree, `V426_Ophi_Aug29_ISO_100`).

## Operating Environment

This tool is initially targeted for use by just one person, running a Windows PC environment. Mark, though, is running a Linux (Ubuntu) environment. As a future extension, we want to leave the option of running `origin2sl` on other computers as well -- extension to MacOS, Windows, and Ubuntu is desirable.

## Git Repo

This work will be performed in a new public git repository named `origin2sl` located in Mark's github account.

## Existing Software Reuse

There are two existing software sources that should be used in the creation of this product: image2sl and bandaid.

### Image2sl

The `image2sl` software is part of the AAVSO STWG pipeline development code (not in this repository). This is provided as an example of image calibration by darks and flats. Of particular importance is the adjustment to `max_usable_adu_value` as a result of flatfield correction -- it is important that this adjustment appears in the `origin2sl` product. Other than this, where `image2sl` and `bandaid` overlap, the algorithms of `bandaid` are to be used instead of what is in `image2sl`.

The front end of `image2sl` includes fetching images using the Google Drive API. This is not needed in `origin2sl`.

Reuse from `image2sl` will be by copying code from it into the `origin2sl` product -- no backward conversion of the original `image2sl` product using any of the `origin2sl` code is ever anticipated.

### Bandaid

The `bandaid` software is located at https://github.com/mwcraig/bandaid. `bandaid` was originally written for the Seestar S50, with the intent that it would someday be extended to other telescope types, including the Celestron Origin. The `origin2sl` product will be its first extension to the Origin.

In a perfect world, `origin2sl` will include a pure external reference to an unmodified `bandaid`. No changes to `bandaid` itself would be needed. I doubt that this will be possible; instead I expect that some changes to `bandaid` will be prudent. This should be pursued using github to create a local branch to `bandaid` that can be the source of a pull request to formally bring those changes into the `bandaid` project.

Some metadata changes are probably needed:

- The Origin's observation time embedded in the image's FITS header is in the local timezone, not UTC. This requires `origin2sl` (and possibly `bandaid`) to be aware of the local timezone. It is okay to make that a human-entered parameter.

- The color-specific `max_usable_adu_value` is unique to those smart telescopes that provide uncalibrated raw images -- this will be new to `bandaid`.

Reportedly, `bandaid` can be configured either as a Python program or as a web assembly program. Either approach can be used with `origin2sl`, although importing it as a Python module is probably preferable.

### Reuse Summary Table

| Function                                                     | Source   | Notes |
| ------------------------------------------------------------ | -------- | ----- |
| Selection of dark & flat files                               | New      |       |
| Image calibration by subtracting dark and scaling with flats | image2sl |       |
| Adjustment of `max_usable_adu_value` due to flat scaling     | image2sl |       |
| Rough star detection and plate-solve                         | bandaid  |       |
| Gaia-driven aperture photometry (with Bayer masking)         | bandaid  |       |
| Culling of "bad" stars                                       | bandaid  |       |
| Creating & writing resulting starlist                        | bandaid  |       |
| Traversal of file tree to find image files                   | New      |       |
| Collection and correction of image metadata                  | multiple |       |
| Star centroiding                                             | bandaid  |       |

## Dark and Flat Calibration

Within each image directory on the Origin, it is believed that the following files will be found:

- **FinalStackedMaster.tiff** -- A stacked image that is *not* in FITS format

- **Lightnnnn.fits** -- image files ("nnnn" varies from "0000" to "9999")

- **darknnnn.fits** -- dark files (typically only one is present)

- **darknnnn.json** -- an information file describing the dark file

- **flat.fits** -- a flat image file (only one is present)

- **info.json** -- an information file describing the stacked image that is also found in the directory, but some of its information holds for *all* of the raw image files as well.

For the time being, we will treat as an error any directory that doesn't contain exactly one `darknnnn.fits` file and one `flat.fits` file. The error should be loud and fatal, so that the development team can properly explore the situation.

Assuming that one dark and one flat file are present, these should be used to perform the dark and flat calibration. There may be metadata present in `info.json` that will be extracted for use by `bandaid` in creating the final starlist.
