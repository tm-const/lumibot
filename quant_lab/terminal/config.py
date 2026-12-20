"""Server-only immutable configuration; never load dotenv or expose credential values."""

from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator

from quant_lab.data.models import Record


class TerminalConfig(Record):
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

    @model_validator(mode="after")
    def security(self):
        tokens = [
            s.get_secret_value()
            for s in (self.admin_token, self.researcher_token, self.viewer_token)
            if s
        ]
        if any(len(t) < 32 for t in tokens) or len(tokens) != len(set(tokens)):
            raise ValueError("Distinct server access tokens of at least 32 characters are required")
        url = urlsplit(self.origin)
        if url.scheme not in {"http", "https"} or not url.hostname or url.path not in {"", "/"}:
            raise ValueError("Explicit HTTP(S) origin required")
        if url.hostname not in {"127.0.0.1", "localhost", "::1", "testserver"} and (
            url.scheme != "https" or not self.cookie_secure
        ):
            raise ValueError("Nonlocal access requires HTTPS and secure cookies")
        return self
