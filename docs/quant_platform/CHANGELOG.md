# Quant Platform changelog

This is the fork's separate application changelog. Upstream LumiBot release
metadata, setup.py, root README and release history remain unchanged.

## 1.0.0rc1 — unpublished, certification blocked

Candidate for offline research/simulation review only. **Not v1.0.0 stable.**
The frontend uses the equivalent SemVer `1.0.0-rc.1`. No tag is created or pushed.

- Consolidates existing explicit market-data, European pricing/payoff, PIT replay,
  portfolio/risk, statistics/classical ML and authenticated terminal modules.
- Adds schema 2 additive migrations, worker ownership/heartbeat/priority, bounded
  research scheduling, operational metrics/alerts/log rotation and encrypted
  snapshots with verified isolated paused restore.
- Repairs startup/origin/mode/credential-file controls, request deadlines,
  validation privacy, lost database handling and derived-report retention.
- Repairs direct-Python DST bugs affecting pricing tenor, CAGR, historical
  cutoffs/revision keys, quote/volatility/scoring ages and risk decision deadlines.
  Source identities include the shared absolute-clock dependency; older research
  artifacts need normal requalification instead of being relabeled current.
- Prepares pinned offline CI and native ARM64 Docker qualification. Hosted CI,
  broader architectures and sustained host recovery are not certified.

Release blockers: filelock/LiteLLM advisory compatibility/triage; incomplete JS/OS
scan clearance; absent authenticated real-model eval profile; genuine continuous
shadow/forward programs; independent strategy promotion and authorized actual
Alpaca paper acceptance. Broker submission and live trading remain disabled.
See `docs/phase-12/certification-report.md` for the current evidence and decision.
