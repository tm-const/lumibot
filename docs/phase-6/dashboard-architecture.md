# Quant research terminal architecture

The application is an extension; LumiBot core, README and upstream release are
unchanged. React handles presentation and interactive chart controls. FastAPI
adapts existing typed services; financial computations never move to JavaScript.

```mermaid
flowchart LR
    Browser[React research terminal] -->|Same-origin session and CSRF| API[FastAPI v1 gateway]
    API --> Auth[Sessions, roles, ownership, audit]
    API --> Services[Existing pricing, scanner, regimes, portfolio and risk]
    API --> Queue[Durable bounded research jobs]
    Queue --> Worker[Isolated process; network blocked]
    Worker --> Replay[Phase 5 replay and LumiBot lifecycle]
    Worker --> Reporting[QuantStats Lumi reporting]
    API --> SQLite[SQLite workspace, jobs and artifact metadata]
    API --> DuckDB[Existing MarketStore and HistoricalCache]
    Reporting --> Artifacts[Owner-checked sandboxed reports]
```

Authentication uses HttpOnly same-site sessions and explicit server-side role
checks. The local directory is bound to one demo/research environment; changing
server access tokens invalidates previous sessions. The frontend caches only
per-session query results in memory. Theme/preferences are separate from auth.

Dataset IDs identify normalized immutable retained snapshots. A selected as-of
cutoff resolves data corrections through the existing history service. Charts
consume source observations or backend indicator series; missing values remain
null. Table filtering/sorting/pagination happen server-side with bounded response
sizes. Plotly's strict renderer is lazy-loaded; page bundles are separate.

## Directory ownership

```text
terminal/
  src/                    strict typed client, layout, reusable components, pages
  tests/                  component and real-browser workflow tests
  scripts/                test server runner and dependency notices
  public/                 third-party notices
  package-lock.json       exact selected frontend dependencies and integrity
quant_lab/terminal/
  config.py               immutable server-only configuration
  api.py, schemas.py      versioned authenticated research contracts
  security.py             session/origin/CSRF/roles/rate controls
  storage.py              SQLite ownership and existing DuckDB adapter
  services.py             quantitative display adapters and explicit demo fixture
  reporting.py            named QuantStats daily conventions and HTML isolation
  jobs.py                 fixed research operations and isolated workers
  __main__.py             explicit local CLI startup
```

The baseline worker operations are backtest, report, Monte Carlo, walk-forward
and ranking. They accept typed JSON, never executable Python, paths or URLs.
A single host worker avoids sharing a writable DuckDB among processes. The
server loads authorized retained data before spawning a bounded process. No
worker can contact a broker or other network service.

## Presentation routes

`/overview`, `/markets`, `/options`, `/volatility`, `/builder`, `/scanner`,
`/regimes`, `/backtests`, `/portfolio`, `/risk`, `/ai`, `/library`, `/providers`,
`/system`, `/settings`. Macro data prerequisites are disclosed within Markets.
The AI route describes actual qualification gaps rather than fabricated output.

No application route provides order submission, execution-environment changes
or risk-limit overrides. A pricing/scenario request is a research calculation;
a score or dry-run assessment does not authorize trading.
