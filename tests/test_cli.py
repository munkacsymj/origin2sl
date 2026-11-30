from click.testing import CliRunner

from origin2sl import __version__
from origin2sl.cli import main


def test_version():
    result = CliRunner().invoke(main, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_convert_requires_existing_root(tmp_path):
    missing = tmp_path / "no-such-folder"
    result = CliRunner().invoke(main, ["convert", str(missing), "-o", str(tmp_path)])
    assert result.exit_code != 0
    assert "does not exist" in result.output


def test_convert_not_implemented_yet(tmp_path):
    result = CliRunner().invoke(main, ["convert", str(tmp_path), "-o", str(tmp_path)])
    assert result.exit_code == 1
    assert "not implemented" in result.output
