"""Actual encrypted snapshot/isolated restore, tamper, expiry and operations tests."""

import io
import json
import sqlite3
import zipfile
from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from quant_lab.operations.backup import create_backup, expire_backups, restore_backup
from quant_lab.terminal.api import create_app
from quant_lab.terminal.storage import TerminalStore, utcnow
from quant_lab.tests.test_operations import TOKEN, config

pytest_plugins = ["quant_lab.tests.test_terminal"]


def test_encrypted_roundtrip_preserves_research_dataset_and_pauses_jobs(terminal, tmp_path):
    app, client = terminal
    store = app.state.store
    note = client.post(
        "/api/v1/research",
        json={
            "kind": "note",
            "title": "Recovery",
            "payload": {"body": "synthetic retained research"},
        },
    ).json()["data"]["id"]
    dataset = store.datasets({"user_id": "admin", "role": "admin"})[0]["id"]
    with store.connection() as db:
        db.execute(
            "INSERT INTO jobs(id,owner,operation,request,status,created_at) "
            "VALUES('interrupted-study','admin','features','{}','running',?)",
            (utcnow().isoformat(),),
        )
    key = Fernet.generate_key().decode()
    record = create_backup(store, key)
    archive = store.directory / "backups" / (record["id"] + ".fernet")
    assert b"synthetic retained research" not in archive.read_bytes()
    assert archive.stat().st_mode & 0o777 == 0o600
    target = tmp_path / "restored"
    restored = restore_backup(archive, target, key)
    assert restored["research_paused"] and not restored["execution_enabled"]
    recovered = TerminalStore(target)
    user = {"user_id": "admin", "role": "admin"}
    assert recovered.item(note, user)["payload"]["body"] == "synthetic retained research"
    assert recovered.dataset(dataset, user).dataset_id == dataset
    with recovered.connection() as db:
        assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
        assert db.execute(
            "SELECT value FROM operation_settings WHERE name='research_paused'"
        ).fetchone() == ("true",)
        assert db.execute("SELECT status FROM jobs WHERE id='interrupted-study'").fetchone() == (
            "interrupted",
        )
    with store.connection() as db:
        assert db.execute("SELECT status FROM jobs WHERE id='interrupted-study'").fetchone() == (
            "running",
        )
    with pytest.raises(ValueError, match="unused"):
        restore_backup(archive, target, key)
    with pytest.raises(ValueError, match="authentication"):
        restore_backup(archive, tmp_path / "wrong-key", Fernet.generate_key().decode())
    assert not (tmp_path / "wrong-key").exists()
    raw = bytearray(archive.read_bytes())
    raw[-20] ^= 1
    broken = tmp_path / "damaged.fernet"
    broken.write_bytes(raw)
    with pytest.raises(ValueError):
        restore_backup(broken, tmp_path / "tampered", key)
    with pytest.raises(ValueError, match="expired"):
        restore_backup(archive, tmp_path / "expired", key, now=utcnow() + timedelta(days=8))
    expire_backups(store, now=utcnow() + timedelta(days=8))
    assert not archive.exists()


def test_restore_refuses_authenticated_path_traversal_and_changed_checksum(tmp_path):
    store = TerminalStore(tmp_path / "state")
    key = Fernet.generate_key().decode()
    record = create_backup(store, key)
    source = store.directory / "backups" / (record["id"] + ".fernet")
    cipher = Fernet(key.encode())
    original = cipher.decrypt(source.read_bytes())
    for kind in ("traversal", "checksum"):
        buffer = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(original)) as source_zip:
            with zipfile.ZipFile(buffer, "w") as output:
                for name in source_zip.namelist():
                    content = source_zip.read(name)
                    if kind == "checksum" and name == "manifest.json":
                        manifest = json.loads(content)
                        manifest["files"]["terminal.sqlite3"]["sha256"] = "0" * 64
                        content = json.dumps(manifest).encode()
                    output.writestr(name, content)
                if kind == "traversal":
                    output.writestr("../escaped", "untrusted")
        bad = tmp_path / (kind + ".fernet")
        bad.write_bytes(cipher.encrypt(buffer.getvalue()))
        with pytest.raises(ValueError):
            restore_backup(bad, tmp_path / (kind + "-restored"), key)
    assert not (tmp_path / "escaped").exists()


def test_optional_financial_ledger_restore_preserves_fills_and_unknown_reservations(tmp_path):
    from quant_lab.execution.ledger import Ledger

    path = tmp_path / "synthetic-ledger.sqlite3"
    with Ledger(path, "synthetic_offline", "synthetic-account") as ledger:
        ledger.set_kill_switch(False, reason="Synthetic isolated recovery exercise")
        ledger.db.execute(
            "INSERT INTO orders(client_id,intent_hash,exposure_key,intent,status,risk,updated_at) "
            "VALUES('synthetic-order','hash','exposure','{}','working',?,?)",
            ('{"reserved_capital":200,"maximum_loss":100}', utcnow().isoformat()),
        )
        ledger.db.execute(
            "INSERT INTO fills VALUES('synthetic-fill','synthetic-order',?,?)",
            (utcnow().isoformat(), '{"cash_change":-50}'),
        )
    store = TerminalStore(tmp_path / "state")
    key = Fernet.generate_key().decode()
    record = create_backup(store, key, ledger=path)
    target = tmp_path / "recovered"
    restore_backup(store.directory / "backups" / (record["id"] + ".fernet"), target, key)
    with sqlite3.connect(target / "financial-ledger.sqlite3") as db:
        assert db.execute("SELECT value FROM metadata WHERE key='kill_switch'").fetchone() == (
            "true",
        )
        assert db.execute("SELECT status,risk FROM orders").fetchone() == (
            "unknown",
            '{"reserved_capital":200,"maximum_loss":100}',
        )
        assert db.execute("SELECT details FROM fills").fetchone() == ('{"cash_change":-50}',)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT status FROM orders").fetchone() == ("working",)


def test_ops_requires_admin_csrf_and_pause_survives_reopen(terminal):
    app, client = terminal
    assert client.get("/api/v1/ops/status").status_code == 200
    assert (
        client.post(
            "/api/v1/ops/research-pause", json={"paused": True}, headers={"X-CSRF-Token": "wrong"}
        ).status_code
        == 403
    )
    assert client.post("/api/v1/ops/research-pause", json={"paused": True}).status_code == 200
    store = TerminalStore(app.state.store.directory)
    with store.connection() as db:
        assert db.execute(
            "SELECT value FROM operation_settings WHERE name='research_paused'"
        ).fetchone() == ("true",)
    with TestClient(app) as anonymous:
        assert anonymous.get("/api/v1/ops/status").status_code == 401
        assert set(anonymous.get("/api/v1/system/ready").json()) == {"ready"}
        from quant_lab.tests.test_terminal import VIEWER

        anonymous.post(
            "/api/v1/auth/login", json={"token": VIEWER}, headers={"origin": "http://testserver"}
        )
        assert anonymous.get("/api/v1/ops/status").status_code == 403
    assert client.post("/api/v1/ops/backups").status_code == 409


def test_logs_redact_user_inputs_and_alerts_deduplicate(tmp_path):
    app = create_app(config(tmp_path, worker_enabled=False, origin="http://testserver"))
    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/login", json={"token": TOKEN}, headers={"origin": "http://testserver"}
        )
        client.get("/api/v1/system?synthetic-private-query=never-log-this")
        ops = app.state.operations
        ops.event("synthetic_failure")
        ops.event("synthetic_failure")
        with app.state.store.connection() as db:
            assert (
                db.execute(
                    "SELECT count(*) FROM ops_events WHERE code='synthetic_failure'"
                ).fetchone()[0]
                == 1
            )
    logs = (tmp_path / "logs" / "operations.jsonl").read_text()
    assert TOKEN not in logs and "never-log-this" not in logs and str(tmp_path) not in logs
    assert all("request_id" in json.loads(line) for line in logs.splitlines())


def test_backup_key_config_is_explicit_and_redacted(tmp_path):
    with pytest.raises(ValidationError):
        config(tmp_path, backup_interval_hours=24)
    key = Fernet.generate_key().decode()
    value = config(tmp_path, backup_key=SecretStr(key), backup_interval_hours=24)
    assert key not in repr(value) and key not in value.model_dump_json()
    with pytest.raises(ValidationError) as error:
        config(tmp_path, backup_key=SecretStr("synthetic-invalid-key"))
    assert "synthetic-invalid-key" not in str(error.value)


def test_scheduled_backup_dedup_and_isolated_verification_receipt(tmp_path):
    from quant_lab.operations.backup import verify_backup

    key = Fernet.generate_key().decode()
    app = create_app(
        config(
            tmp_path,
            worker_enabled=False,
            origin="http://testserver",
            backup_key=SecretStr(key),
            backup_interval_hours=24,
        )
    )
    ops = app.state.operations
    try:
        ops.maintenance()
        ops.next_maintenance = 0
        ops.maintenance()
        with app.state.store.connection() as db:
            rows = db.execute("SELECT id FROM backup_records").fetchall()
        assert len(rows) == 1
        result = verify_backup(app.state.store, rows[0][0], key)
        assert result["restored"] and result["research_paused"]
        with app.state.store.connection() as db:
            assert db.execute("SELECT state,verified_at FROM backup_records").fetchone() == (
                "restore_verified",
                result["verified_at"],
            )
    finally:
        ops.close()


def test_log_rotation_is_bounded_and_private(tmp_path):
    app = create_app(config(tmp_path, worker_enabled=False, log_maximum_mb=1))
    ops = app.state.operations
    try:
        for _ in range(6):
            ops.handler.doRollover()
        files = list((tmp_path / "logs").iterdir())
        assert len(files) == 4
        assert all(p.stat().st_mode & 0o777 == 0o600 for p in files)
    finally:
        ops.close()


def test_expired_report_html_is_denied_then_physically_removed_before_backup(tmp_path):
    store = TerminalStore(tmp_path / "state")
    user = {"user_id": "admin", "role": "admin"}
    marker = b"synthetic-report-content-with-source-retention"
    artifact = store.add_artifact("admin", marker, "text/html", "Synthetic report")
    now = utcnow()
    with store.connection() as db:
        db.execute(
            "INSERT INTO jobs(id,owner,operation,request,status,result,created_at) "
            "VALUES('report','admin','report','{}','succeeded',?,?)",
            (json.dumps({"artifact_id": artifact}), now.isoformat()),
        )
        db.execute(
            "INSERT INTO job_retention VALUES('report',?,NULL)",
            ((now - timedelta(seconds=1)).isoformat(),),
        )
    with pytest.raises(KeyError):
        store.artifact(artifact, user)
    key = Fernet.generate_key().decode()
    record = create_backup(store, key)
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM artifacts").fetchone()[0] == 0
    archive = store.directory / "backups" / (record["id"] + ".fernet")
    plain = Fernet(key.encode()).decrypt(archive.read_bytes())
    assert marker not in plain


def test_backup_refuses_legacy_job_payload_without_retention_authority(tmp_path):
    store = TerminalStore(tmp_path / "state")
    with store.connection() as db:
        db.execute(
            "INSERT INTO jobs(id,owner,operation,request,status,created_at) "
            "VALUES('legacy','admin','backtest',?,'succeeded',?)",
            ('{"dataset_id":"unqualified-legacy-source"}', utcnow().isoformat()),
        )
    with pytest.raises(ValueError, match="retention review"):
        create_backup(store, Fernet.generate_key().decode())
    assert not list((store.directory / "backups").glob("*.fernet"))
