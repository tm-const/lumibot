# Quant Platform 1.0.0rc1 — unpublished review candidate

**Stable v1.0.0 certification: NO-GO.** This build is restricted to documented
private offline research and simulation. It is not the complete paper-trading/AI
platform requested across the roadmap. Missing prerequisites and open security
clearance prevent stable certification. No release/tag was published or pushed.

The custom Python distribution is `quant-platform-lab==1.0.0rc1`; frontend metadata
is `1.0.0-rc.1`, and the local image is `quant-platform:1.0.0-rc.1`.
LumiBot remains 4.6.132 at its recorded upstream SHA. API/system version reporting
now reads the installed custom distribution instead of a stale hardcoded value.

Delivered: existing IEX/indicative provider contracts, European pricing/IV/Greeks,
draft options proposals, PIT replay, shared portfolio/risk/local package simulation,
MC/WF, classical ML/statistics/allocation, manual research evidence and the existing
authenticated responsive terminal. Phase 10 adds tested migrations/worker ownership,
bounded schedules/metrics/logging, private containers and encrypted isolated restore.
Phase 11 fixes DST pricing/PIT/freshness/CAGR/risk deadline errors using absolute
instants, with independent quadrature/hand-reference/source-identity regressions.
The existing palette/design components remain unchanged.

Compatibility: schema 2 upgrades are additive, not destructive downgrades. Read
migration/backup runbooks before upgrading. Research/source identities now include
the shared clock code; old model artifacts require normal requalification. Backups
reject legacy raw jobs lacking retention authority instead of granting a new TTL.
Expired report HTML is denied/deleted with its source job. No secret or actual
market/account dataset belongs in the source/wheel/image. The wheel contains the
research package; the React frontend is built separately or included in Docker.

Installation, credentials, local URLs and exact commands: [operator guide](operator-guide.md).
Tests, measured timings, open advisories and phase status: [certification](certification-report.md).
Upgrades, rollback and restore use matching source/locks/image and isolated new
state, never deletion of active state or resubmission of unknown orders.

Not delivered/qualified: actual Alpaca paper order acceptance, equity execution
approval/lifecycle integration, continuous new-data shadow/forward programs,
operational specialist/team AI research and required real-model evals, broad
licensed expired-option/PIT corpora, complete advisory clearance, hosted green CI,
long soaks and off-host/host-loss acceptance. Native Login with ChatGPT remains
selected; no paid API fallback was introduced. All broker submission remains
unconditionally disabled. No IBKR/live implementation or profitability claim.

Target stable tag after gates and explicit publication authorization:
`quant-platform-v1.0.0`. It does not exist as a publication from this work.
Preserve GPL corresponding-source and bundled frontend/package notices; provider
retention/redistribution rights remain separate from software licensing.

Final UI review also repaired the sidebar's stale hardcoded version. It now reads
the frontend package version; this changes the label only, preserving design tokens.
