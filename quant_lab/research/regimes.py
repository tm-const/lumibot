"""Train-only regime comparison; cluster distance is never a probability."""

import numpy as np
from pydantic import AwareDatetime, Field, model_validator

from quant_lab.data.models import Record


class RegimeObservation(Record):
    at: AwareDatetime
    available_at: AwareDatetime
    simple_return: float = Field(gt=-1)

    @model_validator(mode="after")
    def knowledge(self):
        if self.available_at > self.at:
            raise ValueError("A regime input must be available at its decision time")
        return self


class RegimeStudy(Record):
    observations: tuple[RegimeObservation, ...] = Field(min_length=60, max_length=1000)
    training_observations: int = Field(ge=40, le=800, strict=True)
    window: int = Field(ge=5, le=30, strict=True)
    clusters: int = Field(ge=2, le=3, strict=True)
    seed: int = Field(ge=0, le=2**32 - 1, strict=True)

    @model_validator(mode="after")
    def chronology(self):
        if self.training_observations >= len(self.observations) - 10:
            raise ValueError("Need a distinct post-training regime evaluation period")
        if any(
            a.at >= b.at for a, b in zip(self.observations, self.observations[1:], strict=False)
        ):
            raise ValueError("Regime observations must be strictly chronological")
        return self


def compare_regimes(request: RegimeStudy):
    from sklearn.cluster import KMeans
    from sklearn.preprocessing import StandardScaler
    from threadpoolctl import threadpool_limits

    q = RegimeStudy.model_validate_json(request.model_dump_json())
    returns = np.array([r.simple_return for r in q.observations])
    # Every row includes current/past returns only. No future smoothing or refitting.
    matrix = np.array(
        [
            [
                np.mean(returns[i - q.window + 1 : i + 1]),
                np.std(returns[i - q.window + 1 : i + 1], ddof=1),
            ]
            for i in range(q.window - 1, len(returns))
        ]
    )
    count = q.training_observations - q.window + 1
    scaler = StandardScaler().fit(matrix[:count])
    with threadpool_limits(limits=1):
        fitted = KMeans(n_clusters=q.clusters, n_init=10, random_state=q.seed).fit(
            scaler.transform(matrix[:count])
        )
        clusters = fitted.predict(scaler.transform(matrix))
        distances = fitted.transform(scaler.transform(matrix))
    cutoff = np.median(matrix[:count, 1])
    volatility_states = (matrix[:, 1] > cutoff).astype(int)
    transitions = np.zeros((q.clusters, q.clusters), dtype=int)
    # Estimate transition frequencies using training only; leave unseen rows unknown.
    for a, b in zip(clusters[: count - 1], clusters[1:count], strict=True):
        transitions[a, b] += 1
    return {
        "training_end": q.observations[q.training_observations - 1].at.isoformat(),
        "centers_training_units": scaler.inverse_transform(fitted.cluster_centers_).tolist(),
        "training_transition_frequencies": [
            (row / row.sum()).tolist() if row.sum() else [None] * q.clusters for row in transitions
        ],
        "rows": [
            {
                "at": q.observations[i + q.window - 1].at.isoformat(),
                "cluster": int(state),
                "cluster_distances": distances[i].tolist(),
                "volatility_state": int(volatility_states[i]),
                "evaluation": "training_fit" if i < count else "filtered_out_of_sample",
            }
            for i, state in enumerate(clusters)
        ],
        "warnings": [
            "Unordered cluster identities are not economic labels or probabilities",
            "Training-fit assignments are not historical contemporaneous signals",
            "Volatility state threshold and all preprocessing are fitted on training only",
            "Existing deterministic indicator engine remains unchanged; HMM is deferred",
        ],
        "execution_eligible": False,
    }
