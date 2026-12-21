# Measured performance and resource limits

One native ARM64 local run on 2026-12-21 used disposable synthetic state. These
are functional measurements, not production capacity, market alpha or an SLA.
The local OS/process and Docker backend differ; compare like measurements.

| Measurement | Observed |
|---|---:|
| Native container cold process startup / health | 9.598 s |
| Non-root container identity | UID 10001, aarch64 |
| Container snapshot creation | 0.0493 s |
| Container isolated restore verification | 0.0283 s |
| Local factory + lifespan | 5.830 s |
| Local offline soak | 60.005 s; 59 successful status requests |
| Admin status latency median / p95 / maximum | 16.56 / 21.86 / 23.48 ms |
| Main process sampled RSS first / last / peak | 255.0 / 233.5 / 255.2 MiB |
| Local network attempts during smoke/soak | 0, sockets blocked |
| Synthetic historical JSON load | 0.508 ms |
| First-use PIT feature generation | 1617.3 ms |
| Small model pipeline including features | 736.6 ms |
| One-row JSON model inference, mean 1000 calls | 0.00725 ms |
| Allocation fixture | 9.80 ms |
| Bootstrap 1000 × 50 | 19.43 ms |
| Spawned model job including imports | 7.300 s |
| Model worker CPU / peak RSS | 6.829 s / 217.5 MiB |
| JSON model artifact | 485 bytes |

The existing Phase 9 benchmark was reused rather than creating another research
engine. Small fixtures and first-use imports dominate some timings. The spawn
cost exceeds small numerical work; keep one bounded worker and explicit job
progress rather than increasing concurrency speculatively. Production defaults
remain rate-limited; these results do not establish saturation throughput or
response times under large imported datasets. The status soak uses in-process
HTTP, while container checks use loopback HTTP. Browser workflows verify usable
pages, not a formal navigation-performance budget.

The image runs with two CPU and 2 GiB memory limits, a PID ceiling, one numerical
thread per library, bounded queue and bounded task/time/output sizes. Sampled
main process plus one small model worker remain well below that envelope, but
peak combined process/container memory was not continuously profiled. The 2 GiB
limit is a tested fixture envelope, not permission for arbitrary large models.
A private host allowance of two cores/4 GiB for one instance is provisional extra
headroom based on those measurements and container runtime overhead. It is not
validated multi-user capacity. The developer's 18 GiB Apple Silicon system can
run a selected profile without starting optional absent services.

The existing Plotly chart split is about 4.95 MB raw / 1.52 MB gzip; it is lazy
loaded, not eliminated. Large market-data sets, large universes, concurrent
backtests, model/data-provider calls, account reconciliation, AI throughput,
cache hit ratios and sustained disk growth remain unbenchmarked. No active
external integration is fabricated for measurement. Dataset storage is retained
in DuckDB and immutable JSON artifacts; large Parquet partitioning/object-store
migration needs a measured requirement and licensed fixtures first.

One-hour, eight-hour and 24-hour soaks are **not run**. Host-loss, actual broker
outage and long-duration memory/resource stability remain acceptance blockers
for continuous operation. Short successful soak/crash fixtures cannot establish
those claims. Reproduce the scripts in [automation.md](automation.md); ignored
local JSON receipts contain the precise measurements, while this report records
the bounded evidence without personal machine paths or credentials.
