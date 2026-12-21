"""Chronological bounded ML experiments. Final-test access is granted by the job owner."""

import time
from datetime import datetime, timedelta
from importlib.metadata import version
from importlib.resources import files
from typing import Literal

import numpy as np
from pydantic import AwareDatetime, Field, model_validator

from quant_lab.backtests.validation import LabeledSample
from quant_lab.data.models import Record
from quant_lab.data.processing.history import HistoricalDataset
from quant_lab.execution.domain import fingerprint
from quant_lab.models.forecasting.classical import (
    ModelSpec,
    calibrate,
    fit_linear,
    predict_json,
    prediction_metrics,
)
from quant_lab.research.datasets import FeatureConfig, LabelConfig, build_features, build_labels


class ResearchSplit(Record):
    training_end: AwareDatetime
    validation_end: AwareDatetime
    calibration_end: AwareDatetime
    test_end: AwareDatetime
    purge_seconds: float = Field(ge=0, le=604800)
    embargo_seconds: float = Field(ge=0, le=604800)

    @model_validator(mode="after")
    def chronological(self):
        boundaries = (self.training_end, self.validation_end, self.calibration_end, self.test_end)
        if tuple(sorted(set(boundaries))) != boundaries:
            raise ValueError(
                "Require ordered distinct training/validation/calibration/test periods"
            )
        gap = timedelta(seconds=self.purge_seconds + self.embargo_seconds)
        if any(a + gap >= b for a, b in zip(boundaries, boundaries[1:], strict=False)):
            raise ValueError("Purge/embargo consumes a research period")
        return self


class MLPlan(Record):
    hypothesis: str = Field(min_length=1, max_length=2000)
    features: FeatureConfig
    label: LabelConfig
    split: ResearchSplit
    candidates: tuple[ModelSpec, ...] = Field(min_length=1, max_length=20)
    search: Literal["grid", "random"] = "grid"
    maximum_trials: int = Field(ge=1, le=20, strict=True)
    seed: int = Field(ge=0, le=2**32 - 1, strict=True)
    minimum_training_samples: int = Field(default=20, ge=10, le=300)
    minimum_evaluation_samples: int = Field(default=5, ge=3, le=100)
    minimum_relative_improvement: float = Field(default=0.05, ge=0, le=1)
    evaluate_test: bool = False
    acknowledge_reused_holdout: bool = False

    @model_validator(mode="after")
    def coverage(self):
        if not self.features.timestamps[0] < self.split.training_end:
            raise ValueError("Training clock must precede training end")
        if self.split.test_end > self.label.as_of:
            raise ValueError("Outcome snapshot must cover the declared test period")
        return self


def feature_contract(config):
    return fingerprint(config.model_dump(mode="json", exclude={"timestamps"}))


def ml_identity():
    root = files("quant_lab")
    return {
        "source_id": fingerprint(
            {
                p: root.joinpath(p).read_text()
                for p in (
                    "utils/time.py",
                    "research/ml.py",
                    "research/datasets.py",
                    "models/forecasting/classical.py",
                    "backtests/validation.py",
                    "data/processing/history.py",
                    "models/regime_detection/rules.py",
                )
            }
        ),
        "versions": {
            p: version(p) for p in ("scikit-learn", "statsmodels", "numpy", "scipy", "pandas")
        },
    }


def prepare_partitions(data, plan):
    config, label_config = plan.features, plan.label
    if not plan.evaluate_test:
        config = config.model_copy(
            update={
                "timestamps": tuple(t for t in config.timestamps if t < plan.split.calibration_end)
            }
        )
        label_config = label_config.model_copy(update={"as_of": plan.split.calibration_end})
    frame = build_features(data, config)
    labels = build_labels(data, frame, label_config)
    pairs = tuple(zip(frame.rows, labels["rows"], strict=True))
    s = plan.split
    ends = (s.training_end, s.validation_end, s.calibration_end, s.test_end)
    starts = (frame.rows[0].at, *(e + timedelta(seconds=s.embargo_seconds) for e in ends[:-1]))
    partitions, counts = [], []
    needed = 4 if plan.evaluate_test else 3
    for start, end in tuple(zip(starts, ends, strict=True))[:needed]:
        boundary = end - timedelta(seconds=s.purge_seconds)
        selected, purged, missing = [], 0, 0
        for row, outcome in pairs:
            if not start <= row.at < boundary:
                continue
            if (
                "outcome_extends_cutoff" in outcome["flags"]
                or datetime.fromisoformat(outcome["expected_label_end"]) >= boundary
            ):
                purged += 1
                continue
            if any(v is None for v in row.values) or outcome["value"] is None:
                missing += 1
                continue
            sample = LabeledSample.model_validate(
                {
                    "at": row.at,
                    "label_end": outcome["label_end"],
                    "available_at": outcome["label_available_at"],
                    "features": row.values,
                    "target": outcome["value"],
                }
            )
            if sample.label_end >= boundary or sample.available_at >= boundary:
                purged += 1
                continue
            selected.append(sample)
        counts.append(
            {
                "usable": len(selected),
                "purged_labels": purged,
                "missing": missing,
                "start": start.isoformat(),
                "end_exclusive": boundary.isoformat(),
            }
        )
        partitions.append(tuple(selected))
    # Missing or delisted outcomes cannot silently remove losing observations.
    # The final holdout is not inspected at all until explicitly requested.
    if any(c["missing"] for c in counts[:needed]):
        raise ValueError("Incomplete features/outcomes: explicit dataset remediation is required")
    if len(partitions[0]) < plan.minimum_training_samples or any(
        len(p) < plan.minimum_evaluation_samples for p in partitions[1:needed]
    ):
        raise ValueError("Insufficient samples after availability purge and embargo")
    if not plan.evaluate_test:
        partitions.append(())
    return frame, labels, partitions, counts


def run_ml(data: HistoricalDataset, plan: MLPlan):
    plan = MLPlan.model_validate_json(plan.model_dump_json())
    started = time.perf_counter()
    frame, labels, partitions, counts = prepare_partitions(data, plan)
    # Final test rows must not affect selection, preprocessing, calibration or diagnostics.
    train, validation, calibration, test = partitions
    task = "classification" if plan.label.target == "direction" else "regression"
    objective = "brier" if task == "classification" else "mae"

    def arrays(rows):
        return np.array([r.features for r in rows]), np.array([r.target for r in rows])

    tx, ty = arrays(train)
    vx, vy = arrays(validation)
    cx, cy = arrays(calibration)
    contract = feature_contract(plan.features)
    baseline = fit_linear(
        tx, ty, plan.features.features, contract, ModelSpec(kind="mean"), task, plan.seed
    )
    baseline_validation = prediction_metrics(baseline, vx, vy)
    specifications = list(plan.candidates)
    if plan.search == "random":
        np.random.default_rng(plan.seed).shuffle(specifications)
    trials, fitted = [], {}
    for specification in specifications[: plan.maximum_trials]:
        begin = time.perf_counter()
        key = fingerprint(specification)
        trial = {
            "trial_id": key,
            "configuration": specification.model_dump(mode="json"),
            "training_period": counts[0],
            "validation_period": counts[1],
        }
        try:
            model = fit_linear(
                tx, ty, plan.features.features, contract, specification, task, plan.seed
            )
            metrics = prediction_metrics(model, vx, vy)
            trial.update(status="evaluated", objective=metrics[objective], validation=metrics)
            fitted[key] = model
        except (ValueError, FloatingPointError, Warning):
            trial.update(status="rejected", rejection_reason="incompatible_or_unidentified_model")
        trial["duration_seconds"] = time.perf_counter() - begin
        trials.append(trial)
    valid = [t for t in trials if t["status"] == "evaluated"]
    if not valid:
        return {
            "state": "rejected",
            "trials": trials,
            "plan": plan.model_dump(mode="json"),
            "reasons": ["No candidate could be estimated"],
            "execution_eligible": False,
        }
    winner = min(valid, key=lambda t: (t["objective"], t["trial_id"]))
    selected = fitted[winner["trial_id"]]
    # Explain on the selection period before fitting a later calibration mapping.
    rng = np.random.default_rng(plan.seed)
    importance = []
    for index, name in enumerate(plan.features.features):
        permuted = vx.copy()
        permuted[:, index] = rng.permutation(permuted[:, index])
        importance.append(
            {
                "feature": name,
                "validation_loss_increase": prediction_metrics(selected, permuted, vy)[objective]
                - winner["objective"],
            }
        )
    selected = calibrate(selected, cx, cy)
    baseline = calibrate(baseline, cx, cy)
    out_of_sample = None
    if plan.evaluate_test:
        ex, ey = arrays(test)
        out_of_sample = {
            "candidate": prediction_metrics(selected, ex, ey),
            "baseline": prediction_metrics(baseline, ex, ey),
            "predictions": [float(v) for v in predict_json(selected, ex)],
            "at": [r.at.isoformat() for r in test],
        }
    base_loss = baseline_validation[objective]
    improvement = (base_loss - winner["objective"]) / max(base_loss, 1e-12)
    reasons = ["Independent strategy replay and risk review have not been performed"]
    if improvement < plan.minimum_relative_improvement:
        reasons.append("Candidate failed the configured validation improvement requirement")
    if not plan.evaluate_test:
        reasons.append("Final test has not been requested")
    elif out_of_sample["candidate"][objective] >= out_of_sample["baseline"][objective]:
        reasons.append("Final-test candidate did not improve on the baseline")
    return {
        "experiment_id": fingerprint(
            {
                "plan": plan.model_dump(mode="json"),
                "dataset": data.dataset_id,
                "implementation": ml_identity(),
            }
        ),
        "state": "evaluated",
        "dataset_id": data.dataset_id,
        "feature_frame_id": frame.frame_id,
        "plan": plan.model_dump(mode="json"),
        "implementation": ml_identity(),
        "splits": counts[: 4 if plan.evaluate_test else 3],
        "trials": trials,
        "selected_trial": winner["trial_id"],
        "baseline_validation": baseline_validation,
        "validation_relative_improvement": improvement,
        "calibration": {
            "method": "Platt" if task == "classification" else "split residual quantile",
            "samples": len(calibration),
            "evaluation": "fit_on_calibration_period",
        },
        "out_of_sample": out_of_sample,
        "artifact": selected.model_dump(mode="json"),
        "artifact_checksum": selected.checksum,
        "diagnostics": {
            "coefficients_standardized_units": list(selected.coefficients),
            "permutation_importance": importance,
            "missing_policy": "fail selected partition; no imputation",
        },
        "robustness": {"passed": False, "reasons": reasons},
        "duration_seconds": time.perf_counter() - started,
        "warnings": [
            "Validation selected this candidate; it is not an untouched estimate",
            "Coefficients and correlated-feature importance do not imply causality",
            "Residual intervals assume exchangeability, often violated by financial series",
            "Targets are delayed-close proxies; these metrics are not strategy P&L",
        ],
        "execution_eligible": False,
    }
