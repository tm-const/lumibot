"""Cross-sectional diagnostics on explicitly dated supplied factors and outcomes."""

from collections import defaultdict

import numpy as np
from pydantic import AwareDatetime, Field, model_validator
from scipy.stats import rankdata, spearmanr

from quant_lab.data.models import Record


class FactorObservation(Record):
    symbol: str = Field(min_length=1, max_length=40)
    at: AwareDatetime
    available_at: AwareDatetime
    value: float | None
    future_return: float | None
    outcome_available_at: AwareDatetime | None

    @model_validator(mode="after")
    def availability(self):
        if self.available_at > self.at:
            raise ValueError("Factor inputs must be known at their decision time")
        if self.future_return is not None and (
            self.outcome_available_at is None or self.outcome_available_at <= self.at
        ):
            raise ValueError("Retrospective returns require a later availability timestamp")
        return self


class FactorRequest(Record):
    observations: tuple[FactorObservation, ...] = Field(min_length=3, max_length=2000)
    evaluation_as_of: AwareDatetime
    universe_policy: str = Field(min_length=1, max_length=200)
    methodology: str = Field(min_length=1, max_length=500)


def factor_research(request: FactorRequest):
    q = FactorRequest.model_validate_json(request.model_dump_json())
    groups, seen = defaultdict(list), set()
    for row in q.observations:
        key = row.at, row.symbol
        if key in seen or row.at > q.evaluation_as_of:
            raise ValueError("Duplicate or future factor observation")
        seen.add(key)
        groups[row.at].append(row)
    reports = []
    for at, rows in sorted(groups.items()):
        usable = [r for r in rows if r.value is not None]
        values = np.array([r.value for r in usable])
        nonconstant = len(values) >= 3 and np.std(values) > 0
        ranks = rankdata(values, method="average") / len(values) if len(values) else []
        complete = (
            nonconstant
            and len(usable) == len(rows)
            and all(
                r.future_return is not None and r.outcome_available_at <= q.evaluation_as_of
                for r in usable
            )
        )
        future = [r.future_return for r in usable] if complete else []
        reports.append(
            {
                "at": at.isoformat(),
                "observations": len(rows),
                "missing_features": len(rows) - len(usable),
                "missing_or_unavailable_outcomes": sum(
                    r.future_return is None or r.outcome_available_at > q.evaluation_as_of
                    for r in rows
                ),
                "ranks": {r.symbol: float(rank) for r, rank in zip(usable, ranks, strict=True)},
                "z_scores": {
                    r.symbol: float((r.value - np.mean(values)) / np.std(values)) for r in usable
                }
                if nonconstant
                else {},
                "information_coefficient": float(np.corrcoef(values, future)[0, 1])
                if complete and np.std(future) > 0
                else None,
                "rank_information_coefficient": float(spearmanr(values, future).statistic)
                if complete and np.std(future) > 0
                else None,
                "quality": "complete_cross_section"
                if complete
                else "incomplete_or_constant_cross_section",
            }
        )
    return {
        "periods": reports,
        "methodology": q.methodology,
        "universe_policy": q.universe_policy,
        "warnings": [
            "No survivor removal to manufacture complete IC samples",
            "Ranks and correlations do not establish causal or executable returns",
            "Value/quality/carry require separately qualified PIT input data",
        ],
        "execution_eligible": False,
    }
