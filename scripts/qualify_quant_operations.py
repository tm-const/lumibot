"""Bounded offline operational smoke/soak in disposable state; no provider calls."""

import argparse
import json
import secrets
import socket
import statistics
import tempfile
import time
from pathlib import Path

import psutil
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr

from quant_lab.terminal.api import create_app
from quant_lab.terminal.config import TerminalConfig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seconds", type=int, default=60, choices=range(5, 3601), metavar="5..3600"
    )
    parser.add_argument("--output", type=Path, default=Path("artifacts/phase10/operations.json"))
    args = parser.parse_args()
    network_attempts = 0

    def blocked(*args, **kwargs):
        nonlocal network_attempts
        network_attempts += 1
        raise RuntimeError("External network is forbidden in offline qualification")

    socket.socket.connect = blocked
    socket.create_connection = blocked
    report = {
        "synthetic_only": True,
        "in_process_http": True,
        "execution_enabled": False,
        "requested_soak_seconds": args.seconds,
    }
    with tempfile.TemporaryDirectory(prefix="quant-ops-") as temp:
        started = time.perf_counter()
        token = secrets.token_urlsafe(32)
        app = create_app(
            TerminalConfig(
                state_dir=Path(temp),
                environment="demo",
                origin="http://testserver",
                admin_token=SecretStr(token),
                backup_key=SecretStr(Fernet.generate_key().decode()),
            )
        )
        with TestClient(app) as client:
            report["factory_and_lifespan_seconds"] = time.perf_counter() - started
            reply = client.post(
                "/api/v1/auth/login", json={"token": token}, headers={"origin": "http://testserver"}
            )
            if reply.status_code != 200:
                raise RuntimeError("Offline sign-in failed")
            client.headers.update(
                {"origin": "http://testserver", "x-csrf-token": reply.json()["data"]["csrf"]}
            )
            begin = time.perf_counter()
            backup = client.post("/api/v1/ops/backups")
            if backup.status_code != 201:
                raise RuntimeError("Offline snapshot failed")
            report["backup_seconds"] = time.perf_counter() - begin
            begin = time.perf_counter()
            restored = client.post("/api/v1/ops/backups/" + backup.json()["data"]["id"] + "/verify")
            if restored.status_code != 200 or not restored.json()["data"]["research_paused"]:
                raise RuntimeError("Offline isolated restore failed")
            report["isolated_restore_verify_seconds"] = time.perf_counter() - begin
            samples, rss = [], []
            process = psutil.Process()
            start_soak = time.monotonic()
            iterations = 0
            while time.monotonic() - start_soak < args.seconds:
                before = time.perf_counter()
                reply = client.get("/api/v1/ops/status")
                samples.append((time.perf_counter() - before) * 1000)
                if reply.status_code != 200 or not reply.json()["data"]["readiness"]["ready"]:
                    raise RuntimeError("Operational readiness degraded during offline soak")
                if iterations % 5 == 0 and client.get("/api/v1/market/datasets").status_code != 200:
                    raise RuntimeError("Retained history became unavailable")
                rss.append(process.memory_info().rss)
                iterations += 1
                time.sleep(min(1, max(0, args.seconds - (time.monotonic() - start_soak))))
            report.update(
                elapsed_soak_seconds=time.monotonic() - start_soak,
                successful_status_requests=iterations,
                status_latency_ms={
                    "median": statistics.median(samples),
                    "maximum": max(samples),
                    "p95": sorted(samples)[min(len(samples) - 1, int(len(samples) * 0.95))],
                },
                process_rss_bytes={"first": rss[0], "last": rss[-1], "peak_sampled": max(rss)},
                database_integrity=client.get("/api/v1/ops/status").json()["data"]["database"][
                    "integrity"
                ],
                external_network_attempts=network_attempts,
            )
            if client.post("/api/v1/execution/paper", json={}).status_code != 403:
                raise RuntimeError("Execution boundary failed")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
