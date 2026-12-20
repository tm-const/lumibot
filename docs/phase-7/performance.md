# Performance evidence

Full local custom suite: 282 tests in 29.99 seconds. The latest measured browser
receipt lives in ignored `artifacts/phase6/browser-performance.json`; see the
Phase 6 performance conventions. Measurements are fixture/tooling observations,
not broker throughput guarantees. Replay prefix reconstruction is intentionally
bounded and becomes more expensive with cursor depth.

Actual broker acknowledgment, feed latency, synchronization, external execution
quality, concurrent forward/research load and memory benchmarks are pending.
No external timing has been estimated or invented.
