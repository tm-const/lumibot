# Local development and demonstration

Use the existing Python environment and Node 22.12+ (tested 22.19.0). No system
software installation or broker/paid-data credentials are needed for the demo.

```sh
.venv/bin/python -m pip install -e './quant_lab[terminal]'
npm --prefix terminal ci
npm --prefix terminal run licenses
npm --prefix terminal run build
.venv/bin/python -m quant_lab.terminal --demo
```

Startup prompts without echo for a local access token of at least 32 characters.
Choose a random secret and use that same value in the browser login form. Do
not place it in URLs, command arguments or frontend files. Server environment
configuration may instead supply QUANT_TERMINAL_ADMIN_TOKEN. Open
`http://127.0.0.1:8765`. The server sets the existing dotenv-disabling switches
before importing the framework; no broker credential file is searched.

The default state directory is `.cache/quant-terminal`. Use a distinct directory
for actual historical research, e.g. `--state-dir .cache/quant-terminal-research`
without `--demo`. Directories are environment-bound; do not reuse a demo ledger
for observed research. Demo generation is explicit and labeled synthetic.

The demo includes an options fixture and an independent daily equity replay
for reporting. These are plumbing fixtures, not profitable-strategy evidence.
Choose the snapshot/dataset explicitly. Saved portfolio results identify their
own dataset, time and environment independently of the market explorer selection.

## Research workflow

1. Inspect Overview's named portfolio result and source assumptions.
2. Open Markets, search a loaded symbol and choose a completed-bar interval.
3. Inspect Options chain, filter contracts and compare quote/analytic timestamps.
4. Choose one implemented proposal builder and supply strikes, quantity and model assumptions.
5. Analyze terminal payoff and run a bounded theoretical scenario grid.
6. Save the research configuration; no order is created.
7. In Backtesting, load an experiment and inspect costs, risk limits and JSON rules.
8. Run the job and inspect its status, structured output and ledger.
9. Generate a QuantStats tear sheet when daily sample requirements are met.
10. Save, search, duplicate, archive or export permitted research in the library.

For hot frontend development, run the API with an explicit origin of
`http://127.0.0.1:5173` using QUANT_TERMINAL_ORIGIN, then run
`npm --prefix terminal run dev` in a second terminal. The Vite proxy sends API
requests to local port 8765. Public/production builds use one server/origin.

## Tests

```sh
PYTHON_DOTENV_DISABLED=1 LUMIBOT_DISABLE_DOTENV=1 LUMIBOT_CACHE_FOLDER=.cache/lumibot MPLCONFIGDIR=.matplotlib XDG_CACHE_HOME=.cache .venv/bin/python -m pytest -c quant_lab/pyproject.toml quant_lab/tests
.venv/bin/ruff check --config quant_lab/pyproject.toml quant_lab
npm --prefix terminal run typecheck
npm --prefix terminal run test
node terminal/scripts/run-e2e.mjs
```

The browser runner creates isolated synthetic state, an ephemeral server token
and a local server; it does not print the token. It uses an installed Chromium
browser, with optional PLAYWRIGHT_CHROMIUM_EXECUTABLE configuration, and never
opens the user's regular browser profile. Browser evidence stays under ignored
`artifacts/phase6/`. A network policy aborts nonlocal browser requests, and
research workers explicitly block network sockets.

## Troubleshooting

A 401 requires signing in again; a 403 may indicate Origin, CSRF, role or execution
restriction. Data unavailable/404 may mean scope or retention expiry. Undefined
statistics indicate sample/denominator requirements, not a transport failure.
Restarted running jobs become interrupted; an explicit new request is needed.
If a local browser is unavailable, install a compatible browser deliberately;
do not claim browser qualification from component tests alone.
