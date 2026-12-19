"""American valuation extension contract; QuantLib is intentionally optional."""

from typing import Protocol

from pydantic import AwareDatetime, Field

from quant_lab.data.models import Record
from quant_lab.models.pricing.european import ModelInputs


class CashDividend(Record):
    ex_date: AwareDatetime
    amount: float = Field(ge=0)
    observed_at: AwareDatetime


class AmericanPricer(Protocol):
    """Future QuantLib engine requires exercise window, dividend schedule and mesh tests.

    FdBlackScholesVanillaEngine is a candidate; no European price is relabeled American.
    QuantLib evaluation-date/global state must be isolated and restored by an implementation.
    """

    def price(
        self,
        inputs: ModelInputs,
        exercise_start: AwareDatetime,
        dividends: tuple[CashDividend, ...],
    ) -> float: ...
