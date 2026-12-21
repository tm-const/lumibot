"""Train-only classical estimators with a small validated JSON inference format."""

import warnings
from typing import Literal

import numpy as np
from pydantic import Field, model_validator
from scipy.special import expit

from quant_lab.data.models import Record
from quant_lab.execution.domain import fingerprint


class ModelSpec(Record):
    kind: Literal["mean", "linear", "ridge", "lasso", "elastic_net", "logistic"]
    alpha: float = Field(default=1, gt=0, le=1000000)
    l1_ratio: float = Field(default=0.5, ge=0, le=1)


class LinearArtifact(Record):
    format: Literal["quant-linear-json-1"] = "quant-linear-json-1"
    task: Literal["regression", "classification"]
    feature_ids: tuple[str, ...] = Field(min_length=1, max_length=20)
    feature_contract_id: str
    mean: tuple[float, ...]
    scale: tuple[float, ...]
    coefficients: tuple[float, ...]
    intercept: float
    calibration: tuple[float, float] | None = None
    residual_radius: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def dimensions(self):
        n = len(self.feature_ids)
        if not len(self.mean) == len(self.scale) == len(self.coefficients) == n:
            raise ValueError("Artifact shape differs from feature schema")
        if len(set(self.feature_ids)) != n or any(s <= 0 for s in self.scale):
            raise ValueError("Artifact requires unique features and positive scales")
        if self.task == "regression" and self.calibration is not None:
            raise ValueError("Regression does not use probability calibration")
        return self

    @property
    def checksum(self):
        return fingerprint(self)


def fit_linear(x, y, features, contract_id, spec: ModelSpec, task, seed):
    from sklearn.exceptions import ConvergenceWarning
    from sklearn.linear_model import ElasticNet, Lasso, LinearRegression, LogisticRegression, Ridge
    from sklearn.preprocessing import StandardScaler
    from threadpoolctl import threadpool_limits

    spec = ModelSpec.model_validate_json(spec.model_dump_json())
    scaler = StandardScaler().fit(x)
    transformed = scaler.transform(x)
    if task == "classification":
        if set(np.unique(y)) != {0, 1} or spec.kind not in {"mean", "logistic"}:
            raise ValueError(
                "Binary direction research requires both classes and a compatible model"
            )
    elif spec.kind == "logistic":
        raise ValueError("Logistic model requires the direction target")
    if spec.kind == "mean":
        mean = float(np.mean(y))
        intercept = float(np.log(mean / (1 - mean))) if task == "classification" else mean
        coefficients = np.zeros(x.shape[1])
    else:
        if spec.kind == "linear":
            estimator = LinearRegression()
        elif spec.kind == "ridge":
            estimator = Ridge(alpha=spec.alpha)
        elif spec.kind == "lasso":
            estimator = Lasso(alpha=spec.alpha, max_iter=10000)
        elif spec.kind == "elastic_net":
            estimator = ElasticNet(
                alpha=spec.alpha, l1_ratio=spec.l1_ratio, max_iter=10000, random_state=seed
            )
        else:
            estimator = LogisticRegression(alpha=spec.alpha, max_iter=2000, random_state=seed)
        with threadpool_limits(limits=1), warnings.catch_warnings():
            warnings.simplefilter("error", ConvergenceWarning)
            estimator.fit(transformed, y)
        coefficients = np.ravel(estimator.coef_)
        intercept = float(np.ravel(np.asarray(estimator.intercept_))[0])
    return LinearArtifact(
        task=task,
        feature_ids=features,
        feature_contract_id=contract_id,
        mean=tuple(scaler.mean_),
        scale=tuple(scaler.scale_),
        coefficients=tuple(coefficients),
        intercept=intercept,
    )


def predict_json(artifact: LinearArtifact, matrix):
    artifact = LinearArtifact.model_validate_json(artifact.model_dump_json())
    x = np.asarray(matrix, dtype=float)
    if x.ndim != 2 or x.shape[1] != len(artifact.feature_ids) or not np.isfinite(x).all():
        raise ValueError("Inference requires finite inputs matching the saved feature schema")
    raw = ((x - artifact.mean) / artifact.scale) @ artifact.coefficients + artifact.intercept
    if artifact.task == "classification":
        if artifact.calibration:
            raw = raw * artifact.calibration[0] + artifact.calibration[1]
        return expit(raw)
    return raw


def calibrate(artifact, x, y):
    from sklearn.linear_model import LogisticRegression
    from threadpoolctl import threadpool_limits

    if artifact.task == "regression":
        residuals = np.abs(y - predict_json(artifact, x))
        quantile = min(1.0, np.ceil((len(y) + 1) * 0.9) / len(y))
        return artifact.model_copy(
            update={
                "residual_radius": float(np.quantile(residuals, quantile, method="higher")),
            }
        )
    if set(np.unique(y)) != {0, 1}:
        raise ValueError("Dedicated probability calibration period requires both classes")
    raw = ((x - artifact.mean) / artifact.scale) @ artifact.coefficients + artifact.intercept
    with threadpool_limits(limits=1):
        fitted = LogisticRegression(alpha=0.000001, max_iter=2000).fit(raw.reshape(-1, 1), y)
    return artifact.model_copy(
        update={
            "calibration": (float(fitted.coef_[0, 0]), float(fitted.intercept_[0])),
        }
    )


def prediction_metrics(artifact, x, y):
    from sklearn.metrics import brier_score_loss, log_loss, mean_absolute_error, mean_squared_error

    p = predict_json(artifact, x)
    if artifact.task == "regression":
        return {
            "samples": len(y),
            "mae": float(mean_absolute_error(y, p)),
            "rmse": float(np.sqrt(mean_squared_error(y, p))),
            "residual_mean": float(np.mean(y - p)),
            "interval_coverage90": float(np.mean(np.abs(y - p) <= artifact.residual_radius))
            if artifact.residual_radius is not None
            else None,
        }
    bins = []
    for i in range(10):
        selected = (p >= i / 10) & ((p < (i + 1) / 10) if i < 9 else (p <= 1))
        bins.append(
            {
                "lower": i / 10,
                "samples": int(sum(selected)),
                "mean_probability": float(np.mean(p[selected])) if any(selected) else None,
                "observed_frequency": float(np.mean(y[selected])) if any(selected) else None,
            }
        )
    ece = sum(
        b["samples"] * abs(b["mean_probability"] - b["observed_frequency"])
        for b in bins
        if b["samples"]
    ) / len(y)
    return {
        "samples": len(y),
        "brier": float(brier_score_loss(y, p)),
        "log_loss": float(log_loss(y, np.column_stack([1 - p, p]), labels=[0, 1])),
        "accuracy": float(np.mean((p >= 0.5) == y)),
        "expected_calibration_error": float(ece),
        "reliability": bins,
    }
