"""Qualify one disposable private container; never inspect or stop operator workloads."""

import argparse
import http.cookiejar
import json
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from uuid import uuid4


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docker", default="docker")
    parser.add_argument("--image", default="quant-platform:phase10-local")
    parser.add_argument("--output", type=Path, default=Path("artifacts/phase10/container.json"))
    args = parser.parse_args()
    docker = shutil.which(args.docker)
    if not docker:
        raise SystemExit("Docker CLI unavailable")

    def command(*values):
        result = subprocess.run([docker, *values], capture_output=True, text=True, timeout=120)
        if result.returncode:
            raise RuntimeError("Owned container qualification command failed: " + values[0])
        return (result.stdout + (result.stderr if values[0] == "logs" else "")).strip()

    context = command("context", "show")
    host = json.loads(command("context", "inspect", context))[0]["Endpoints"]["docker"]["Host"]
    if not host.startswith(("unix://", "npipe://")):
        raise SystemExit("Only a local Docker daemon is permitted")
    # An explicit DOCKER_HOST cannot redirect this check to a remote daemon.
    import os

    if os.environ.get("DOCKER_HOST") and not os.environ["DOCKER_HOST"].startswith(
        ("unix://", "npipe://")
    ):
        raise SystemExit("Remote Docker endpoints are not permitted")
    nonce = uuid4().hex[:12]
    container, volume, network = (
        "quant-phase10-" + role + "-" + nonce for role in ("app", "state", "net")
    )
    made_container = made_volume = made_network = False
    with socket.socket() as binding:
        binding.bind(("127.0.0.1", 0))
        port = binding.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    jar = http.cookiejar.CookieJar()
    client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    csrf = ""

    def request(path, body=None, *, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            origin + "/api/v1" + path,
            data=data,
            headers={
                "Content-Type": "application/json",
                "Origin": origin,
                "X-CSRF-Token": csrf,
                **(headers or {}),
            },
        )
        try:
            with client.open(req, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def wait_for(function, seconds=90):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                value = function()
                if value:
                    return value
            except (OSError, urllib.error.URLError):
                pass
            time.sleep(0.2)
        raise RuntimeError("Owned container qualification timed out")

    report = {"image": args.image, "synthetic_only": True, "external_deployment": False}
    try:
        command("volume", "create", volume)
        made_volume = True
        command("network", "create", network)
        made_network = True
        with tempfile.TemporaryDirectory(prefix="quant-container-") as private:
            from cryptography.fernet import Fernet

            secret = Path(private) / "access"
            backup_secret = Path(private) / "backup"
            backup_secret.write_bytes(Fernet.generate_key())
            backup_secret.chmod(0o644)
            value = secrets.token_urlsafe(32)
            secret.write_text(value)
            # Parent directory is private; mount grants this fixture only to our container UID.
            secret.chmod(0o644)
            started = time.perf_counter()
            command(
                "run",
                "-d",
                "--name",
                container,
                "--network",
                network,
                "--publish",
                f"127.0.0.1:{port}:8765",
                "--read-only",
                "--init",
                "--tmpfs",
                "/tmp:rw,nosuid,size=256m",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges:true",
                "--memory",
                "2g",
                "--cpus",
                "2",
                "--pids-limit",
                "128",
                "--mount",
                f"type=volume,src={volume},dst=/state",
                "--mount",
                f"type=bind,src={secret},dst=/run/secrets/access,readonly",
                "--mount",
                f"type=bind,src={backup_secret},dst=/run/secrets/backup,readonly",
                "--env",
                "QUANT_TERMINAL_ADMIN_TOKEN_FILE=/run/secrets/access",
                "--env",
                "QUANT_TERMINAL_BACKUP_KEY_FILE=/run/secrets/backup",
                "--env",
                "QUANT_TERMINAL_ORIGIN=" + origin,
                args.image,
            )
            made_container = True

            def healthy():
                state = json.loads(command("inspect", "--format", "{{json .State}}", container))
                if state["Status"] in {"exited", "dead"}:
                    raise RuntimeError("Owned container exited during startup")
                return request("/system/health")[0] == 200

            wait_for(healthy)
            report["startup_seconds"] = time.perf_counter() - started
            code, login = request("/auth/login", {"token": value})
            if code != 200:
                raise RuntimeError("Synthetic container sign-in failed")
            csrf = login["data"]["csrf"]
            code, datasets = request("/market/datasets")
            if code != 200 or not datasets["data"]:
                raise RuntimeError("Synthetic history unavailable")
            baseline = {d["id"] for d in datasets["data"]}
            job = {
                "operation": "monte_carlo",
                "observations": [0.01, -0.02, 0.03, 0.005],
                "config": {
                    "seed": 42,
                    "simulations": 100,
                    "horizon": 10,
                    "block_size": 2,
                    "starting_capital": 10000,
                    "capital_floor": 9000,
                },
            }
            code, result = request("/jobs", job, headers={"Idempotency-Key": "container-complete"})
            if code != 202:
                raise RuntimeError("Synthetic research submission failed")
            key = result["data"]["id"]

            def finished_job():
                row = request("/jobs/" + key)[1]["data"]
                return row if row["status"] not in {"queued", "running"} else None

            completed = wait_for(finished_job)
            if completed["status"] != "succeeded":
                raise RuntimeError("Synthetic research worker failed")
            if request("/system/ready")[0] != 200:
                raise RuntimeError("Container readiness failed")
            if request("/ops/research-pause", {"paused": True})[0] != 200:
                raise RuntimeError("Persistent research pause failed")
            before_backup = time.perf_counter()
            code, snapshot = request("/ops/backups", {})
            if code != 201:
                raise RuntimeError("Container encrypted snapshot failed")
            report["backup_seconds"] = time.perf_counter() - before_backup
            before_restore = time.perf_counter()
            code, verified = request("/ops/backups/" + snapshot["data"]["id"] + "/verify", {})
            if code != 200 or not verified["data"]["research_paused"]:
                raise RuntimeError("Container isolated restore verification failed")
            report["isolated_restore_seconds"] = time.perf_counter() - before_restore
            command("restart", container)
            wait_for(lambda: request("/system/health")[0] == 200)
            if {d["id"] for d in request("/market/datasets")[1]["data"]} != baseline:
                raise RuntimeError("Container restart changed retained history")
            if request("/jobs/" + key)[1]["data"]["status"] != "succeeded":
                raise RuntimeError("Container restart lost a completed result")
            if not request("/ops/status")[1]["data"]["research_paused"]:
                raise RuntimeError("Container restart lost administrative pause")
            if request("/ops/research-pause", {"paused": False})[0] != 200:
                raise RuntimeError("Explicit research resume failed")
            if request("/execution/orders", {})[0] != 403:
                raise RuntimeError("Execution boundary did not deny submission")
            _, active = request("/jobs", job, headers={"Idempotency-Key": "container-interrupted"})
            active_id = active["data"]["id"]
            wait_for(lambda: request("/jobs/" + active_id)[1]["data"]["status"] == "running")
            command("kill", "--signal", "KILL", container)
            command("start", container)
            wait_for(lambda: request("/system/health")[0] == 200)
            interrupted = request("/jobs/" + active_id)[1]["data"]
            if interrupted["status"] != "interrupted" or interrupted["result"] is not None:
                raise RuntimeError("Interrupted research was not recovered safely")
            metadata = command(
                "exec",
                container,
                "python",
                "-c",
                "import json,os,platform; from importlib.metadata import distributions; "
                "print(json.dumps({'uid':os.getuid(),'architecture':platform.machine(),"
                "'packages':{d.metadata['Name'].lower().replace('_','-'):d.version "
                "for d in distributions()}}))",
            )
            report.update(json.loads(metadata))
            report.update(
                health=True,
                synthetic_data=True,
                research_job=True,
                persistent_restart=True,
                forced_shutdown_recovery=True,
                execution_denied=True,
                operational_readiness=True,
                encrypted_backup_isolated_restore=True,
                persistent_research_pause=True,
                private_bridge_loopback_publish=True,
                cleanup_owned_resources=True,
            )
    except Exception:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        if made_container:
            args.output.with_suffix(".startup.log").write_text(command("logs", container))
            args.output.with_suffix(".state.json").write_text(
                command("inspect", "--format", "{{json .State}}", container)
            )
        raise
    finally:
        if made_container:
            command("rm", "-f", container)
        if made_volume:
            command("volume", "rm", volume)
        if made_network:
            command("network", "rm", network)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "packages"}, indent=2))


if __name__ == "__main__":
    main()
