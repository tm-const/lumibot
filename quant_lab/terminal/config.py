"""Server-only immutable configuration; never load dotenv or expose credential values."""

import os
import stat
from collections.abc import Mapping
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import ConfigDict, Field, SecretStr, field_validator, model_validator

from quant_lab.data.models import Record


class TerminalConfig(Record):
    model_config = ConfigDict(hide_input_in_errors=True)
    state_dir: Path
    frontend_dir: Path = Path("terminal/dist")
    environment: Literal["demo", "research"] = "research"
    origin: str = "http://127.0.0.1:8765"
    admin_token: SecretStr = Field(exclude=True, repr=False)
    researcher_token: SecretStr | None = Field(default=None, exclude=True, repr=False)
    viewer_token: SecretStr | None = Field(default=None, exclude=True, repr=False)
    cookie_secure: bool = False
    session_seconds: int = Field(default=7200, ge=60, le=86400)
    requests_per_minute: int = Field(default=180, ge=10, le=10000)
    maximum_body_bytes: int = Field(default=4_000_000, ge=1000, le=20_000_000)
    job_timeout_seconds: int = Field(default=120, ge=5, le=1200)
    maximum_queued_jobs: int = Field(default=8, ge=1, le=32)
    worker_enabled: bool = True
    request_timeout_seconds: float = Field(default=30, ge=1, le=300)
    maximum_http_concurrency: int = Field(default=32, ge=4, le=128)
    log_maximum_mb: int = Field(default=5, ge=1, le=20)
    audit_retention_days: int = Field(default=30, ge=1, le=365)
    minimum_free_disk_mb: int = Field(default=256, ge=16, le=100000)
    memory_alert_mb: int = Field(default=1536, ge=64, le=100000)
    backup_key: SecretStr | None = Field(default=None, exclude=True, repr=False)
    backup_interval_hours: int = Field(default=0, ge=0, le=168)
    backup_retention_hours: int = Field(default=24, ge=1, le=168)
    backup_maximum_mb: int = Field(default=64, ge=8, le=256)

    @field_validator("backup_key")
    @classmethod
    def valid_backup_key(cls, value):
        if value is not None:
            from cryptography.fernet import Fernet

            try:
                Fernet(value.get_secret_value().encode())
            except (ValueError, TypeError):
                raise ValueError("A valid independent Fernet backup key is required") from None
        return value

    @field_validator("origin")
    @classmethod
    def canonical_origin(cls, value):
        try:
            url = urlsplit(value)
            port = url.port
        except ValueError:
            raise ValueError("Explicit valid HTTP(S) origin required") from None
        if (
            any(c.isspace() for c in value)
            or url.scheme not in {"http", "https"}
            or not url.hostname
            or url.path not in {"", "/"}
            or url.username is not None
            or url.password is not None
            or url.query
            or url.fragment
            or "\\" in value
        ):
            raise ValueError("Origin must contain only HTTP(S) scheme, host and optional port")
        host = f"[{url.hostname}]" if ":" in url.hostname else url.hostname
        suffix = f":{port}" if port and port != {"http": 80, "https": 443}[url.scheme] else ""
        return f"{url.scheme}://{host}{suffix}"

    @model_validator(mode="after")
    def security(self):
        if self.backup_interval_hours and self.backup_key is None:
            raise ValueError("Scheduled backups require an explicit backup key")
        tokens = [
            s.get_secret_value()
            for s in (self.admin_token, self.researcher_token, self.viewer_token)
            if s
        ]
        if any(not 32 <= len(t) <= 512 for t in tokens) or len(tokens) != len(set(tokens)):
            raise ValueError("Distinct server access tokens of 32–512 characters are required")
        url = urlsplit(self.origin)
        if url.scheme not in {"http", "https"} or not url.hostname or url.path not in {"", "/"}:
            raise ValueError("Explicit HTTP(S) origin required")
        if url.hostname not in {"127.0.0.1", "localhost", "::1", "testserver"} and (
            url.scheme != "https" or not self.cookie_secure
        ):
            raise ValueError("Nonlocal access requires HTTPS and secure cookies")
        return self

    @classmethod
    def from_environment(cls, values: Mapping[str, str], **explicit):
        """No dotenv discovery; reject contradictory execution controls before startup."""
        from quant_lab.config.settings import Settings

        controls = Settings.load(environ=values)
        if controls.enable_paper_order_submission:
            raise ValueError("External order submission is not available in this research terminal")
        fields = {
            "origin": ("ORIGIN", str),
            "cookie_secure": ("SECURE_COOKIE", _boolean),
            "worker_enabled": ("WORKER_ENABLED", _boolean),
            "session_seconds": ("SESSION_SECONDS", int),
            "requests_per_minute": ("REQUESTS_PER_MINUTE", int),
            "maximum_body_bytes": ("MAXIMUM_BODY_BYTES", int),
            "job_timeout_seconds": ("JOB_TIMEOUT_SECONDS", int),
            "maximum_queued_jobs": ("MAXIMUM_QUEUED_JOBS", int),
            "request_timeout_seconds": ("REQUEST_TIMEOUT_SECONDS", float),
            "maximum_http_concurrency": ("MAXIMUM_HTTP_CONCURRENCY", int),
            "log_maximum_mb": ("LOG_MAXIMUM_MB", int),
            "audit_retention_days": ("AUDIT_RETENTION_DAYS", int),
            "minimum_free_disk_mb": ("MINIMUM_FREE_DISK_MB", int),
            "memory_alert_mb": ("MEMORY_ALERT_MB", int),
            "backup_interval_hours": ("BACKUP_INTERVAL_HOURS", int),
            "backup_retention_hours": ("BACKUP_RETENTION_HOURS", int),
            "backup_maximum_mb": ("BACKUP_MAXIMUM_MB", int),
        }
        config = {}
        for field, (name, parse) in fields.items():
            key = "QUANT_TERMINAL_" + name
            if key in values:
                try:
                    config[field] = parse(values[key])
                except ValueError:
                    raise ValueError(f"Invalid {key}") from None
        for role in ("admin", "researcher", "viewer"):
            key = f"QUANT_TERMINAL_{role.upper()}_TOKEN"
            value = secret_value(values, key)
            if value is not None:
                config[role + "_token"] = SecretStr(value)
        backup_key = secret_value(values, "QUANT_TERMINAL_BACKUP_KEY")
        if backup_key is not None:
            config["backup_key"] = SecretStr(backup_key)
        config.update(explicit)
        return cls(**config)


def _boolean(value):
    if value.strip().lower() not in {"true", "false"}:
        raise ValueError("Explicit true/false required")
    return value.strip().lower() == "true"


def secret_value(values: Mapping[str, str], key: str):
    """Explicit environment or mounted file, never implicit search or path-bearing errors."""
    value, source = values.get(key), values.get(key + "_FILE")
    if value is not None and source is not None:
        raise ValueError(f"Configure only {key} or its file variant")
    if source is None:
        return value
    descriptor = None
    try:
        descriptor = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > 2048:
            raise ValueError("Invalid credential file")
        return os.read(descriptor, 2049).decode("utf-8").rstrip("\r\n")
    except (OSError, UnicodeError, ValueError):
        raise ValueError("Configured credential file is unavailable or invalid") from None
    finally:
        if descriptor is not None:
            os.close(descriptor)
