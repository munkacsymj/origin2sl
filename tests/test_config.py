import tomllib
from pathlib import Path

import pytest

from origin2sl.config import (
    CONFIG_ENV,
    CONFIG_TEMPLATE,
    DEFAULT_ELEVATION_M,
    ConfigError,
    UserConfig,
    default_config_path,
    load_config,
    resolve_config_path,
    write_config_template,
)


@pytest.fixture(autouse=True)
def no_config_env(monkeypatch, tmp_path):
    # Never read the developer's own settings.
    monkeypatch.delenv(CONFIG_ENV, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))


def settings(tmp_path, text):
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")
    return path


class TestLoadConfig:
    def test_full_file(self, tmp_path):
        path = settings(
            tmp_path,
            """
            observer = "xyz"
            elevation_m = 312
            time_zone = "America/New_York"
            latitude = 42.5
            longitude = -73.25
            record = "~/records/origin.sqlite"
            """,
        )
        config = load_config(path)
        assert config.observer == "XYZ"  # capitalized
        assert config.elevation_m == 312.0
        assert config.time_zone == "America/New_York"
        assert (config.latitude, config.longitude) == (42.5, -73.25)
        assert config.record == Path("~/records/origin.sqlite").expanduser()
        assert config.source == path

    def test_defaults_without_a_file(self):
        config = load_config()
        assert config == UserConfig()
        assert config.elevation_m == DEFAULT_ELEVATION_M == 1.0
        assert config.describe_source() == "the settings file"

    def test_a_named_file_must_exist(self, tmp_path):
        with pytest.raises(ConfigError, match="not found"):
            load_config(tmp_path / "missing.toml")

    def test_environment_file_must_exist(self, tmp_path, monkeypatch):
        monkeypatch.setenv(CONFIG_ENV, str(tmp_path / "missing.toml"))
        with pytest.raises(ConfigError, match="not found"):
            load_config()

    def test_time_zone_in_hours(self, tmp_path):
        config = load_config(settings(tmp_path, "time_zone = -5"))
        assert config.time_zone == -5.0

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("observer = ", "not a valid settings file"),
            ("obsever = 'XYZ'", "unknown setting obsever"),
            ("observer = 42", "observer must be text"),
            ("observer = 'not a code'", "doesn't look like an AAVSO observer code"),
            ("elevation_m = 'high'", "elevation_m must be a number"),
            ("elevation_m = true", "elevation_m must be a number"),
            ("latitude = 91\nlongitude = 0", "latitude must be between"),
            ("latitude = 42", "both latitude and longitude"),
            ("time_zone = 'Mars/Olympus'", "not a known zone"),
            ("time_zone = 20", "zone name or hours"),
            ("record = ''", "record must be a file path"),
        ],
    )
    def test_bad_settings_name_file_and_key(self, tmp_path, text, message):
        path = settings(tmp_path, text)
        with pytest.raises(ConfigError, match=message) as error:
            load_config(path)
        assert str(path) in str(error.value)


class TestConfigPath:
    def test_explicit_beats_environment(self, tmp_path, monkeypatch):
        monkeypatch.setenv(CONFIG_ENV, str(tmp_path / "env.toml"))
        assert resolve_config_path(tmp_path / "mine.toml") == tmp_path / "mine.toml"
        assert resolve_config_path() == tmp_path / "env.toml"

    def test_default_on_linux(self, tmp_path, monkeypatch):
        monkeypatch.setattr("sys.platform", "linux")
        assert default_config_path() == tmp_path / "xdg" / "origin2sl" / "config.toml"

    def test_default_on_windows(self, tmp_path, monkeypatch):
        monkeypatch.setattr("sys.platform", "win32")
        assert (
            default_config_path() == tmp_path / "appdata" / "origin2sl" / "config.toml"
        )

    def test_default_file_is_read(self, tmp_path, monkeypatch):
        monkeypatch.setattr("sys.platform", "linux")
        path = default_config_path()
        path.parent.mkdir(parents=True)
        path.write_text('observer = "ABC"')
        assert load_config().observer == "ABC"


class TestTemplate:
    def test_template_is_valid_and_loads(self, tmp_path):
        path = write_config_template(tmp_path / "new" / "config.toml", "MMX")
        config = load_config(path)
        assert config.observer == "MMX"
        assert config.elevation_m == 1.0
        assert config.time_zone is None
        # Every commented-out example is itself a valid setting.
        examples = "\n".join(
            line.removeprefix("# ")
            for line in CONFIG_TEMPLATE.splitlines()
            if line.startswith("# ") and " = " in line
        )
        assert set(tomllib.loads(examples)) == {
            "time_zone",
            "latitude",
            "longitude",
            "record",
        }

    def test_never_overwrites(self, tmp_path):
        path = settings(tmp_path, 'observer = "OLD"')
        with pytest.raises(FileExistsError):
            write_config_template(path)
        assert load_config(path).observer == "OLD"
