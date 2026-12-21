# Quantitative library evaluation

Keep existing NumPy 2.4.6, pandas 2.3.3, SciPy 1.18.1 and QuantStats Lumi 1.1.6.
They already supply arrays/tables, optimization/statistics and authoritative
reporting. Their installed versions remain pinned; newer documentation is not
permission to upgrade the shared environment.

Select two focused optional research additions for statistical/ML milestones:
scikit-learn 1.10.0 and statsmodels 0.15.0. Their official package metadata
identifies BSD-3-Clause and compatible binary wheels; the project environment's
Python 3.12.16 satisfies scikit-learn's >=3.12 requirement. A binary-only dry run
found six additions: the two selected packages plus threadpoolctl, patsy,
formulaic and interface-meta. No installed numerical dependency needs upgrading.
Both packages and those four transitive dependencies are now installed in the
project virtual environment. Installed license files were inspected (BSD/MIT;
Patsy also identifies bundled third-party notices). Seven focused numerical/data
tests and pip check passed. The environment lock was refreshed with the original
upstream SHA preserved. This does not constitute an advisory/security clearance.

| Candidate | Decision | Reason / remaining qualification |
|---|---|---|
| NumPy/pandas/SciPy | Reuse installed | Existing numerical/optimization stack; no duplicate framework |
| statsmodels 0.15.0 | Selected for statistical milestone | HAC regression, stationarity/cointegration and simple temporal models; avoid user formula evaluation |
| scikit-learn 1.10.0 | Selected for ML milestone | Train-only pipelines, classical baselines, diagnostics and calibration; no unsafe artifact loaders |
| arch | Deferred | GARCH/unit-root/bootstrap extensions require a measured gap beyond initial volatility baselines |
| XGBoost/LightGBM/CatBoost | Deferred | First compare simple chronological baselines; extra native dependencies and model formats are not yet justified |
| PyTorch | Deferred | No data/compute/quality evidence justifies deep learning or GPU infrastructure |
| Optuna | Deferred | Existing bounded grids plus seeded random trials suffice initially; no unbounded Bayesian search |
| SciPy optimization | Selected existing | Constrained small allocation problems and explicit solver checks; no new solver framework |
| CVXPY/PyPortfolioOpt | Deferred | Reassess only if tested constraint/solver needs exceed SciPy; no portfolio assumptions inherited silently |
| MLflow | Deferred | Existing private SQLite/jobs/artifacts can preserve trials, rejects, models and exposure history |
| Financial ML libraries | Not selected | No audited compatible gap justifies another dependency or backtester |

Deferred products are not approved dependencies: their current licenses, releases,
advisories and artifact surfaces must be qualified before use. No security audit
is inferred from popularity or pip consistency. Optional research dependencies
require Python >=3.12; the base package's broader compatibility is unchanged.

Primary references reviewed:
[NumPy](https://numpy.org/doc/stable/),
[SciPy](https://scipy.org/),
[scikit-learn package/license](https://pypi.org/project/scikit-learn/),
[leakage and preprocessing guidance](https://scikit-learn.org/stable/common_pitfalls.html),
[statsmodels package/license](https://pypi.org/project/statsmodels/),
[statsmodels](https://www.statsmodels.org/stable/index.html),
[arch](https://arch.readthedocs.io/en/latest/),
[Optuna](https://optuna.org/),
[PyPortfolioOpt](https://pyportfolioopt.readthedocs.io/en/latest/),
[MLflow](https://mlflow.org/docs/latest/).
