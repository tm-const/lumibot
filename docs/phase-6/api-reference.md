# Versioned research API

Base `/api/v1`. All endpoints except health and login require a local session.
Successful responses wrap `data`, UTC/provenance metadata, request ID, server
research/demo environment, USD and explicit Greek units. Errors use redacted
`error.code/message/fields` and request ID; submitted token values are never echoed.
Authenticated machine-readable OpenAPI is `/system/openapi`.

| Routes | Purpose |
| --- | --- |
| POST auth/login; GET auth/session; POST auth/logout | Server token exchange for HttpOnly session; role/CSRF discovery and revocation |
| GET system/health, system, system/providers | Health, queue/worker/capability status, provider connection disclosures |
| GET/POST market/datasets; GET market/{id} | Dataset catalog, admin validated licensed import with explicit retention |
| GET market/{id}/symbols, /bars | Bounded search/pagination and as-of OHLCV/indicators |
| GET options/{id} | Filtered/sorted/paginated dated chain observations, nulls and source/quality |
| POST pricing, pricing/scenarios | Existing BSM/scaled Greeks, bounded explicit-assumption research scenarios |
| GET strategies; POST strategies/build | Draft registry and actual qualified proposal builders |
| GET scanner/{id}; POST regimes | Existing scanner rejection map and as-of regime service |
| POST risk/assess | Existing independent risk assessment, simulation/dry-run only |
| GET/POST research; GET research/{id} | Owner-scoped searchable notes/configs/results/watchlists |
| POST research/{id}/archive; GET research/{id}/export | Archive and licensed JSON/CSV report export |
| GET portfolio/{id} | Existing backtest accounting/metrics/Greeks/exposures, environment labeled |
| GET reports/{id}/metrics; GET reports/artifacts/{id} | Named QuantStats daily metrics and sandboxed owner-checked HTML |
| POST jobs or backtests; GET jobs, jobs/{id}; POST jobs/{id}/cancel | Typed bounded durable research jobs and safe cancellation |
| execution/* | Always rejected; no broker transport or order interface |

Writes require an exact allowed Origin, session CSRF header and researcher/admin
role. Dataset imports require admin. Workspace/job/artifact reads check ownership;
admin can inspect the shared local workspace. Viewer sessions can read permitted
resources and log themselves out. No provider credential is part of an HTTP model.

Job requests are a discriminated union: backtest, Monte Carlo, walk-forward,
ranking and reporting. Backtests reference authorized retained dataset IDs and
existing Phase 5 Experiment JSON, never a file path or Python program. Reports
reference completed owned backtest job IDs. Idempotency-Key must be 8–80 safe
characters; reuse with changed inputs returns 409. No automatic retries after
server restart; interrupted runs require an explicit new request.

Options support source timestamps, last trade null when absent, bid/ask/midpoint,
IV/Greeks, OI/volume dates, intrinsic/midpoint extrinsic, multiplier, DTE and
quality. A midpoint is not a fill. Scalar pricing/scenario requests require
explicit rate, dividend, volatility, observation and expiry assumptions. Existing
same-expiry construction is not generalized to misleading cross-expiry payoff.

Exact model schemas are authoritative. Authentication failures return 401,
authorization/origin/CSRF/execution restrictions 403, unavailable ownership scope
404, validation 422, resource-body limit 413 and rate/queue limits 429. Arbitrary
URLs, commands, strategy imports and unrestricted broker access are not accepted.
