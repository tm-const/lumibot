"""Start a restricted local research terminal; credentials stay in the server environment."""

import argparse
import getpass
import os
from pathlib import Path

from pydantic import SecretStr

from quant_lab.terminal.config import TerminalConfig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--state-dir", type=Path, default=Path(".cache/quant-terminal"))
    parser.add_argument("--frontend-dir", type=Path, default=Path("terminal/dist"))
    parser.add_argument("--host", default="127.0.0.1", choices=("127.0.0.1", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    token = os.environ.get("QUANT_TERMINAL_ADMIN_TOKEN")
    if not token:
        token = getpass.getpass("Local admin access token (at least 32 characters): ")
    # Existing upstream switches disable credential-file discovery before any framework import.
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    os.environ["LUMIBOT_DISABLE_DOTENV"] = "1"
    os.environ.setdefault("LUMIBOT_CACHE_FOLDER", str(args.state_dir / "framework-cache"))
    os.environ.setdefault("MPLCONFIGDIR", str(args.state_dir / "matplotlib"))
    os.environ.setdefault("XDG_CACHE_HOME", str(args.state_dir / "cache"))
    config = TerminalConfig(
        state_dir=args.state_dir,
        frontend_dir=args.frontend_dir,
        environment="demo" if args.demo else "research",
        admin_token=SecretStr(token),
        researcher_token=SecretStr(os.environ["QUANT_TERMINAL_RESEARCHER_TOKEN"])
        if os.environ.get("QUANT_TERMINAL_RESEARCHER_TOKEN")
        else None,
        viewer_token=SecretStr(os.environ["QUANT_TERMINAL_VIEWER_TOKEN"])
        if os.environ.get("QUANT_TERMINAL_VIEWER_TOKEN")
        else None,
        origin=os.environ.get("QUANT_TERMINAL_ORIGIN", f"http://127.0.0.1:{args.port}"),
        cookie_secure=os.environ.get("QUANT_TERMINAL_SECURE_COOKIE", "false").lower() == "true",
    )
    import uvicorn

    from quant_lab.terminal.api import create_app

    uvicorn.run(
        create_app(config), host=args.host, port=args.port, proxy_headers=False, access_log=False
    )


if __name__ == "__main__":
    main()
