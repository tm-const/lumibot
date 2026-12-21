"""Bounded array-based statistics; no formula evaluation or automatic trading rules."""

import numpy as np
from pydantic import Field, model_validator
from scipy import stats

from quant_lab.data.models import Record


class StatisticalRequest(Record):
    x: tuple[float, ...] = Field(min_length=30, max_length=2000)
    y: tuple[float, ...] | None = Field(default=None, min_length=30, max_length=2000)
    seed: int = Field(ge=0, le=2**32 - 1, strict=True)
    block_length: int = Field(ge=2, le=100, strict=True)
    bootstrap_samples: int = Field(default=300, ge=100, le=2000, strict=True)
    hac_lags: int = Field(ge=0, le=30, strict=True)

    @model_validator(mode="after")
    def shape(self):
        if self.y is not None and len(self.y) != len(self.x):
            raise ValueError("Paired statistics require an explicitly aligned common clock")
        if self.block_length > len(self.x) // 3 or self.hac_lags >= len(self.x) // 3:
            raise ValueError("Dependence windows consume the statistical sample")
        if np.std(self.x) == 0 or self.y is not None and np.std(self.y) == 0:
            raise ValueError("Constant series do not identify these tests")
        return self


def statistical_research(request: StatisticalRequest):
    from statsmodels.api import OLS, RLM, add_constant
    from statsmodels.stats.diagnostic import acorr_ljungbox
    from statsmodels.stats.multitest import multipletests
    from statsmodels.tsa.stattools import adfuller, coint

    q = StatisticalRequest.model_validate_json(request.model_dump_json())
    x = np.array(q.x)
    n = len(x)
    rng = np.random.default_rng(q.seed)
    blocks = int(np.ceil(n / q.block_length))
    means = []
    for _ in range(q.bootstrap_samples):
        starts = rng.integers(0, n - q.block_length + 1, size=blocks)
        indices = np.concatenate([np.arange(s, s + q.block_length) for s in starts])[:n]
        means.append(float(np.mean(x[indices])))
    tests = []
    adf = adfuller(x, autolag="AIC", maxlag=min(8, n // 5 - 1), result_object=False)
    tests.append(
        {"test": "ADF unit-root null", "statistic": float(adf[0]), "p_value": float(adf[1])}
    )
    result = {
        "sample_size": n,
        "descriptive": {
            "mean": float(np.mean(x)),
            "std": float(np.std(x, ddof=1)),
            "skew": float(stats.skew(x, bias=False)),
            "excess_kurtosis": float(stats.kurtosis(x, bias=False)),
            "quantiles": np.quantile(x, [0.01, 0.05, 0.5, 0.95, 0.99]).tolist(),
        },
        "mean_block_bootstrap_ci95": np.quantile(means, [0.025, 0.975]).tolist(),
        "lag1_autocorrelation": float(np.corrcoef(x[:-1], x[1:])[0, 1]),
        "tests": tests,
        "configuration": q.model_dump(mode="json"),
        "warnings": [
            "Block bootstrap assumes weak stationarity and sufficient blocks",
            "Reported test p-values depend on their respective model assumptions",
            "Statistical evidence does not establish economic profit or causality",
        ],
        "execution_eligible": False,
    }
    lb = acorr_ljungbox(x, lags=[min(10, n // 5)], return_df=True)
    tests.append(
        {
            "test": "Ljung-Box no-autocorrelation null",
            "statistic": float(lb.iloc[0]["lb_stat"]),
            "p_value": float(lb.iloc[0]["lb_pvalue"]),
        }
    )
    if q.y is not None:
        y = np.array(q.y)
        design = add_constant(x)
        fitted = OLS(y, design).fit(cov_type="HAC", cov_kwds={"maxlags": q.hac_lags})
        robust = RLM(y, design).fit()
        result["paired"] = {
            "pearson": float(stats.pearsonr(x, y).statistic),
            "spearman": float(stats.spearmanr(x, y).statistic),
            "ols_hac": {
                "coefficients": fitted.params.tolist(),
                "ci95": fitted.conf_int().tolist(),
                "r_squared": float(fitted.rsquared),
                "residual_std": float(np.std(fitted.resid, ddof=2)),
                "hac_lags": q.hac_lags,
            },
            "robust_huber_coefficients": robust.params.tolist(),
        }
        tests.append(
            {
                "test": "OLS slope zero null (HAC)",
                "statistic": float(fitted.tvalues[1]),
                "p_value": float(fitted.pvalues[1]),
            }
        )
        # Perfect collinearity produces an infinite cointegration statistic; do not serialize it.
        if n >= 50 and abs(np.corrcoef(x, y)[0, 1]) < 0.99999:
            cointegration = coint(y, x, autolag="aic", maxlag=min(8, n // 5 - 1))
            tests.append(
                {
                    "test": "Engle-Granger no-cointegration null",
                    "statistic": float(cointegration[0]),
                    "p_value": float(cointegration[1]),
                }
            )
        else:
            result["warnings"].append("Cointegration omitted: insufficient or collinear sample")
    adjusted = multipletests([t["p_value"] for t in tests], method="holm")[1]
    for test, value in zip(tests, adjusted, strict=True):
        test["holm_p_value"] = float(value)
    result["multiplicity"] = (
        "Holm correction within this request only; cross-experiment search remains"
    )
    return result


class ForecastRequest(Record):
    returns: tuple[float, ...] = Field(min_length=40, max_length=2000)
    ar_lags: int = Field(ge=1, le=5, strict=True)
    steps: int = Field(ge=1, le=20, strict=True)
    ewma_decay: float = Field(gt=0, lt=1)
    periods_per_year: float = Field(gt=0, le=1000000)


def temporal_baselines(request: ForecastRequest):
    from statsmodels.tsa.ar_model import AutoReg

    q = ForecastRequest.model_validate_json(request.model_dump_json())
    x = np.array(q.returns)
    if np.std(x) <= 1e-12:
        raise ValueError("Constant series cannot identify autoregressive uncertainty")
    model = AutoReg(x, lags=q.ar_lags).fit()
    prediction = model.get_prediction(start=len(x), end=len(x) + q.steps - 1)
    variance = float(np.var(x[:20], ddof=1))
    for value in x[20:]:
        variance = q.ewma_decay * variance + (1 - q.ewma_decay) * value * value
    return {
        "configuration": q.model_dump(mode="json"),
        "forecast": prediction.predicted_mean.tolist(),
        "conditional_normal_ci95": prediction.conf_int().tolist(),
        "benchmarks": {
            "training_mean": float(np.mean(x)),
            "last_return": float(x[-1]),
            "zero_return": 0,
            "ewma_annualized_volatility": float(np.sqrt(variance * q.periods_per_year)),
        },
        "coefficients": model.params.tolist(),
        "warnings": [
            "Training-only conditional forecast, not out-of-sample performance",
            "Intervals assume the fitted linear model and conditional normal innovations",
            "EWMA assumes zero-mean returns; decay and annualization are explicit",
        ],
        "execution_eligible": False,
    }
