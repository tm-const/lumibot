# Measurements and limits

Recorded local foundation browser run: 750.91 ms from navigation through login to
dashboard chart readiness, Chromium 159.0.8154.113, 1440×1000 viewport, synthetic
fixtures. Evidence: ignored `artifacts/phase6/browser-performance.json`. This is
one local observation, not a production service-level guarantee.

The production build lazy-loads route modules and Plotly strict. Plotly is the
largest chunk (approximately 4.95 MB raw / 1.5 MB gzip); initial application code
is approximately 311 KB raw / 94 KB gzip before subsequent route additions.
Use actual build output for the exact candidate. Hashed assets, table pagination,
server filters, bounded chart aggregation and TanStack request deduplication avoid
loading entire histories into the browser. Historical indicator knowledge is
reconstructed at each displayed timestamp, including correction availability.

Detailed system API exposes recent measured request latencies. Full large-chain,
memory, cache-hit, job-throughput and concurrent forward/research benchmarks remain
pending; no invented measurements or extrapolated capacity claims are supplied.
