"""Tests for reading settings from environment variables."""
import pytest
from dotenv import dotenv_values

from checks.registry import PROJECT_FOLDER, from_env


@pytest.mark.parametrize("value, default, expected", [
    ("65", 50, 65),
    ("0.8", 0.75, 0.8),
    ("D:\\reports", "output", "D:\\reports"),
    ("", 50, 50),  # empty: use the default
    (None, 50, 50),  # missing: use the default
])
def test_value_gets_the_type_of_the_default(monkeypatch, value, default, expected):
    monkeypatch.delenv("SOME_SETTING", raising=False)
    if value is not None:
        monkeypatch.setenv("SOME_SETTING", value)
    result = from_env("SOME_SETTING", default)
    assert (result, type(result)) == (expected, type(expected))


def test_a_wrong_value_names_the_setting(monkeypatch):
    monkeypatch.setenv("SOME_SETTING", "abc")
    with pytest.raises(ValueError, match="SOME_SETTING"):
        from_env("SOME_SETTING", 50)


def test_every_setting_in_the_example_is_read():
    code = (PROJECT_FOLDER / "checks" / "registry.py").read_text(encoding="utf-8")
    for name in dotenv_values(PROJECT_FOLDER / ".env.example"):
        assert f'from_env("{name}"' in code
