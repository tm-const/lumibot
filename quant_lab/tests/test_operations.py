"""Offline infrastructure and startup regressions; no external account or model calls."""

import sqlite3

import pytest
from pydantic import SecretStr, ValidationError

from quant_lab.terminal.config import TerminalConfig, secret_value
from quant_lab.terminal.storage import TerminalStore

TOKEN = "synthetic-operations-admin-token-for-tests"


def config(tmp_path, **kwargs):
    return TerminalConfig(state_dir=tmp_path, admin_token=SecretStr(TOKEN), **kwargs)


@pytest.mark.parametrize(
    "origin",
    [
        "http://user:password@localhost",
        "http://localhost?x=1",
        "http://localhost#fragment",
        "http://localhost:bad",
        "http://localhost/route",
        " http://localhost",
        "http://localhost\\evil",
    ],
)
def test_startup_rejects_non_origin_addresses_without_echoing_input(tmp_path, origin):
    with pytest.raises(ValidationError) as error:
        config(tmp_path, origin=origin)
    assert origin not in str(error.value)


def test_origin_normalization_and_strict_environment_controls(tmp_path):
    value = TerminalConfig.from_environment(
        {
            "QUANT_TERMINAL_ADMIN_TOKEN": TOKEN,
            "QUANT_TERMINAL_ORIGIN": "http://LOCALHOST:80/",
            "QUANT_TERMINAL_WORKER_ENABLED": "false",
        },
        state_dir=tmp_path,
    )
    assert value.origin == "http://localhost" and value.worker_enabled is False
    with pytest.raises(ValueError, match="SECURE_COOKIE"):
        TerminalConfig.from_environment(
            {"QUANT_TERMINAL_ADMIN_TOKEN": TOKEN, "QUANT_TERMINAL_SECURE_COOKIE": "typo"},
            state_dir=tmp_path,
        )
    with pytest.raises(ValueError, match="paper"):
        TerminalConfig.from_environment(
            {"QUANT_TERMINAL_ADMIN_TOKEN": TOKEN, "ENABLE_LIVE_TRADING": "true"}, state_dir=tmp_path
        )
    with pytest.raises(ValueError, match="submission"):
        TerminalConfig.from_environment(
            {
                "QUANT_TERMINAL_ADMIN_TOKEN": TOKEN,
                "OPERATING_MODE": "paper_execution",
                "ENABLE_PAPER_ORDER_SUBMISSION": "true",
                "DRY_RUN": "false",
            },
            state_dir=tmp_path,
        )


def test_unknown_schema_is_not_modified_on_startup(tmp_path):
    path = tmp_path / "terminal.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE schema_version(version INTEGER PRIMARY KEY)")
        db.execute("INSERT INTO schema_version VALUES(999)")
    with pytest.raises(ValueError, match="Unsupported"):
        TerminalStore(tmp_path)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT version FROM schema_version").fetchall() == [(999,)]
        assert db.execute("SELECT name FROM sqlite_master WHERE name='datasets'").fetchone() is None


def test_private_state_permissions_and_symlink_denial(tmp_path):
    state = tmp_path / "state"
    state.mkdir(mode=0o755)
    store = TerminalStore(state)
    assert state.stat().st_mode & 0o777 == 0o700
    assert store.path.stat().st_mode & 0o777 == 0o600
    alias = tmp_path / "alias"
    alias.symlink_to(state, target_is_directory=True)
    with pytest.raises(ValueError, match="symbolic"):
        TerminalStore(alias)


def test_explicit_secret_files_have_no_env_fallback_and_do_not_echo_paths(tmp_path):
    path = tmp_path / "mounted-secret"
    path.write_text(TOKEN + "\n")
    key = "QUANT_TERMINAL_ADMIN_TOKEN"
    assert secret_value({key + "_FILE": str(path)}, key) == TOKEN
    with pytest.raises(ValueError, match="Configure only"):
        secret_value({key: TOKEN, key + "_FILE": str(path)}, key)
    alias = tmp_path / "alias"
    alias.symlink_to(path)
    with pytest.raises(ValueError) as error:
        secret_value({key + "_FILE": str(alias)}, key)
    assert str(alias) not in str(error.value) and TOKEN not in str(error.value)
    with pytest.raises(ValueError):
        secret_value({key + "_FILE": str(tmp_path)}, key)


def test_filelock_existing_auth_api_remains_compatible(tmp_path):
    from filelock import FileLock, Timeout

    path = str(tmp_path / "synthetic-auth.lock")
    with FileLock(path, mode=0o600, timeout=1):
        with pytest.raises(Timeout):
            FileLock(path, mode=0o600, timeout=0).acquire()
    with FileLock(path, mode=0o600, timeout=1):
        pass
