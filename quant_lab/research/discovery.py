"""Finite typed rule discovery on the existing registry and strict replay engine."""

import time
from datetime import timedelta
from typing import Literal

import numpy as np
from pydantic import Field

from quant_lab.backtests.replay import Replay, ReplayPolicy, ResearchLeg, ResearchOrder
from quant_lab.backtests.validation import Fold
from quant_lab.data.models import Record
from quant_lab.execution.domain import fingerprint
from quant_lab.research.datasets import FeatureConfig, FeatureID, build_features
from quant_lab.strategies.registry import StrategyRegistry


class RuleCandidate(Record):
    strategy_id: str = Field(min_length=1, max_length=60)
    legs: tuple[ResearchLeg, ...] = Field(min_length=1, max_length=4)
    feature: FeatureID
    comparison: Literal["ge", "le"]
    threshold: float
    holding_steps: int = Field(ge=1, le=100, strict=True)
    packages: int = Field(ge=1, le=100, strict=True)
    maximum_entry_cash_per_package: float = Field(ge=-1000000, le=1000000)
    maximum_exit_cash_per_package: float = Field(ge=-1000000, le=1000000)


class DiscoveryPlan(Record):
    hypothesis: str = Field(min_length=1, max_length=2000)
    features: FeatureConfig
    fold: Fold
    # All candidates share this immutable hard risk policy; it is never searched.
    policy: ReplayPolicy
    candidates: tuple[RuleCandidate, ...] = Field(min_length=1, max_length=20)
    maximum_trials: int = Field(ge=1, le=20, strict=True)
    search: Literal["grid", "random"] = "grid"
    seed: int = Field(ge=0, le=2**32 - 1, strict=True)
    minimum_closed_trades: int = Field(default=5, ge=1, le=100)
    maximum_missing_fraction: float = Field(default=0, ge=0, le=0.1)
    evaluate_test: bool = False
    acknowledge_reused_holdout: bool = False


def _evaluate_rule(data, policy, candidate, frame, timestamps, minimum_trades, maximum_missing):
    if len(timestamps) < candidate.holding_steps + 5:
        raise ValueError("insufficient_window_for_delayed_fills")
    replay = Replay(data, policy)
    index = frame.config.features.index(candidate.feature)
    values = {r.at: r.values[index] for r in frame.rows}
    missing = sum(values[t] is None for t in timestamps)
    if missing / len(timestamps) > maximum_missing:
        raise ValueError("missing_signal_data")
    opened = {}
    for number, at in enumerate(timestamps):
        replay.step(at)
        for key, lot in tuple(replay.lots.items()):
            opened.setdefault(key, number)
            closing = any(o.target == key for o, _ in replay.pending.values())
            if number - opened[key] >= candidate.holding_steps and not closing:
                replay.submit(
                    ResearchOrder(
                        order_id=f"exit-{number}",
                        strategy_id=candidate.strategy_id,
                        legs=lot.remaining,
                        packages=lot.order.packages,
                        created_at=at,
                        action="close",
                        target=key,
                        maximum_cash_outlay_per_package=candidate.maximum_exit_cash_per_package,
                        rationale="Typed research holding-period exit",
                    ),
                    at,
                )
        value = values[at]
        condition = value is not None and (
            value >= candidate.threshold
            if candidate.comparison == "ge"
            else value <= candidate.threshold
        )
        if (
            condition
            and not replay.lots
            and not replay.pending
            and (number < len(timestamps) - candidate.holding_steps - 3)
        ):
            replay.submit(
                ResearchOrder(
                    order_id=f"entry-{number}",
                    strategy_id=candidate.strategy_id,
                    legs=candidate.legs,
                    packages=candidate.packages,
                    created_at=at,
                    maximum_cash_outlay_per_package=candidate.maximum_entry_cash_per_package,
                    rationale="Typed point-in-time feature threshold",
                ),
                at,
            )
    result = replay.result()
    risk_rejections = sum(j.get("kind") == "risk_rejection" for j in result.journal)
    if risk_rejections or result.open_lots or result.pending_orders:
        raise ValueError("risk_rejection_or_unresolved_positions")
    if len(result.trades) < minimum_trades:
        raise ValueError("insufficient_closed_trades")
    equity = np.array([p.equity for p in result.equity])
    drawdown = float(np.max(1 - equity / np.maximum.accumulate(equity)))
    if drawdown > policy.maximum_drawdown_fraction:
        raise ValueError("hard_drawdown_limit")
    net = float(equity[-1] / equity[0] - 1)
    fees = float(sum(float(j.get("fees", 0)) for j in result.journal))
    return {
        "net_return": net,
        "maximum_drawdown": drawdown,
        "fees": fees,
        "closed_trades": len(result.trades),
        "run_id": result.run_id,
        "missing_signals": missing,
        "risk_rejections": risk_rejections,
        "objective": net - drawdown - fees / policy.starting_capital,
    }


def discover(data, plan: DiscoveryPlan):
    plan = DiscoveryPlan.model_validate_json(plan.model_dump_json())
    registry = {d.strategy_id for d in StrategyRegistry.load().definitions}
    candidates = list(plan.candidates)
    if plan.search == "random":
        np.random.default_rng(plan.seed).shuffle(candidates)
    end = plan.fold.test_end if plan.evaluate_test else plan.fold.validation_end
    config = plan.features.model_copy(
        update={"timestamps": tuple(t for t in plan.features.timestamps if t < end)}
    )
    frame = build_features(data, config)
    f = plan.fold
    purge, embargo = timedelta(seconds=f.purge_seconds), timedelta(seconds=f.embargo_seconds)
    clocks = [
        tuple(t for t in config.timestamps if start <= t < stop - purge)
        for start, stop in (
            (f.train_start, f.train_end),
            (f.train_end + embargo, f.validation_end),
            (f.validation_end + embargo, f.test_end),
        )
    ]
    trials = []
    for candidate in candidates[: plan.maximum_trials]:
        trial = {
            "trial_id": fingerprint(candidate),
            "configuration": candidate.model_dump(mode="json"),
        }
        started = time.perf_counter()
        try:
            if candidate.strategy_id not in registry or candidate.feature not in config.features:
                raise ValueError("unsupported_registry_family_or_feature")
            training, validation = [
                _evaluate_rule(
                    data,
                    plan.policy,
                    candidate,
                    frame,
                    clock,
                    plan.minimum_closed_trades,
                    plan.maximum_missing_fraction,
                )
                for clock in clocks[:2]
            ]
            trial.update(status="evaluated", training=training, validation=validation)
        except ValueError as exc:
            trial.update(status="rejected", rejection_reason=str(exc))
        trial["duration_seconds"] = time.perf_counter() - started
        trials.append(trial)
    valid = [t for t in trials if t["status"] == "evaluated"]
    pareto = []
    for trial in valid:
        a = trial["validation"]
        if not any(
            (b := other["validation"])["net_return"] >= a["net_return"]
            and b["maximum_drawdown"] <= a["maximum_drawdown"]
            and b["fees"] <= a["fees"]
            and (
                b["net_return"] > a["net_return"]
                or b["maximum_drawdown"] < a["maximum_drawdown"]
                or b["fees"] < a["fees"]
            )
            for other in valid
        ):
            pareto.append(trial["trial_id"])
    selected = (
        max(valid, key=lambda t: (t["validation"]["objective"], t["trial_id"])) if valid else None
    )
    test = None
    if selected and plan.evaluate_test:
        try:
            test = _evaluate_rule(
                data,
                plan.policy,
                RuleCandidate.model_validate(selected["configuration"]),
                frame,
                clocks[2],
                plan.minimum_closed_trades,
                plan.maximum_missing_fraction,
            )
        except ValueError as exc:
            test = {"status": "rejected", "reason": str(exc)}
    return {
        "state": "evaluated" if selected else "rejected",
        "plan": plan.model_dump(mode="json"),
        "dataset_id": data.dataset_id,
        "feature_frame_id": frame.frame_id,
        "trials": trials,
        "pareto_trials": pareto,
        "selected_trial": selected["trial_id"] if selected else None,
        "out_of_sample": test,
        "robustness": {
            "passed": False,
            "reasons": [
                "Independent cross-asset, cost-sensitivity and forward qualification required",
                "Registry definitions remain draft and independent risk approval is absent",
            ],
        },
        "warnings": [
            "Pareto set compares return/drawdown/fees on selection data",
            "No statistical significance or untouched cross-process holdout is inferred",
            "Window boundaries restart cash and require all lots to close on real quotes",
        ],
        "execution_eligible": False,
    }
