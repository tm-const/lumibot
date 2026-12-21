# Phase 9A architecture audit

Source baseline: quant-platform, LumiBot 4.6.132 at the recorded upstream SHA.
The Phase 7 validation matrix and Phase 8 evaluation/readiness reports were read.
Their assignments are not assumed complete: external paper execution and genuine
forward account acceptance remain missing; Phase 8 has an offline evidence/
hypothesis/budget foundation, with no qualified specialist prompts or model calls.

| Area | Existing owner | Reuse / gap |
|---|---|---|
| Price/Greeks/IV | models/pricing/european.py; strategies/analysis.py | Reuse explicit European research estimates and multiplier conventions; American engine is a protocol only |
| Volatility | models/volatility/analytics.py | Observed RV/skew/term diagnostics; no fitted GARCH/SVI/SABR |
| Indicators/regimes | models/regime_detection/rules.py; terminal/services.py | Reuse existing rule calculations; no future-smoothed regime labels |
| Historical data | data/processing/history.py; data/storage/local.py | Immutable content IDs, event/availability/revision views, retention, equity/options instruments |
| Replay | backtests/replay.py; lumibot_adapter.py | Existing shared-cash risk/fill engine and pinned LumiBot lifecycle; no new backtester |
| Validation | backtests/validation.py | Chronological purged/embargoed folds, bounded grids and seeded block bootstrap |
| Scoring | strategies/selection.py | Component scores and mandatory independent risk gate; optimization must not override rejection |
| Portfolio | portfolio/management.py, broker.py, hedging.py | Existing accounting/exposures/reconciliation; constrained allocation solver absent |
| Evidence | research/records.py; evidence.py | Reuse ownership, source availability and preserved failed hypotheses |
| Experiments/API/UI | terminal jobs/store and React terminal | Reuse authenticated bounded subprocess jobs, private artifacts and existing frontend |
| ML/advanced forecasting | models/forecasting/ | Reserved package; no fitted ML models, preprocessors, calibration or safe model registry |
| Fundamentals/macro/cross-asset | Provider/evidence boundaries | No qualified numeric PIT macro/fundamental vintage dataset or broad history adapter |

## Scientific risks and required boundaries

Feature construction must reconstruct each decision-time view, never compute
earlier indicators from today's corrected frame. Labels are separate retrospective
outcomes whose availability must precede training/validation boundaries. Missing
and delisted prices cannot silently disappear from evaluation. Feature scaling,
selection, covariance estimates and optimization must use only their declared
training inputs. A final holdout must have durable exposure history.

The existing history contract carries raw equity/option observations; it does not
prove full survivorship coverage, adjustment, currency conversion or entitlement.
Initial feature/label support must reject unadjusted corporate-action windows and
retain missing outcomes explicitly rather than silently repair them. Broader asset
classes, macro releases and fundamentals are unavailable until source qualification.

New model artifacts must be typed JSON, not arbitrary pickle/joblib loading.
Research/model approval cannot enable the incomplete paper pipeline. Data-derived
job/model outputs must inherit source retention and export restrictions.

## Dependencies and performance

Installed: NumPy 2.4.6, pandas 2.3.3, SciPy 1.18.1, QuantStats Lumi 1.1.6.
No statsmodels, scikit-learn, arch, boosting framework, optimization framework,
vector database or MLflow is installed at audit time. A binary-only dry run
verified compatibility candidates scikit-learn 1.10.0 and statsmodels 0.15.0 on
the existing Python 3.12.16/macOS ARM64 environment without upgrading NumPy/SciPy.
Installation and numerical qualification are separate later steps.

Current PIT views fingerprint/copy source history; repeatedly rebuilding them is
a known bounded-workload cost. Measure before optimizing. Existing research jobs
already isolate CPU/network/time and persist rejected outcomes. No new GPU,
execution service, broker adapter, agent prompt/runtime change, paid data request
or model-provider call is required by the quantitative foundation.
