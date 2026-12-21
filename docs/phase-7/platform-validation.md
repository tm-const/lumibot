# Platform readiness — Phases 1–7

This is the authoritative readiness record for the current local candidate.
**Phase 7 is partially implemented, not complete. External paper execution is
blocked; no live trading or Interactive Brokers integration is enabled.**

| Feature / source | Unit/integration | Dashboard / simulation | External paper | Status / gap |
|---|---|---|---|---|
| Phase 1 config/client safety | Passing foundation tests | Server-only secrets | Not run | Verified offline |
| Phase 2 normalized data/scanner | Passing market/registry tests | Loaded retained chain | Not run | Partially verified; feed entitlements unverified |
| Phase 3 BSM/proposals | Passing quantitative tests | Builder/scenario/comparison | Not eligible | Verified research; European estimates only |
| Phase 4 risk/reservations | Passing risk/execution tests | Local synthetic ledger | Not run | Verified simulation; external equity risk contract missing |
| Phase 5 replay/validation | Passing backtest tests | Shared-cash replay, WF/MC | Not applicable | Verified offline |
| Phase 6 terminal | Backend/components/build pass | Research workflows exercised | Disabled | Partially verified; see Phase 6 limitations |
| Phase 7 controlled replay | Prefix/backtest parity, duplicate cursor, restart tests pass | Persistent pause/play/step/stop | None | Implemented; bounded retained events |
| Internal forward testing | Existing simulator + retained event session | Distinct environment label | None | Partial; no ongoing feed subscription or append service |
| Alpaca account synchronization | Existing GET-only facade + portfolio tests | Capability disclosure | Not run | Existing dry-run only; account allowlist acceptance missing |
| Equity paper execution | Missing | Disabled | Not run | Blocked on equity order/risk/lifecycle qualification |
| Single-leg/native options execution | Payload and existing mleg observation tests | Research only | Not run | Blocked until equity workflow acceptance; no leg fallback |
| Broker failure recovery | Existing unknown/kill/reservation tests | No submission UI | Not run | Partial; no external POST/cancel/replace transport |
| Emergency controls | Persistent simulation kill switch, replay stop | Replay stop persists | Disabled | Partial; no automatic liquidation/resume |
| Docker/security advisories/performance load | Not fully qualified | Local candidate only | Not applicable | Pending tools/advisory scans and workload measurements |

Phase 7 qualification checkpoint: **283 passed in 29.94 seconds**. Frontend component suite:
**9 passed**. Ruff and pip consistency checks pass. The expanded browser suite
initially passed validation/report/replay, scanner, navigation and accessibility,
and exposed a builder-loading race. The corrected five-workflow suite passed in 44.5 seconds; preference persistence passed separately in 3.1 seconds including runner startup.

The later Phase 8 offline foundation passes 291 custom tests and seven browser
workflows; see ../phase-8/implementation-report.md. This does not qualify the
missing external paper execution path.

No actual broker responses, broker acknowledgment timings, live market fills,
account permissions or external acceptance outcomes were fabricated. No credential
values were read/printed. Continue in milestone order: finish Phase 6 qualification,
then add/test the equity risk and broker-lifecycle contract, manual approval,
strict paper allowlist and nonretrying submission, before optional actual Workflow E.
Options Workflow F follows successful equity acceptance. Phase 8 remains deferred.
