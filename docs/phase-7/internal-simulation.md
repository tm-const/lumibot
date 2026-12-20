# Internal simulation

`execution/simulation.py` owns synthetic balances and ratio-balanced partial
package fills. `Simulator.initialize(capital, now)` supports explicit positive
virtual balances; examples such as 2500, 10000 or 100000 USD are hypothetical.
Fills use ask/bid, explicit slippage/fees, displayed depth and signed limits.
The existing independent engine revalidates before fill. Ledgers begin killed;
clearing that control is an explicit simulation action, never broker approval.

Run the existing reproducible offline example:

```sh
.venv/bin/python -m quant_lab.execution.demo --db .cache/testing/demo.sqlite3 --output .cache/testing/demo.json
```

The controlled replay dashboard reuses Phase 5's shared-cash engine with its own
explicit settlement/exercise assumptions. Do not combine these ledgers or claim
that the Sprint 4 simulator implements the same settlement contract. Market/stop
equity orders and ongoing current-data forward sessions remain unimplemented.
