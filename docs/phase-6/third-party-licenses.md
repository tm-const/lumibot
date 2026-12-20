# Phase 6 third-party licensing record

The root LICENSE and setup.py specify GPL-3.0. Custom extensions remain part of
this GPL-covered distribution; preserve corresponding source and notices when
conveying binaries/containers, including the frontend source, lockfile and build
instructions. Commercial use is not categorically prohibited by GPL, but its
redistribution obligations apply. This engineering inventory is not legal advice.

Selected already-installed components: LumiBot 4.6.132 (GPL-3.0), QuantStats Lumi
1.1.6 (Apache-2.0, actual installed LICENSE.txt inspected), FastAPI 0.168.3 (MIT),
Uvicorn 0.58.0 (BSD-3-Clause), Plotly.py 7.2.0 (MIT). React/React DOM, Vite,
Tailwind, TanStack Query/Table and Plotly.js use permissive licenses compatible
with GPL-3.0 integration; exact package versions/license files and transitive
notices are collected from the installed frontend lockfile before shipment.
TypeScript is Apache-2.0. Browser accessibility tooling may include MPL-2.0
components used for tests; no modifications or runtime incorporation are intended.

Do not copy proprietary BotSpot source, imagery or hosted OpenBB Workspace code.
The evaluated OpenBB checkout's LICENSE is Apache-2.0 at its recorded commit;
this does not grant rights to separately hosted products. Freqtrade UI is GPL-3.0;
Hummingbot Dashboard is Apache-2.0. Neither is copied into this implementation.
VectorBT's pinned LICENSE.md includes Commons Clause selling restrictions and is
not selected. Grafana AGPL obligations are avoided because it is not selected.
Lightweight Charts requires preservation of its attribution/NOTICE if later used.

Candidate source/license links and exact commits are in upstream-evaluation.json.
Selected dependencies' original license texts remain in their distributions;
frontend notices are generated from installed dependencies and served with the app.
No third-party dashboard source modifications are introduced.

Software licenses do not grant market-data rights. Local history retains explicit
retention/export permissions. Never embed actual provider history, broker details,
credentials or restricted reports in tracked demo assets. Distribution of reports
and derived data still requires the relevant vendor/exchange permissions.

Unresolved review: confirm the final container/source distribution fulfills GPL
corresponding-source obligations and verify any future market-data redistribution
license. New integrations require a fresh license review; public visibility alone
is not permission to reuse.
