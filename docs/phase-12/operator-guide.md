# Candidate installation, startup and operation

The supported tested target is Python 3.12.16 on macOS ARM64 and the native Linux
ARM64 container. Preserve the upstream SHA and exact dependency records. No
broker or model credentials are necessary for offline demo/testing.

From a reviewed source checkout, with a compatible Python already installed:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-quant.lock.txt
npm --prefix terminal ci
npm --prefix terminal run licenses
npm --prefix terminal run build
.venv/bin/python -m quant_lab.terminal --demo --state-dir .cache/quant-terminal-demo
```

The macOS lock is platform-specific. Linux ARM64 uses
`terminal/requirements-linux-arm64.lock.txt` through the reviewed Dockerfile;
other platforms require independent qualification. Version freezes do not assert
hash-verified artifact supply. A research wheel alone does not bundle the React
build; the source installation/container includes the separately built frontend.

Open **http://127.0.0.1:8765**, enter the server access token and use the labeled
synthetic datasets. In an interactive shell the CLI prompts privately; noninteractive
startup requires `QUANT_TERMINAL_ADMIN_TOKEN` or its mutually exclusive `_FILE`
variant. Tokens must be distinct 32–512-character values. Do not put real values
in command-line arguments, tracked files, screenshots, URLs or this documentation.
Optional researcher/viewer tokens provide role-scoped ownership, not enterprise
identity. Sign out and rotate through your secret manager if compromised.

For observed retained research, omit `--demo` and select a different state folder.
The application does not automatically download data. Import only authorized
history with explicit retention; missing data/analytics stay missing. Alpaca
stock requests explicitly use IEX and options indicative. Indicative is not NBBO.
Databento remains optional/unconnected; do not trigger paid use to fill gaps.
Provider selection requires its explicit documented server credential variables.

Docker, after installing/authorizing Docker separately:

```sh
export QUANT_TERMINAL_ADMIN_TOKEN_FILE='<your-private-runtime-secret-file>'
docker compose --env-file /dev/null -f terminal/compose.yaml config --quiet
docker compose --env-file /dev/null -f terminal/compose.yaml up --build research
# Separate observed-research instance on loopback 8767:
docker compose --env-file /dev/null -f terminal/compose.yaml --profile research up --build advanced
```

Do not start both unnecessarily. No active AI/paper service is added. Keep private
state volumes and do not use `down -v` on operator data. Stop the selected app
normally, preserve failed state and follow the Phase 10 isolated recovery runbook.
The native container is non-root, read-only outside private state/tmp, two CPU/
2 GiB bounded, and publishes only loopback. Its bridge is not an API egress sandbox;
fixed research children have their own denied network contract.

Execution settings remain `TRADING_MODE=paper`, `ALPACA_IS_PAPER=true`,
`ENABLE_LIVE_TRADING=false`, with `ENABLE_PAPER_ORDER_SUBMISSION=false` and
`DRY_RUN=true`. The terminal rejects contradictory or submission-enabling flags.
The only external execution root contemplated is
`https://paper-api.alpaca.markets/v2`; all broker submission remains disabled.
No UI toggle, research score, restored state or AI answer grants execution.
Actual account/acceptance orders require separate authorization and missing
Phase 7 lifecycle prerequisites; no order smoke test has been performed here.

Use existing native authentication if enabling future qualified AI research:

```sh
.venv/bin/python -m lumibot.components.agents.chatgpt_auth login
```

This is an operator step, not a profile created by this assessment. No token
belongs in application notes or model prompts. The existing eval preflight
currently returns the login-required/no-fallback error. After authentication,
run the existing subscription-only deterministic preflight and bounded scoped
then required full evals under AGENTS.md/HOW_TO_WRITE_EVALS.md before editing or
qualifying native prompts/runtime. Current manual evidence contracts do not
become evaluated AI agents merely because login succeeds. Paid API fallback is
forbidden; do not infer that this coding session authenticates LumiBot.

The existing theme is unchanged. Its central CSS variables live in
`terminal/src/style.css` (`:root` and light-theme overrides); the current code
uses the same React components and theme toggle. No third-party dashboard theme
was copied in this phase, and the repository does not substantiate a claim that
these tokens are an untouched upstream theme. Preserve the existing palette,
frontend license notices and root LumiBot README.

System health exposes operational administration to administrators only, including
persistent research admission pause, bounded snapshots and isolated restore
verification. Supply `QUANT_TERMINAL_BACKUP_KEY` or `_FILE` privately for backups;
it is independent of login credentials. Scheduling defaults off and requires
an explicit key/interval and running worker. All limits/origin/cookie/logging/
backup variables are listed in `docs/phase-10/configuration.md` and
`docsrc/environment_variables.rst`.

Run the exact scoped checks mandated by AGENTS.md, not credentialed upstream
broker/paid integration suites:

```sh
PYTHON_DOTENV_DISABLED=1 LUMIBOT_DISABLE_DOTENV=1 LUMIBOT_CACHE_FOLDER=.cache/lumibot .venv/bin/python -m pytest -c quant_lab/pyproject.toml quant_lab/tests
.venv/bin/ruff check --config quant_lab/pyproject.toml quant_lab
.venv/bin/ruff format --check --config quant_lab/pyproject.toml quant_lab
.venv/bin/python -m pip check
npm --prefix terminal test
npm --prefix terminal run build
node terminal/scripts/run-e2e.mjs
```

For 503/readiness failures inspect private disk/DB/worker status and sanitized
request IDs; never reset state to clear an unknown order. Timeouts do not undo
already committed synchronous work: reconcile and reuse idempotency keys before
retrying. Unsupported schema/expired backups fail closed. Match image/source/
locks/state on upgrades, verify a compatible isolated backup first and preserve
prior state. Hosted CI, external deployment and publication require owner approval
and remaining security gates; this guide does not authorize them.
