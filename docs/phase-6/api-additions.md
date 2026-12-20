# API additions

POST /api/v1/options/{dataset_id}/compare accepts an underlying, aware as_of,
one to six distinct symbols, explicit decimal risk_free_rate/dividend_yield and
optional explicit volatility. Per-share European model residuals include model
inputs, timestamps and quality; they are not executable prices or arbitrage proof.
Chain filters include expiration_start/end and min_premium/max_premium.

GET /api/v1/system/demo-templates is authenticated and demo-only. Ranking jobs
require positive retention_hours <=168 for their embedded quotes; exports are
blocked and request/result/workspace content expires. Access checks apply even
before the normal worker's 30-second logical purge. Backup/forensic erasure remains
operator responsibility. Existing ownership, CSRF, origin and no-execution controls
apply. Controlled replay endpoints are documented in ../phase-7/market-replay.md.
