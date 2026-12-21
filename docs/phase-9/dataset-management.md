# Dataset management and availability

Reuse `HistoricalDataset`, historical views and the existing DuckDB cache. IDs
hash complete immutable snapshots, including source, licensing, code version,
instrument definitions, observations and their revisions. An observation's event
time and knowledge/availability time remain separate. Historical features query
each decision-time view; today's corrected history cannot repair an earlier
model input silently. Training labels are retrospective and separately timestamped.

| Input | Supported evidence / limitation |
|---|---|
| Equity/ETF prices and bar volume | Supplied completed raw XNYS USD daily/minute history |
| Option contracts, quotes, observed IV, Greeks | Existing dated history; fresh supplied analytics only |
| OI and liquidity | Measurement dates required; latest trade size is not volume |
| Splits/dividends | Recorded by existing history; raw feature/label windows crossing actions rejected |
| Membership/delistings | PIT membership when supplied; missing outcomes are not zero returns |
| Rates | Existing dated rate observations; broad macro factor pipeline is unavailable |
| Macro releases/revisions, fundamentals | No qualified numeric publication/vintage dataset |
| Futures, commodities, FX, multicurrency | No new historical adapters or conversion assumptions |

Fixed universes are explicitly survivorship-sensitive. ETF proxies do not prove
futures/spot/FX exposure equivalence. No borrowed prices, adjusted total-return
series, delisting proceeds, option chains or missing volatility are invented.
Calendar continuity rejects missing sessions and unfinished/misaligned bars.

Local persistence requires licensed retention. New dataset-derived jobs, model
artifacts and their workspace results inherit expiry; supplied numerical studies
require their own retention. Protected exports/UI duplication are disabled.
Expiry removes stored result/request payloads and review notes through the
existing maintenance owner, while preserving minimal holdout-exposure metadata.
Backups and physical storage erasure remain operator responsibilities.

See [features and labels](datasets-features-labels.md),
[model registry](model-registry.md), and the authoritative
[historical replay runbook](../quant_platform/PHASE_5.md).
