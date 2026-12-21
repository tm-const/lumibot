# Measured synthetic CPU performance

One local run on Darwin arm64, Python 3.12.16; NumPy 2.4.6, pandas 2.3.3,
SciPy 1.18.1, sklearn 1.10.0, statsmodels 0.15.0 and pinned LumiBot 4.6.132.
The existing synthetic daily fixture contained 155 events, 77 bars, 74 feature
rows and three features; serialized input was 67,234 bytes. Timing uses
`perf_counter`; resident peaks use process `getrusage`. Import/cache state varies
by operation, so independent timings are not additive or speedup comparisons.

| Operation | Measured time |
|---|---:|
| Historical JSON validation/load | 0.475 ms |
| PIT feature generation | 1,619.143 ms |
| Model pipeline including feature reconstruction | 355.216 ms |
| One-row JSON inference, mean of 1,000 calls | 0.00727 ms |
| Two-asset constrained minimum variance | 3.090 ms |
| Existing 1,000 × 50-step block bootstrap | 19.478 ms |
| Actual spawned model job including imports | 6,624.536 ms |

Worker CPU time was 6.329 s; worker peak resident memory was 227,803,136 bytes.
Parent process peak was 270,909,440 bytes. The safe model artifact was 485 bytes;
the experiment result was 8,376 bytes before terminal worker metadata. Individual
synthetic model trials took 20.957 ms (ridge) and 1.134 ms (linear). These are
small-fixture measurements, not an SLA or large-universe qualification.

Reproduce from the recorded lock/environment:

```sh
PYTHON_DOTENV_DISABLED=1 LUMIBOT_DISABLE_DOTENV=1 \
LUMIBOT_CACHE_FOLDER=.cache/lumibot MPLCONFIGDIR=.matplotlib XDG_CACHE_HOME=.cache \
.venv/bin/python scripts/benchmark_quant_research.py
```

The ignored local receipt is `artifacts/phase9/benchmark.json`, with source and
dependency identity. The script creates its own disposable synthetic database,
uses the existing job runner and makes no provider/broker/model-service calls.
Do not compare a subsequent cold/warm run without recording cache/import effects.

Sustained queue utilization, mixed concurrent load, risk/reconciliation isolation,
large asset universes, external APIs, Linux Docker runtime and GPU performance
were not benchmarked. PIT history fingerprint/copy remains a measured cost to
revisit only after a representative dataset is qualified.
