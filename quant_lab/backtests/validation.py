"""Chronological fitted-model qualification and seeded empirical risk simulations."""

from collections.abc import Callable
from datetime import timedelta
from itertools import product

import numpy as np
from pydantic import AwareDatetime, Field, model_validator

from quant_lab.data.models import Record
from quant_lab.execution.domain import fingerprint


class LabeledSample(Record):
    at: AwareDatetime
    label_end: AwareDatetime
    available_at: AwareDatetime
    features: tuple[float, ...]
    target: float

    @model_validator(mode="after")
    def times(self):
        if not self.at <= self.label_end <= self.available_at:
            raise ValueError("Label availability must follow feature and label horizon")
        return self


class Fold(Record):
    train_start: AwareDatetime
    train_end: AwareDatetime
    validation_end: AwareDatetime
    test_end: AwareDatetime
    embargo_seconds: float = Field(ge=0)
    purge_seconds: float = Field(ge=0)

    @model_validator(mode="after")
    def ordered(self):
        gap = timedelta(seconds=self.embargo_seconds)
        if not self.train_start < self.train_end < self.validation_end < self.test_end:
            raise ValueError("Require chronological train/validation/test boundaries")
        if (
            self.train_end + gap >= self.validation_end
            or self.validation_end + gap >= self.test_end
        ):
            raise ValueError("Embargo consumes validation/test window")
        return self


def chronological_folds(
    start,
    *,
    training: timedelta,
    validation: timedelta,
    testing: timedelta,
    step: timedelta,
    count: int,
    expanding: bool,
    embargo: timedelta,
    purge: timedelta,
):
    if count <= 0 or min(training, validation, testing, step) <= timedelta(0):
        raise ValueError("Positive chronological window sizes required")
    result = []
    for n in range(count):
        train_start = start if expanding else start + step * n
        train_end = start + training + step * n
        result.append(
            Fold(
                train_start=train_start,
                train_end=train_end,
                validation_end=train_end + validation,
                test_end=train_end + validation + testing,
                embargo_seconds=embargo.total_seconds(),
                purge_seconds=purge.total_seconds(),
            )
        )
    if any(a.test_end > b.validation_end for a, b in zip(result, result[1:], strict=False)):
        raise ValueError("Out-of-sample test windows must not overlap")
    return tuple(result)


def parameter_grid(grid: dict[str, tuple[float, ...]]):
    keys = sorted(grid)
    if not keys or any(not grid[k] for k in keys):
        raise ValueError("Nonempty explicit parameter grid required")
    return tuple(
        dict(zip(keys, values, strict=True)) for values in product(*(grid[k] for k in keys))
    )


def walk_forward(
    samples: tuple[LabeledSample, ...],
    folds: tuple[Fold, ...],
    grid: dict[str, tuple[float, ...]],
    fit: Callable,
    evaluate: Callable,
):
    """fit receives only purged training samples; evaluator gets one immutable split.

    Callbacks are trusted research code, not a sandbox against malicious closures.
    No evaluator is given test observations during model/parameter selection.
    """
    if any(a.at >= b.at for a, b in zip(samples, samples[1:], strict=False)):
        raise ValueError("Samples must be strictly chronological")
    if not folds or any(
        a.test_end > b.validation_end for a, b in zip(folds, folds[1:], strict=False)
    ):
        raise ValueError("Missing/overlapping out-of-sample folds")
    results, selected_before = [], None
    for fold in folds:
        purge, embargo = (
            timedelta(seconds=fold.purge_seconds),
            timedelta(seconds=fold.embargo_seconds),
        )

        def window(start, end, purge=purge):
            return tuple(
                s
                for s in samples
                if start <= s.at < end - purge
                and s.label_end < end - purge
                and s.available_at < end - purge
            )

        train = window(fold.train_start, fold.train_end)
        validation = window(fold.train_end + embargo, fold.validation_end)
        test = window(fold.validation_end + embargo, fold.test_end)
        if not train or not validation or not test:
            raise ValueError("Empty split after label purging/embargo")
        trials = []
        for parameters in parameter_grid(grid):
            fitted = fit(train, dict(parameters))
            train_score = float(evaluate(fitted, train))
            validation_score = float(evaluate(fitted, validation))
            if not np.isfinite(train_score) or not np.isfinite(validation_score):
                raise ValueError("Nonfinite optimization score")
            trials.append(
                (validation_score, fingerprint(parameters), parameters, train_score, fitted)
            )
        best = sorted(trials, key=lambda t: (-t[0], t[1]))[0]
        score, _, params, in_sample, fitted = best
        # Frozen selected model; never refit with or optimize against test outcomes.
        out_sample = float(evaluate(fitted, test))
        if not np.isfinite(out_sample):
            raise ValueError("Nonfinite out-of-sample score")
        flags = []
        if selected_before is not None and selected_before != params:
            flags.append("selected_parameters_changed")
        if out_sample < score:
            flags.append("out_of_sample_degradation")
        if len(trials) > len(validation):
            flags.append("many_trials_relative_to_validation_samples")
        results.append(
            {
                "fold": fold.model_dump(mode="json"),
                "parameters": params,
                "in_sample": {"training_score": in_sample, "validation_score": score},
                "out_of_sample": {"score": out_sample, "samples": len(test)},
                "trials": [
                    {"parameters": t[2], "training_score": t[3], "validation_score": t[0]}
                    for t in trials
                ],
                "flags": flags,
                "sample_counts": [len(train), len(validation), len(test)],
            }
        )
        selected_before = params
    return tuple(results)


class MonteCarloConfig(Record):
    seed: int = Field(ge=0)
    simulations: int = Field(ge=1, le=100000)
    horizon: int = Field(ge=1, le=10000)
    block_size: int = Field(ge=1)
    starting_capital: float = Field(gt=0)
    capital_floor: float = Field(ge=0)
    method: str = "block_bootstrap_returns"

    @model_validator(mode="after")
    def supported(self):
        if self.method not in {"block_bootstrap_returns", "resample_trade_pnl"}:
            raise ValueError("Unsupported Monte Carlo method")
        if self.simulations * self.horizon > 10_000_000 or self.block_size > self.horizon:
            raise ValueError("Simulation memory envelope exceeded")
        return self


def monte_carlo(
    observations: tuple[float, ...], cfg: MonteCarloConfig, *, adverse_return_shock: float = 0
):
    values = np.asarray(observations, dtype=float)
    if len(values) < max(3, cfg.block_size) or not np.isfinite(values).all():
        raise ValueError("Insufficient finite observations for block size")
    if (
        not np.isfinite(adverse_return_shock)
        or adverse_return_shock > 0
        or adverse_return_shock <= -1
    ):
        raise ValueError("Adverse one-time return shock must be in (-1,0]")
    if cfg.method == "block_bootstrap_returns" and (values <= -1).any():
        raise ValueError("Simple returns must exceed -100%")
    rng = np.random.default_rng(cfg.seed)
    terminals, drawdowns, breached = [], [], 0
    for _ in range(cfg.simulations):
        sample = []
        while len(sample) < cfg.horizon:
            start = int(rng.integers(0, len(values) - cfg.block_size + 1))
            sample.extend(values[start : start + cfg.block_size])
        sample = np.asarray(sample[: cfg.horizon])
        initial = cfg.starting_capital
        shocked = initial * (1 + adverse_return_shock)
        if cfg.method == "resample_trade_pnl":
            path = shocked + np.cumsum(sample)
            # Capital exhaustion is absorbing; later trades cannot revive insolvency.
            zero = np.flatnonzero(path <= 0)
            if len(zero):
                path[zero[0] :] = 0
        else:
            path = shocked * np.cumprod(1 + sample)
        path = np.concatenate(([initial, shocked], path))
        dd = 1 - path / np.maximum.accumulate(path)
        terminals.append(float(path[-1]))
        drawdowns.append(float(dd.max()))
        breached += bool(np.any(path < cfg.capital_floor))

    def percentiles(x):
        return {f"P{p}": float(np.percentile(x, p)) for p in (5, 25, 50, 75, 95)}

    return {
        "config": cfg.model_dump(mode="json"),
        "input_id": fingerprint(list(observations)),
        "terminal_capital": percentiles(terminals),
        "maximum_drawdown": percentiles(drawdowns),
        "capital_breach_probability": breached / cfg.simulations,
        "adverse_return_shock": adverse_return_shock,
        "limitations": [
            "Empirical resampling is not a calibrated future distribution",
            "Block length and historical selection materially affect results",
            "No new tail states or option assignment paths are generated",
        ],
    }
