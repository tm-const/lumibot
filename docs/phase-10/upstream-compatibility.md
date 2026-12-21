# Upstream compatibility and update review

The canonical source identity remains
`docs/quant_platform/UPSTREAM.json`: official Lumiwealth/lumibot `dev`, commit
`2b85b6a5df062ff3ed220540a1dd16a69562a533`, version 4.6.132, GPL-3.0.
No upstream synchronization, branch switch, core change or release occurred in
Phase 10. A diff against that SHA shows no changes in `lumibot/`, root README or
`setup.py`. The custom `quant_lab` package, existing React terminal, scoped
configuration, tests, scripts and documentation retain extension ownership.
Root agent/editor/ignore and documentation-environment changes are integration
surfaces rather than trading-runtime patches. Do not infer that unused upstream
brokers or native AI integrations are newly qualified.

Keep the source SHA, Python minor/patch, Linux/macOS locks, Node lock, frontend
notices and image digest together when reviewing a candidate. The Linux ARM64
freeze was recorded from an actual native image; do not label it an AMD64 lock or
a hash-verified wheel lock. A different architecture/Python needs its own
resolution, consistency, numerical, container and recovery qualification.

For a future update, explicitly fetch and inspect the upstream diff without an
automatic merge. Review API adapters, mleg payloads, paper endpoint/account
selection, risk boundaries, date/availability semantics, options Greek units,
provider feeds, dependency licenses and the native model/auth contracts. Resolve
conflicts at extension/adaptor owners, preserve pinned provenance until tests
pass, and rerun the full custom suite, frontend/browser/container checks and
security scans. Restore fixture state across the migration and verify financial
ledger fills/reservations/kill controls. Use independent real-model evals if any
shared prompt/runtime changes; the offline suite cannot replace them.

The unresolved LiteLLM/filelock constraint illustrates why a major dependency
upgrade cannot be declared safe from advisory text alone. A future compatible
solution needs its own upstream contract qualification. No private deployment,
external broker test or model inference is authorized by a successful sync.

Preserve GPL corresponding-source obligations for covered distributions and
bundled dependency/frontend notices. The current snapshot adds no new service or
new package installation: cryptography and psutil were already locked runtime
dependencies and are now explicit terminal requirements. Data/provider licensing
is separate and controls retention, backups and redistribution.
