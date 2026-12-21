"""Saved-model diagnostics; monitoring never retrains, approves or submits orders."""

from datetime import datetime

import numpy as np

from quant_lab.models.forecasting.classical import LinearArtifact, predict_json
from quant_lab.research.datasets import build_features
from quant_lab.research.ml import feature_contract, ml_identity


def model_diagnostics(model_result, data, config, *, mean_shift, missing_fraction, age_days):
    artifact = LinearArtifact.model_validate(model_result["artifact"])
    if artifact.checksum != model_result["artifact_checksum"]:
        raise ValueError("Model artifact integrity mismatch")
    if artifact.feature_contract_id != feature_contract(config):
        raise ValueError("Monitoring inputs differ from the saved feature contract")
    if model_result["implementation"]["source_id"] != ml_identity()["source_id"]:
        raise ValueError("Saved model implementation requires requalification")
    split = model_result["plan"]["split"]
    calibration_end = datetime.fromisoformat(split["calibration_end"])
    test_end = datetime.fromisoformat(split["test_end"])
    if model_result["out_of_sample"] is None and any(
        calibration_end <= t < test_end for t in config.timestamps
    ):
        raise ValueError("Monitoring cannot consume an untouched final test")
    frame = build_features(data, config)
    matrix = np.array([[np.nan if v is None else v for v in r.values] for r in frame.rows])
    missing = np.isnan(matrix).mean(axis=0)
    shifts = [
        float(abs(np.mean(column[np.isfinite(column)]) - center) / scale)
        if np.isfinite(column).any()
        else None
        for column, center, scale in zip(matrix.T, artifact.mean, artifact.scale, strict=True)
    ]
    complete = np.isfinite(matrix).all(axis=1)
    predictions = predict_json(artifact, matrix[complete]) if complete.any() else np.array([])
    train_end = datetime.fromisoformat(model_result["plan"]["split"]["training_end"])
    age = (config.timestamps[-1] - train_end).total_seconds() / 86400
    alerts = []
    if any(m > missing_fraction for m in missing):
        alerts.append("missing_feature_rate_exceeded")
    if any(s is not None and s > mean_shift for s in shifts):
        alerts.append("feature_mean_shift_exceeded")
    if age > age_days:
        alerts.append("training_data_age_exceeded")
    return {
        "dataset_id": data.dataset_id,
        "feature_frame_id": frame.frame_id,
        "features": [
            {"id": name, "missing_fraction": float(m), "standardized_mean_shift": s}
            for name, m, s in zip(config.features, missing, shifts, strict=True)
        ],
        "predictions": [
            {
                "at": row.at.isoformat(),
                "feature_available_at": row.feature_available_at.isoformat()
                if row.feature_available_at
                else None,
                "value": float(value),
            }
            for row, value in zip(
                [r for r, keep in zip(frame.rows, complete, strict=True) if keep],
                predictions,
                strict=True,
            )
        ],
        "prediction_mean": float(predictions.mean()) if len(predictions) else None,
        "training_age_days": age,
        "alerts": alerts,
        "evaluation": "retrospective_retained_history_diagnostic",
        "warnings": [
            "Feature drift does not establish concept drift or performance degradation",
            "These recalculated historical outputs are not genuine forward-test evidence",
            "No automatic retraining, replacement or lifecycle promotion",
        ],
        "execution_eligible": False,
    }
