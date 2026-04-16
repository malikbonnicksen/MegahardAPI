import os
from pathlib import Path

from run_server import load_dotenv_if_present


def test_load_dotenv_if_present_sets_missing_values(tmp_path, monkeypatch):
    env_path = tmp_path / ".env"
    env_path.write_text("A=1\nB=two\n# comment\n\n")

    monkeypatch.delenv("A", raising=False)
    monkeypatch.delenv("B", raising=False)

    load_dotenv_if_present(str(env_path))
    assert os.environ["A"] == "1"
    assert os.environ["B"] == "two"


def test_load_dotenv_if_present_does_not_override_existing_env(tmp_path, monkeypatch):
    env_path = tmp_path / ".env"
    env_path.write_text("A=file-value\n")

    monkeypatch.setenv("A", "existing-value")
    load_dotenv_if_present(str(env_path))
    assert os.environ["A"] == "existing-value"


def test_load_dotenv_if_present_ignores_missing_file(tmp_path):
    missing_path = tmp_path / "missing.env"
    load_dotenv_if_present(str(missing_path))
