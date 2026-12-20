"""Serializable account, portfolio, market and order boundaries for deterministic risk."""

import hashlib
import json
from datetime import date
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from quant_lab.data.models import OptionChain, Record, UnderlyingPrice
from quant_lab.models.pricing.european import GreekExposure, ModelInputs
from quant_lab.strategies.construction import PositiveInt, StrategyProposal

Environment = Literal["synthetic_offline", "historical_backtest", "alpaca_paper"]


def canonical(value) -> str:
    if isinstance(value, Record):
        value = value.model_dump(mode="json")
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def fingerprint(value) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class AccountState(Record):
    account_key: str = Field(min_length=1)
    environment: Environment
    observed_at: AwareDatetime
    equity: float = Field(gt=0)
    cash: float
    buying_power: float | None = Field(default=None, ge=0)
    options_buying_power: float | None = Field(default=None, ge=0)
    day_start_equity: float | None = Field(default=None, gt=0)
    high_water_equity: float | None = Field(default=None, gt=0)
    realized_pnl: float | None = None
    unrealized_pnl: float | None = None
    margin_used: float | None = Field(default=None, ge=0)
    external_flows_since_day_start: float | None = None
    trading_blocked: bool | None = None
    options_trading_level: int | None = Field(default=None, ge=0, le=3)


class OrderIntent(Record):
    intent_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    action: Literal["open", "add", "reduce", "close"]
    target_lot_id: str | None = None
    proposal: StrategyProposal
    limit_price: float
    fee_per_contract: float = Field(ge=0)
    created_at: AwareDatetime
    strategy_version: str
    rationale: str = Field(min_length=1)

    @model_validator(mode="after")
    def target_and_price(self):
        if (self.action == "open") != (self.target_lot_id is None):
            raise ValueError("Open has no target; every adjustment requires an identified lot")
        if (
            self.limit_price == 0
            or abs(self.limit_price * 100 - round(self.limit_price * 100)) > 1e-7
        ):
            raise ValueError("Require nonzero signed limit price in cents")
        return self


class ManagedLot(Record):
    lot_id: str
    proposal: StrategyProposal
    strategy_version: str
    originating_order_ids: tuple[str, ...] = Field(min_length=1)
    reserved_risk: float = Field(ge=0)
    allocated_capital: float = Field(ge=0)
    signed_cost_basis: float
    realized_pnl: float | None
    unrealized_pnl: float | None
    greeks_per_package: GreekExposure | None
    greeks_observed_at: AwareDatetime | None
    cost_basis_status: Literal["estimated_with_fees", "broker_fill_excluding_unknown_fees"] = (
        "estimated_with_fees"
    )


class PendingReservation(Record):
    client_order_id: str
    intent: OrderIntent
    reserved_risk: float = Field(ge=0)
    reserved_capital: float = Field(ge=0)


class BrokerPosition(Record):
    symbol: str
    signed_quantity: float
    cost_basis: float | None = None
    unrealized_pnl: float | None = None


class PortfolioState(Record):
    account_key: str
    environment: Environment
    observed_at: AwareDatetime
    lots: tuple[ManagedLot, ...]
    pending: tuple[PendingReservation, ...]
    broker_positions: tuple[BrokerPosition, ...]
    reconciled: bool
    reconciliation_issues: tuple[str, ...] = ()

    @model_validator(mode="after")
    def unique(self):
        if len({lot.lot_id for lot in self.lots}) != len(self.lots):
            raise ValueError("Duplicate managed lot")
        if len({p.client_order_id for p in self.pending}) != len(self.pending):
            raise ValueError("Duplicate pending order")
        return self


class GreekObservation(Record):
    greeks: GreekExposure
    observed_at: AwareDatetime
    source: Literal["local_model", "provider_normalized"]
    units: Literal["per_share_theta_day_vega_rho_per_pct"]
    model_inputs: ModelInputs | None = None


class SessionState(Record):
    observed_at: AwareDatetime
    opens_at: AwareDatetime | None
    closes_at: AwareDatetime | None
    expiry_cutoffs: dict[date, AwareDatetime]
    broker_is_open: bool | None = None
    source: Literal["NYSE_calendar", "broker_and_NYSE_calendar"]


class MarketState(Record):
    chain: OptionChain
    greeks_by_symbol: dict[str, GreekObservation]
    session: SessionState
    underlying_prices: dict[str, UnderlyingPrice] = Field(default_factory=dict)
    additional_chains: tuple[OptionChain, ...] = ()

    @model_validator(mode="after")
    def unique_universes(self):
        names = [self.chain.underlying, *(c.underlying for c in self.additional_chains)]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate underlying chain in market snapshot")
        if any(symbol != point.symbol for symbol, point in self.underlying_prices.items()):
            raise ValueError("Underlying price identity mismatch")
        return self

    def rows(self):
        return {
            row.contract.symbol: row
            for chain in (self.chain, *self.additional_chains)
            for row in chain.observations
        }

    def price_for(self, symbol):
        explicit = self.underlying_prices.get(symbol)
        if explicit is not None:
            return explicit
        return next(
            (
                chain.underlying_price
                for chain in (self.chain, *self.additional_chains)
                if chain.underlying == symbol
            ),
            None,
        )


class RiskLimits(Record):
    maximum_loss_per_trade: float = Field(gt=0)
    maximum_portfolio_risk: float = Field(gt=0)
    maximum_strategy_allocation: float = Field(gt=0)
    maximum_underlying_notional: float = Field(gt=0)
    maximum_daily_loss: float = Field(gt=0)
    maximum_drawdown_fraction: float = Field(gt=0, le=1)
    maximum_open_positions: PositiveInt
    maximum_contract_quantity: PositiveInt
    minimum_buying_power: float = Field(ge=0)
    maximum_snapshot_age: float = Field(gt=0)
    maximum_quote_age: float = Field(gt=0)
    maximum_spread: float = Field(gt=0)
    maximum_expiration_risk_fraction: float = Field(gt=0, le=1)
    maximum_abs_dollar_delta: float = Field(gt=0)
    maximum_abs_dollar_gamma: float = Field(gt=0)
    maximum_abs_theta: float = Field(gt=0)
    maximum_abs_vega: float = Field(gt=0)
    maximum_abs_rho: float = Field(gt=0)
    maximum_analytics_age: float = Field(gt=0)
    maximum_liquidity_age_sessions: int = Field(ge=0, le=10)
    minimum_open_interest: int | None = Field(default=None, ge=0)
    minimum_volume: int | None = Field(default=None, ge=0)
    cutoff_buffer_seconds: float = Field(ge=0)
    approval_ttl_seconds: float = Field(gt=0, le=60)
    allow_indicative_paper_plumbing: bool


class RiskAssessment(Record):
    approved: bool
    reasons: tuple[str, ...]
    intent_fingerprint: str
    binding: str
    context_fingerprint: str
    assessed_at: AwareDatetime
    expires_at: AwareDatetime
    maximum_loss: float | None
    reserved_capital: float | None
    client_order_id: str
    projected_portfolio: PortfolioState | None = None
    purpose: Literal["offline_simulation_or_dry_run_only"] = "offline_simulation_or_dry_run_only"


def client_order_id(account: AccountState, intent: OrderIntent) -> str:
    key = fingerprint(
        {
            "account": account.account_key,
            "environment": account.environment,
            "intent": intent.intent_id,
        }
    )
    return "qp-" + key[:40]
