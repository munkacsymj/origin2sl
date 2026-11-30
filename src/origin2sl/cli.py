"""Command-line interface for origin2sl."""

from pathlib import Path

import click

from origin2sl import __version__


@click.group()
@click.version_option(__version__, prog_name="origin2sl")
def main():
    """Convert Celestron Origin raw frames into AAVSO starlist files."""


@main.command()
@click.argument(
    "origin_root",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
)
@click.option(
    "-o",
    "--output",
    "output_root",
    required=True,
    type=click.Path(file_okay=False, path_type=Path),
    help="Folder to write the .star files into (mirrors ORIGIN_ROOT).",
)
def convert(origin_root, output_root):
    """Convert every new frame found under ORIGIN_ROOT."""
    raise click.ClickException("convert is not implemented yet")
