"""Small long-only hypothetical allocations constrained by explicit risk limits."""

from typing import Literal

import numpy as np
from pydantic import AwareDatetime, Field, model_validator
from scipy.optimize import linprog, minimize

from quant_lab.data.models import Record
from quant_lab.execution.domain import RiskLimits


class AllocationRequest(Record):
    symbols: tuple[str, ...] = Field(min_length=2, max_length=20)
    returns: tuple[tuple[float, ...], ...] = Field(min_length=30, max_length=500)
    observation_times: tuple[AwareDatetime, ...]
    availability_times: tuple[AwareDatetime, ...]
    training_end: AwareDatetime
    sectors: tuple[str, ...]
    sector_caps: dict[str, float] = Field(min_length=1, max_length=20)
    previous_weights: tuple[float, ...]
    minimum_weights: tuple[float, ...]
    maximum_weights: tuple[float, ...]
    liquidity_caps: tuple[float, ...]
    invested_fraction: float = Field(gt=0, le=1)
    maximum_turnover: float = Field(ge=0, le=2)
    capital: float = Field(gt=0)
    existing_reserved_risk: float = Field(ge=0)
    risk_limits: RiskLimits | None
    method: Literal["equal_weight", "minimum_variance", "mean_variance", "cvar"]
    covariance_shrinkage: float = Field(ge=0, le=1)
    risk_aversion: float = Field(gt=0, le=1000000)
    transaction_cost_bps: float = Field(ge=0, le=1000)
    cvar_confidence: float = Field(gt=0.5, lt=1)

    @model_validator(mode="after")
    def inputs(self):
        n = len(self.symbols)
        if len(set(self.symbols)) != n or any(len(row) != n for row in self.returns):
            raise ValueError("Allocation matrix requires unique co-identified assets")
        if any(
            len(row) != n
            for row in (
                self.sectors,
                self.previous_weights,
                self.minimum_weights,
                self.maximum_weights,
                self.liquidity_caps,
            )
        ):
            raise ValueError("Allocation constraint dimension mismatch")
        if len(self.observation_times) != len(self.returns) or len(self.availability_times) != len(
            self.returns
        ):
            raise ValueError(
                "Every return vector requires an explicit observation/availability time"
            )
        if any(
            a >= b for a, b in zip(self.observation_times, self.observation_times[1:], strict=False)
        ):
            raise ValueError("Allocation history must be chronological")
        if any(
            not observed <= available <= self.training_end
            for observed, available in zip(
                self.observation_times, self.availability_times, strict=True
            )
        ):
            raise ValueError("Allocation inputs contain information after the training cutoff")
        if (
            not set(self.sectors) <= self.sector_caps.keys()
            or any(not 0 <= c <= 1 for c in self.sector_caps.values())
            or any(
                not 0 <= w <= 1
                for row in (
                    self.previous_weights,
                    self.minimum_weights,
                    self.maximum_weights,
                    self.liquidity_caps,
                )
                for w in row
            )
        ):
            raise ValueError("Explicit nonnegative bounded weights and sector caps required")
        if sum(self.previous_weights) > 1 + 1e-9 or min(min(row) for row in self.returns) <= -1:
            raise ValueError("Long-only unlevered history and previous weights required")
        return self


def allocate(request: AllocationRequest):
    q = AllocationRequest.model_validate_json(request.model_dump_json())
    limits = q.risk_limits
    if limits is None:
        raise ValueError("Allocation risk defaults to deny")
    n, observations = len(q.symbols), len(q.returns)
    if n > limits.maximum_open_positions:
        raise ValueError("Research universe exceeds the hard open-position limit")
    if (
        q.capital * q.invested_fraction + q.existing_reserved_risk > limits.maximum_portfolio_risk
        or q.capital * (1 - q.invested_fraction) < limits.minimum_buying_power
    ):
        raise ValueError("Capital allocation exceeds the shared risk/cash envelope")
    upper = np.minimum(q.maximum_weights, q.liquidity_caps)
    upper = np.minimum(
        upper,
        min(
            limits.maximum_loss_per_trade,
            limits.maximum_underlying_notional,
            limits.maximum_strategy_allocation,
        )
        / q.capital,
    )
    lower, previous = np.array(q.minimum_weights), np.array(q.previous_weights)
    if (
        np.any(lower > upper)
        or np.sum(lower) > q.invested_fraction
        or np.sum(upper) < q.invested_fraction
    ):
        raise ValueError("Infeasible hard position constraints")
    returns = np.array(q.returns)
    raw = np.atleast_2d(np.cov(returns, rowvar=False, ddof=1))
    covariance = (1 - q.covariance_shrinkage) * raw + q.covariance_shrinkage * np.diag(np.diag(raw))
    means = returns.mean(axis=0)
    sectors = [
        (np.array([s == sector for s in q.sectors], dtype=float), cap)
        for sector, cap in sorted(q.sector_caps.items())
    ]
    # Feasibility and CVaR both use explicit linear turnover auxiliaries.
    size = 2 * n
    constraints, rhs = [], []
    for selector, cap in sectors:
        constraints.append(np.r_[selector, np.zeros(n)])
        rhs.append(cap)
    for i in range(n):
        row = np.zeros(size)
        row[i], row[n + i] = 1, -1
        constraints.append(row.copy())
        rhs.append(previous[i])
        row[i] = -1
        constraints.append(row.copy())
        rhs.append(-previous[i])
    constraints.append(np.r_[np.zeros(n), np.ones(n)])
    rhs.append(q.maximum_turnover)
    equality = np.r_[np.ones(n), np.zeros(n)].reshape(1, -1)
    bounds = [*zip(lower, upper, strict=True), *((0, None) for _ in range(n))]
    feasible = linprog(
        np.zeros(size),
        A_ub=constraints,
        b_ub=rhs,
        A_eq=equality,
        b_eq=[q.invested_fraction],
        bounds=bounds,
        method="highs",
    )
    if not feasible.success:
        raise ValueError("No allocation satisfies the hard exposure and turnover constraints")
    cost_rate = q.transaction_cost_bps / 10000
    if q.method == "equal_weight":
        weights = np.full(n, q.invested_fraction / n)
        solver = "equal-weight benchmark checked against all hard constraints"
    elif q.method == "cvar":
        # [w, turnover auxiliaries, tail threshold, tail excess per observation]
        total = size + 1 + observations
        c = np.r_[
            np.zeros(n),
            np.full(n, cost_rate),
            1,
            np.full(observations, 1 / ((1 - q.cvar_confidence) * observations)),
        ]
        a = [np.r_[row, np.zeros(1 + observations)] for row in constraints]
        b = list(rhs)
        for index, observed in enumerate(returns):
            row = np.zeros(total)
            row[:n], row[size], row[size + 1 + index] = -observed, -1, -1
            a.append(row)
            b.append(0)
        result = linprog(
            c,
            A_ub=a,
            b_ub=b,
            A_eq=np.c_[equality, np.zeros((1, 1 + observations))],
            b_eq=[q.invested_fraction],
            bounds=bounds + [(None, None)] + [(0, None)] * observations,
            method="highs",
        )
        if not result.success:
            raise ValueError("CVaR solver failed without a feasible candidate")
        weights, solver = result.x[:n], "SciPy HiGHS historical scenario CVaR"
    else:

        def objective(w):
            variance = w @ covariance @ w
            cost = cost_rate * np.abs(w - previous).sum()
            return (
                float(variance + cost)
                if q.method == "minimum_variance"
                else float(q.risk_aversion * variance - means @ w + cost)
            )

        conditions = [
            {"type": "eq", "fun": lambda w: w.sum() - q.invested_fraction},
            {"type": "ineq", "fun": lambda w: q.maximum_turnover - np.abs(w - previous).sum()},
        ]
        conditions.extend(
            {"type": "ineq", "fun": lambda w, s=s, c=c: c - s @ w} for s, c in sectors
        )
        result = minimize(
            objective,
            feasible.x[:n],
            method="SLSQP",
            bounds=list(zip(lower, upper, strict=True)),
            constraints=conditions,
            options={"maxiter": 500, "ftol": 1e-12},
        )
        if not result.success:
            raise ValueError("Constrained solver did not converge; no allocation published")
        weights, solver = result.x, "SciPy SLSQP"
    turnover = float(np.abs(weights - previous).sum())
    violations = []
    if (
        np.any(weights < lower - 1e-7)
        or np.any(weights > upper + 1e-7)
        or abs(weights.sum() - q.invested_fraction) > 1e-7
        or turnover > q.maximum_turnover + 1e-7
        or any(s @ weights > c + 1e-7 for s, c in sectors)
    ):
        violations.append("solver_candidate_violates_hard_constraint")
    if violations:
        raise ValueError("Candidate failed independent constraint verification")
    losses = -(returns @ weights)
    threshold = float(np.quantile(losses, q.cvar_confidence))
    variance = float(weights @ covariance @ weights)
    return {
        "method": q.method,
        "solver": solver,
        "weights": dict(zip(q.symbols, weights.tolist(), strict=True)),
        "cash_fraction": float(1 - weights.sum()),
        "turnover": turnover,
        "estimated_transaction_cost": q.capital * cost_rate * turnover,
        "sample_expected_return_per_period": float(means @ weights),
        "variance_per_period": variance,
        "variance_contributions": (weights * (covariance @ weights)).tolist(),
        "covariance": covariance.tolist(),
        "historical_var": threshold,
        "historical_tail_mean": float(losses[losses >= threshold].mean()),
        "constraint_violations": violations,
        "configuration": q.model_dump(mode="json"),
        "warnings": [
            "Hypothetical long-only allocation, not an order or risk approval",
            "Sample means/covariance and historical CVaR are estimates, not forecasts",
            "Full notional loss reserves conservatively reuse existing risk ceilings",
            "Borrow, leverage, margin, derivatives and correlated cash are unsupported",
        ],
        "execution_eligible": False,
    }
