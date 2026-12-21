"""Start a restricted local research terminal; credentials stay in the server environment."""

import argparse
import getpass
import os
import sys
from pathlib import Path

from pydantic import SecretStr

from quant_lab.terminal.config import TerminalConfig, secret_value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--state-dir", type=Path, default=Path(".cache/quant-terminal"))
    parser.add_argument("--frontend-dir", type=Path, default=Path("terminal/dist"))
    parser.add_argument("--host", default="127.0.0.1", choices=("127.0.0.1", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    token = secret_value(os.environ, "QUANT_TERMINAL_ADMIN_TOKEN")
    if not token:
        if not sys.stdin.isatty():
            parser.error("An explicit server access credential or credential file is required")
        token = getpass.getpass("Local admin access token (at least 32 characters): ")
    # Existing upstream switches disable credential-file discovery before any framework import.
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    os.environ["LUMIBOT_DISABLE_DOTENV"] = "1"
    os.environ.setdefault("LUMIBOT_CACHE_FOLDER", str(args.state_dir / "framework-cache"))
    os.environ.setdefault("MPLCONFIGDIR", str(args.state_dir / "matplotlib"))
    os.environ.setdefault("XDG_CACHE_HOME", str(args.state_dir / "cache"))
    config = TerminalConfig.from_environment(
        os.environ,
        state_dir=args.state_dir,
        frontend_dir=args.frontend_dir,
        environment="demo" if args.demo else "research",
        admin_token=SecretStr(token),
        **(
            {"origin": f"http://127.0.0.1:{args.port}"}
            if "QUANT_TERMINAL_ORIGIN" not in os.environ
            else {}
        ),
    )
    import uvicorn

    from quant_lab.operations.locks import StateLease
    from quant_lab.terminal.api import create_app

    with StateLease(args.state_dir):
        uvicorn.run(
            create_app(config),
            host=args.host,
            port=args.port,
            proxy_headers=False,
            access_log=False,
            limit_concurrency=config.maximum_http_concurrency,
            backlog=config.maximum_http_concurrency,
            timeout_keep_alive=5,
        )


if __name__ == "__main__":
    main()
