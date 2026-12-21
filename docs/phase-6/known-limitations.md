# Readiness and feature matrix

Phase 6 is a functioning local research terminal with outstanding qualification;
it is not a verified brokerage execution console. Phase 7 is being audited and
extended independently. No live trading or external order submission is enabled.

| Feature | Reuse / status | Limitation |
|---|---|---|
| Pricing/Greeks/payoff | Reused Phase 3; extended API/UI | European estimates; explicit assumptions; ten proposal builders |
| Chain/scanner/ranking | Reused Phases 2/5; extended | Loaded retained data only; no automatic paid feed; ranking has independent risk gate |
| Volatility | Extended observed-point charts | No fitted/interpolated surface; sparse IV history may leave rank/percentile null |
| Backtests | Reused Phase 5 and pinned LumiBot | Explicit costs, data availability and fill assumptions; not live efficacy |
| Walk-forward/Monte Carlo | Reused Phase 5; extended UI/jobs | Maintained demonstration model; conditional bootstrap percentiles; no retained path fans |
| Reports | QuantStats Lumi adapter | Thirty aligned daily returns spanning thirty days; separate QS 252-period labels |
| Portfolio/risk | Reused Phases 4/5; extended UI | Saved replay accounts only; no actual broker monitoring; undefined beta/correlation remain unavailable |
| Workspace/jobs | New bounded single-host persistence | Role-scoped identity, one research worker; no distributed queue or SSO |
| Markets/technical | Existing regimes plus pandas indicators | Loaded equities/options only; no guaranteed predictive levels; limited drawing tools |
| Macro | Blocked | No qualified release/vintage provider; no fabricated values |
| AI research | Blocked capability disclosure | No configured provider/cost/tool policy; no inference; Phase 8 deferred |
| Docker | Candidate only | Compose validated; image finalization/setup fix and runtime unverified; daemon unavailable on rebuild |
| Security advisories | Incomplete | No completed external advisory scan; pip check is dependency consistency only |
| Performance | Partially measured | Actual local browser timing; large-chain, RSS, cache-hit and concurrent workload benchmarks pending |
| Broader UI features | Deferred | PDF infrastructure, comprehensive drawing tools, fitted surfaces, full optimization heatmaps, some cross-asset comparisons |

Raw data retention is operator-authorized under the relevant vendor license;
software access does not grant redistribution. Logical deletion is not forensic
disk erasure. Include backups in retention policy. App state and browser evidence
stay ignored. Do not claim all requested Phase 6 capabilities are complete from
the existence of navigation routes.
