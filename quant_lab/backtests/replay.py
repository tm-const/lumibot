"""Strict research replay policies reused by offline and LumiBot lifecycle drivers.

No broker transport. Native paper orders and research fills have separate types.
"""

from datetime import datetime
from types import SimpleNamespace
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from quant_lab.backtests.metrics import EquityPoint, MetricConfig, TradeOutcome, performance
from quant_lab.data.models import Record
from quant_lab.data.processing.history import HistoricalDataset
from quant_lab.execution.domain import fingerprint
from quant_lab.risk.market import NY, session, session_age, standard_contract
from quant_lab.strategies.construction import RULES, _strike_rule
from quant_lab.strategies.registry import StrategyRegistry


class ReplayPolicy(Record):
    starting_capital: float = Field(gt=0)
    fee_per_contract: float = Field(ge=0)
    fee_per_share: float = Field(ge=0)
    slippage_per_unit: float = Field(ge=0)
    maximum_quote_age_seconds: float = Field(gt=0)
    maximum_spread_fraction: float = Field(gt=0)
    minimum_open_interest: int | None = Field(default=None, ge=0)
    minimum_volume: int | None = Field(default=None, ge=0)
    maximum_loss_per_trade: float = Field(gt=0)
    maximum_portfolio_risk: float = Field(gt=0)
    maximum_positions: int = Field(ge=1)
    maximum_underlying_fraction: float = Field(gt=0)
    maximum_sector_fraction: float = Field(gt=0)
    maximum_drawdown_fraction: float = Field(gt=0, le=1)
    minimum_cash: float = Field(ge=0)
    settlement: Literal["cash_equivalent_research", "physical"]
    cross_expiry_policy: Literal["deny", "exercise_cover_at_short_expiry"]
    early_assignment: Literal["disabled_explicit_assumption", "provided_events_only"]
    allow_synthetic: bool = False
    stop_loss_fraction: float | None = Field(default=None, gt=0)
    profit_take_fraction: float | None = Field(default=None, gt=0)
    metrics: MetricConfig
    seed: int = Field(ge=0)
    version: str = "replay-1.0"


class ResearchLeg(Record):
    symbol: str
    signed_ratio: int

    @model_validator(mode="after")
    def nonzero(self):
        if not self.signed_ratio:
            raise ValueError("Nonzero leg ratio required")
        return self


class ResearchOrder(Record):
    order_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    strategy_id: str
    legs: tuple[ResearchLeg, ...] = Field(min_length=1)
    packages: int = Field(gt=0, strict=True)
    created_at: AwareDatetime
    action: Literal["open", "close"] = "open"
    target: str | None = None
    maximum_cash_outlay_per_package: float
    rationale: str = Field(min_length=1)

    @model_validator(mode="after")
    def identity(self):
        if len({leg_item.symbol for leg_item in self.legs}) != len(self.legs):
            raise ValueError("Duplicate package legs")
        if (self.action == "close") != (self.target is not None):
            raise ValueError("Closing order requires an exact lot target")
        return self


class ReplayLot(Record):
    lot_id: str
    order: ResearchOrder
    opened_at: AwareDatetime
    remaining: tuple[ResearchLeg, ...]
    entry_cash: float
    reserve: float = Field(ge=0)
    cumulative_cash: float
    entry_fees: float


class BacktestResult(Record):
    run_id: str
    dataset_id: str
    code_version: str
    data_export_policy: Literal["local_only", "synthetic_fixture", "licensed_derived"]
    config: ReplayPolicy
    orders: tuple[ResearchOrder, ...]
    equity: tuple[EquityPoint, ...]
    trades: tuple[TradeOutcome, ...]
    journal: tuple[dict, ...]
    open_lots: tuple[ReplayLot, ...]
    performance: dict
    implementation: dict
    pending_orders: tuple[ResearchOrder, ...]
    correlation_by_underlying: dict
    exposure_history: tuple[dict, ...]
    research_only: Literal[True] = True
    execution_eligible: Literal[False] = False
    warnings: tuple[str, ...]


class _AtomicCashFills:
    """Adapter for the pinned LumiBot all-legs-or-none package fill algorithm.

    Pass cash-scaled leg prices so equity shares and option multipliers can coexist.
    Collected fills are applied to the research ledger only after the method succeeds.
    """

    def __init__(self, prices):
        self.prices, self.fills = prices, []

    def _leg_package_fill_price(self, leg):
        return self.prices[leg.symbol], "observed_replay_quote"

    def _is_option_asset(self, asset):
        return False  # Prices are already scaled cash units, no framework valuation fallback.

    def _execute_filled_order(self, *, order, price, filled_quantity, strategy):
        self.fills.append((order.symbol, price, filled_quantity, order.direction))


def atomic_package_fill(legs, prices, packages, limit):
    from quant_lab.backtests.lumibot_adapter import require_offline_framework_environment

    require_offline_framework_environment()
    from lumibot.backtesting import BacktestingBroker

    children = []
    for leg in legs:
        child = SimpleNamespace(
            symbol=leg.symbol,
            quantity=abs(leg.signed_ratio) * packages,
            direction=1 if leg.signed_ratio > 0 else -1,
            asset=None,
        )
        child.is_buy_order = lambda item=child: item.direction == 1
        children.append(child)
    # Framework normalizes by GCD. Require primitive ratios so package means one unit.
    from functools import reduce
    from math import gcd

    divisor = reduce(gcd, [abs(leg_item.signed_ratio) for leg_item in legs])
    parent = SimpleNamespace(child_orders=children, _package_net_limit=limit / divisor)
    adapter = _AtomicCashFills(prices)
    ok = BacktestingBroker._fill_package_at_net_limit(adapter, parent, None)
    if not ok:
        return None
    return sum(price * quantity * direction for _, price, quantity, direction in adapter.fills)


class Replay:
    def __init__(self, dataset: HistoricalDataset, policy: ReplayPolicy | None):
        if policy is None:
            raise ValueError("Research risk policy defaults to deny")
        self.dataset = HistoricalDataset.model_validate_json(dataset.model_dump_json())
        self.policy = ReplayPolicy.model_validate_json(policy.model_dump_json())
        if not self.policy.allow_synthetic and any(e.nature != "observed" for e in dataset.events):
            raise ValueError("Synthetic/model history requires explicit research opt-in")
        self.cash = policy.starting_capital
        self.peak = self.cash
        self.lots = {}
        self.pending = {}
        self.orders = {}
        self.journal, self.points, self.trades, self.exposures = [], [], [], []
        self.last_at = None
        self.current_equity = self.cash
        self.applied_actions = set()
        self.applied_exercises = set()
        self.registry = {d.strategy_id: d for d in StrategyRegistry.load().definitions}
        self.halted = False
        self.failed = False

    def _log(self, now, kind, **values):
        self.journal.append({"at": now.isoformat(), "kind": kind, **values})

    def _instruments(self, view):
        return {i.symbol: i for i in view.instruments}

    def _quote(self, view, symbol, *, after=None, depth=0):
        q = view.latest("quote", symbol, max_age_seconds=self.policy.maximum_quote_age_seconds)
        if q is None or (after is not None and q.event_time <= after):
            raise ValueError("missing_stale_or_not_next_event_quote")
        v = q.values
        if q.nature == "model" or (q.nature == "synthetic" and not self.policy.allow_synthetic):
            raise ValueError("nonexecutable_price_source")
        if v["bid"] <= 0 or v["ask"] <= 0 or min(v["bid_size"], v["ask_size"]) < depth:
            raise ValueError("insufficient_quote_liquidity")
        if (v["ask"] - v["bid"]) / (
            (v["ask"] + v["bid"]) / 2
        ) > self.policy.maximum_spread_fraction:
            raise ValueError("spread_limit")
        for field, minimum in (
            ("open_interest", self.policy.minimum_open_interest),
            ("volume", self.policy.minimum_volume),
        ):
            if minimum is not None and (field not in v or v[field] < minimum):
                raise ValueError("missing_or_insufficient_" + field)
            if minimum is not None:
                day = q.open_interest_date if field == "open_interest" else q.volume_date
                if day is None or not 0 <= session_age(day, view.as_of.astimezone(NY).date()) <= 1:
                    raise ValueError("missing_or_stale_" + field + "_date")
        return q

    def _structure(self, order, instruments, now):
        if any(leg_item.symbol not in instruments for leg_item in order.legs):
            raise ValueError("instrument_not_yet_available")
        info = [instruments[leg_item.symbol] for leg_item in order.legs]
        if len({i.underlying for i in info}) != 1:
            raise ValueError("package_underlying_mismatch")
        if order.strategy_id == "equity":
            if len(info) != 1 or info[0].asset_class != "equity" or order.legs[0].signed_ratio < 0:
                raise ValueError("unbounded_short_equity_not_qualified")
            return
        definition = self.registry.get(order.strategy_id)
        if definition is None or order.strategy_id == "delta_hedging":
            raise ValueError("unsupported_registry_strategy")
        actual = tuple(
            (
                i.asset_class,
                "long" if leg_item.signed_ratio > 0 else "short",
                i.contract.right if i.contract else None,
                abs(leg_item.signed_ratio),
            )
            for i, leg_item in zip(info, order.legs, strict=True)
        )
        expected = tuple(
            (leg_item.asset_class, leg_item.side, leg_item.right, leg_item.ratio)
            for leg_item in definition.legs
        )
        if actual != expected:
            raise ValueError("registry_structure_mismatch")
        options = [i for i in info if i.contract]
        view = self.dataset.view(now)
        if any(
            action.event_time >= option.available_at
            for option in options
            for action in view.series("split", option.underlying)
        ):
            raise ValueError("option_corporate_action_requires_adjusted_deliverables_adapter")
        for i in options:
            m = i.contract.metadata
            if not standard_contract(i.contract) or m.status != "active" or m.tradable is not True:
                raise ValueError("unverified_standard_option_contract")
            if now >= i.expires_at:
                raise ValueError("expired_option")
        if order.strategy_id in RULES:
            if not _strike_rule(order.strategy_id, tuple(i.contract.strike for i in info)):
                raise ValueError("invalid_strike_structure")
        if order.strategy_id == "leaps" and (options[0].expires_at - now).days < 365:
            raise ValueError("leaps_requires_one_year_tenor")
        expiries = {i.expires_at for i in options}
        if len(expiries) > 1:
            if self.policy.cross_expiry_policy != "exercise_cover_at_short_expiry":
                raise ValueError("cross_expiry_risk_policy_missing")
            if len(options) != 2 or order.strategy_id not in {"calendar_spread", "diagonal_spread"}:
                raise ValueError("cross_expiry_structure_unsupported")
            short = next(
                i for i, leg_item in zip(info, order.legs, strict=True) if leg_item.signed_ratio < 0
            )
            long = next(
                i for i, leg_item in zip(info, order.legs, strict=True) if leg_item.signed_ratio > 0
            )
            if long.expires_at <= short.expires_at:
                raise ValueError("later_long_cover_required")
            if (
                order.strategy_id == "calendar_spread"
                and long.contract.strike != short.contract.strike
            ):
                raise ValueError("calendar_requires_equal_strike")
            if (
                order.strategy_id == "diagonal_spread"
                and long.contract.strike == short.contract.strike
            ):
                raise ValueError("diagonal_requires_distinct_strikes")

    def _fees(self, legs, packages, instruments):
        return sum(
            abs(leg_item.signed_ratio)
            * packages
            * (
                self.policy.fee_per_contract
                if instruments[leg_item.symbol].contract
                else self.policy.fee_per_share
            )
            for leg_item in legs
        )

    def _risk(self, order, instruments, debit, fees):
        info = [instruments[leg_item.symbol] for leg_item in order.legs]
        options = [i for i in info if i.contract]
        if len({i.expires_at for i in options}) > 1:
            # Separate path bound under mandatory protective-long exercise at short expiry.
            # This is not a same-expiry payoff bound applied to a calendar.
            short = next(
                i for i, leg_item in zip(info, order.legs, strict=True) if leg_item.signed_ratio < 0
            )
            long = next(
                i for i, leg_item in zip(info, order.legs, strict=True) if leg_item.signed_ratio > 0
            )
            downside = (
                max(0, long.contract.strike - short.contract.strike)
                * long.multiplier
                * order.packages
            )
            return max(0, debit + fees + downside)
        knots = {0.0, *(i.contract.strike for i in options)}

        def terminal(spot):
            total = 0
            for i, leg_item in zip(info, order.legs, strict=True):
                if not i.contract:
                    value = spot
                elif i.contract.right == "call":
                    value = max(0, spot - i.contract.strike)
                else:
                    value = max(0, i.contract.strike - spot)
                total += value * i.multiplier * leg_item.signed_ratio * order.packages
            return total - debit - fees

        slope = sum(
            i.multiplier * leg_item.signed_ratio
            for i, leg_item in zip(info, order.legs, strict=True)
            if not i.contract or i.contract.right == "call"
        )
        if slope < 0:
            raise ValueError("unbounded_risk")
        return max(0, -min(terminal(s) for s in knots))

    def submit(self, order: ResearchOrder, now: datetime):
        order = ResearchOrder.model_validate_json(order.model_dump_json())
        if self.last_at != now or order.created_at != now:
            raise ValueError("Orders require the current research clock")
        if order.order_id in self.orders:
            raise ValueError("duplicate_research_order_id")
        self.orders[order.order_id] = order
        view = self.dataset.view(now)
        try:
            if self.halted and order.action == "open":
                raise ValueError("portfolio_drawdown_halt")
            if order.action == "close":
                lot = self.lots.get(order.target)
                if (
                    lot is None
                    or order.packages != lot.order.packages
                    or order.legs != lot.remaining
                ):
                    raise ValueError("exact_current_lot_required_for_close")
                if any(p[0].target == order.target for p in self.pending.values()):
                    raise ValueError("duplicate_pending_close")
                self.pending[order.order_id] = (order, 0.0)
            else:
                instruments = self._instruments(view)
                self._structure(order, instruments, now)
                if any(not view.eligible(leg_item.symbol) for leg_item in order.legs):
                    raise ValueError("outside_point_in_time_universe")
                for leg in order.legs:
                    self._quote(view, leg.symbol, depth=abs(leg.signed_ratio) * order.packages)
                fees = 2 * self._fees(order.legs, order.packages, instruments)
                debit = order.maximum_cash_outlay_per_package * order.packages
                risk = self._risk(order, instruments, debit, fees)
                self._check_capital(order, instruments, risk)
                if any(lot.order.legs == order.legs for lot in self.lots.values()) or any(
                    pending.legs == order.legs for pending, _ in self.pending.values()
                ):
                    raise ValueError("duplicate_package_exposure")
                self.pending[order.order_id] = (order, risk)
            self._log(
                now,
                "order_reserved",
                order_id=order.order_id,
                reserve=self.pending[order.order_id][1],
            )
            self._reservation_mark()
            return True
        except ValueError as exc:
            self._log(now, "risk_rejection", order_id=order.order_id, reason=str(exc))
            return False

    def _reservation_mark(self):
        if self.points:
            reserved = sum(lot.reserve for lot in self.lots.values()) + sum(
                r for _, r in self.pending.values()
            )
            self.points[-1] = self.points[-1].model_copy(update={"capital_used": reserved})
            self.exposures[-1]["reserved_capital"] = reserved
            self.exposures[-1]["buying_power"] = max(0, self.current_equity - reserved)

    def cancel(self, order_id, now, *, reason):
        if self.last_at != now or order_id not in self.pending or not reason:
            raise ValueError("Local cancellation requires current clock, pending ID and reason")
        self.pending.pop(order_id)
        self._log(now, "local_order_canceled", order_id=order_id, reason=reason)
        self._reservation_mark()

    def _check_capital(self, order, instruments, risk, *, exclude=None):
        lots = tuple(self.lots.values())
        pending = [
            (o, r) for k, (o, r) in self.pending.items() if k != exclude and o.action == "open"
        ]
        reserved = sum(leg_item.reserve for leg_item in lots) + sum(r for _, r in pending)
        if risk > self.policy.maximum_loss_per_trade:
            raise ValueError("trade_risk_limit")
        equity = self.current_equity
        if reserved + risk > min(
            self.policy.maximum_portfolio_risk, equity - self.policy.minimum_cash
        ):
            raise ValueError("portfolio_risk_or_shared_capital_limit")
        if len(lots) + len(pending) + 1 > self.policy.maximum_positions:
            raise ValueError("position_limit")
        root = instruments[order.legs[0].symbol].underlying
        sector = instruments[order.legs[0].symbol].sector
        all_reserves = [(leg_item.order, leg_item.reserve) for leg_item in lots] + pending
        for same, cap, reason in [
            (
                lambda i: i.underlying == root,
                self.policy.maximum_underlying_fraction,
                "underlying_concentration_limit",
            ),
            (
                lambda i: i.sector == sector,
                self.policy.maximum_sector_fraction,
                "sector_concentration_limit",
            ),
        ]:
            if sector is None and reason.startswith("sector"):
                raise ValueError("unknown_sector_exposure")
            total = sum(r for o, r in all_reserves if same(instruments[o.legs[0].symbol]))
            if total + risk > equity * cap:
                raise ValueError(reason)

    def _fill_pending(self, view, now):
        instruments = self._instruments(view)
        opens, closes = session(now.astimezone(NY).date())
        if opens is None or not opens <= now < closes:
            return
        # Close reservations first; entry ordering is stable by submitted identifier.
        keys = sorted(self.pending, key=lambda k: (self.pending[k][0].action != "close", k))
        for key in keys:
            order, reserve = self.pending[key]
            try:
                if now <= order.created_at:
                    continue
                if order.action == "open":
                    self._structure(order, instruments, now)
                    if self.halted or any(
                        not view.eligible(leg_item.symbol) for leg_item in order.legs
                    ):
                        raise ValueError("halted_or_delisted")
                    self._check_capital(order, instruments, reserve, exclude=key)
                elif order.target not in self.lots:
                    raise ValueError("closing_target_no_longer_open")
                prices = {}
                direction = -1 if order.action == "close" else 1
                effective = tuple(
                    leg_item.model_copy(update={"signed_ratio": leg_item.signed_ratio * direction})
                    for leg_item in order.legs
                )
                for leg in effective:
                    q = self._quote(
                        view,
                        leg.symbol,
                        after=order.created_at,
                        depth=abs(leg.signed_ratio) * order.packages,
                    )
                    price = (
                        q.values["ask"] + self.policy.slippage_per_unit
                        if leg.signed_ratio > 0
                        else max(0, q.values["bid"] - self.policy.slippage_per_unit)
                    )
                    prices[leg.symbol] = price * instruments[leg.symbol].multiplier
                cash = atomic_package_fill(
                    effective, prices, order.packages, order.maximum_cash_outlay_per_package
                )
                if cash is None:
                    self._log(now, "unfilled_limit", order_id=key)
                    continue
                fees = self._fees(effective, order.packages, instruments)
                if order.action == "open":
                    actual_risk = self._risk(order, instruments, cash, 2 * fees)
                    self._check_capital(order, instruments, actual_risk, exclude=key)
                    if self.cash - cash - fees < self.policy.minimum_cash:
                        raise ValueError("cash_or_collateral_limit")
                    self.lots[key] = ReplayLot(
                        lot_id=key,
                        order=order,
                        opened_at=now,
                        remaining=order.legs,
                        entry_cash=cash + fees,
                        cumulative_cash=-cash - fees,
                        reserve=actual_risk,
                        entry_fees=fees,
                    )
                else:
                    lot = self.lots.pop(order.target)
                    self.trades.append(
                        TradeOutcome(
                            opened_at=lot.opened_at,
                            closed_at=now,
                            net_pnl=lot.cumulative_cash - cash - fees,
                            strategy_id=lot.order.strategy_id,
                            lot_id=lot.lot_id,
                        )
                    )
                self.cash -= cash + fees
                self.pending.pop(key)
                self._log(
                    now,
                    "package_fill",
                    order_id=key,
                    cash_outlay=cash,
                    fees=fees,
                    prices_cash_per_unit=prices,
                    source="LumiBot_atomic_package_algorithm",
                )
            except ValueError as exc:
                reason = str(exc)
                if reason in {
                    "missing_stale_or_not_next_event_quote",
                    "insufficient_quote_liquidity",
                }:
                    self._log(now, "unfilled_missing_quote", order_id=key, reason=reason)
                else:
                    self.pending.pop(key)
                    self._log(now, "risk_rejection", order_id=key, reason=reason)

    def _actions(self, view, now):
        info = self._instruments(view)
        for event in view.events:
            if (
                event.kind not in {"dividend", "split"}
                or fingerprint(event) in self.applied_actions
            ):
                continue
            self.applied_actions.add(fingerprint(event))
            # Later corrections to an already-effective action cannot be replayed silently.
            previous = [
                j
                for j in self.journal
                if j["kind"] == "corporate_action"
                and j["symbol"] == event.symbol
                and j["event_time"] == event.event_time.isoformat()
            ]
            if previous:
                raise ValueError("corporate_action_correction_requires_explicit_restatement")
            for key, lot in tuple(self.lots.items()):
                if lot.opened_at >= event.event_time:
                    continue
                if event.kind == "split" and any(
                    info[leg_item.symbol].underlying == event.symbol
                    and info[leg_item.symbol].contract
                    for leg_item in lot.remaining
                ):
                    raise ValueError(
                        "option_corporate_action_requires_adjusted_deliverables_adapter"
                    )
                legs = []
                cashflow = 0
                for leg in lot.remaining:
                    if leg.symbol == event.symbol and not info[leg.symbol].contract:
                        if event.kind == "dividend":
                            cashflow += (
                                leg.signed_ratio * lot.order.packages * event.values["amount"]
                            )
                        else:
                            shares = leg.signed_ratio * event.values["ratio"]
                            if not shares.is_integer():
                                raise ValueError("fractional_split_cash_in_lieu_requires_data")
                            leg = leg.model_copy(update={"signed_ratio": int(shares)})
                    legs.append(leg)
                self.cash += cashflow
                self.lots[key] = lot.model_copy(
                    update={
                        "remaining": tuple(legs),
                        "cumulative_cash": lot.cumulative_cash + cashflow,
                    }
                )
            self._log(
                now,
                "corporate_action",
                symbol=event.symbol,
                event_time=event.event_time.isoformat(),
                values=event.values,
            )

    def _settle(self, view, now):
        instruments = self._instruments(view)
        for key, lot in tuple(self.lots.items()):
            expiring = [
                leg_item
                for leg_item in lot.remaining
                if instruments[leg_item.symbol].expires_at is not None
                and instruments[leg_item.symbol].expires_at <= now
            ]
            early = {}
            if self.policy.early_assignment == "provided_events_only":
                for event in view.events:
                    if event.kind not in {"assignment", "exercise"}:
                        continue
                    event_key = fingerprint(event)
                    if event_key in self.applied_exercises or lot.opened_at >= event.event_time:
                        continue
                    for leg in lot.remaining:
                        if leg.symbol != event.symbol:
                            continue
                        if (event.kind == "assignment") != (leg.signed_ratio < 0) or event.values[
                            "contracts"
                        ] != abs(leg.signed_ratio) * lot.order.packages:
                            raise ValueError("Explicit exercise event does not match full held leg")
                        early[leg.symbol] = event
                        self.applied_exercises.add(event_key)
                        if leg not in expiring:
                            expiring.append(leg)
            if not expiring:
                continue
            settle_legs = list(expiring)
            cover = []
            if self.policy.cross_expiry_policy == "exercise_cover_at_short_expiry":
                if any(leg_item.signed_ratio < 0 for leg_item in expiring):
                    cover = [
                        leg_item
                        for leg_item in lot.remaining
                        if leg_item not in expiring
                        and instruments[leg_item.symbol].contract
                        and leg_item.signed_ratio > 0
                    ]
                    settle_legs.extend(cover)
            new_legs = [leg_item for leg_item in lot.remaining if leg_item not in settle_legs]
            cashflow = 0.0
            for leg in settle_legs:
                inst = instruments[leg.symbol]
                # Explicit settlement spot as of the relevant expiry, never a later close.
                anchor = min(instruments[leg_item.symbol].expires_at for leg_item in expiring)
                settles = [
                    e for e in view.series("settlement", inst.underlying) if e.event_time == anchor
                ]
                if leg.symbol in early:
                    spot = early[leg.symbol].values["spot"]
                elif cover and early:
                    spot = next(iter(early.values())).values["spot"]
                elif not settles:
                    raise ValueError("missing_exact_expiry_settlement_observation")
                else:
                    spot = settles[-1].values["spot"]
                strike, right = inst.contract.strike, inst.contract.right
                intrinsic = max(0, spot - strike) if right == "call" else max(0, strike - spot)
                units = leg.signed_ratio * lot.order.packages * inst.multiplier
                if self.policy.settlement == "cash_equivalent_research":
                    cashflow += intrinsic * units
                elif intrinsic > 0:
                    shares = units if right == "call" else -units
                    cashflow -= shares * strike
                    if abs(shares - round(shares)) > 1e-8:
                        raise ValueError("nonintegral_physical_delivery")
                    new_legs.append(
                        ResearchLeg(
                            symbol=inst.underlying, signed_ratio=int(shares / lot.order.packages)
                        )
                    )
                self._log(
                    now,
                    "expiry_or_cover_exercise",
                    lot_id=key,
                    symbol=leg.symbol,
                    intrinsic=intrinsic,
                    settlement=self.policy.settlement,
                    mandatory_cover=leg in cover,
                    early_event=leg.symbol in early,
                )
            fees = self._fees(settle_legs, lot.order.packages, instruments)
            self.cash += cashflow - fees
            cumulative = lot.cumulative_cash + cashflow - fees
            # Merge offsetting physical shares before the next mark.
            merged = {}
            for leg in new_legs:
                merged[leg.symbol] = merged.get(leg.symbol, 0) + leg.signed_ratio
            remaining = tuple(
                ResearchLeg(symbol=s, signed_ratio=q) for s, q in sorted(merged.items()) if q
            )
            if not remaining:
                self.lots.pop(key)
                self.trades.append(
                    TradeOutcome(
                        opened_at=lot.opened_at,
                        closed_at=now,
                        net_pnl=cumulative,
                        strategy_id=lot.order.strategy_id,
                        lot_id=lot.lot_id,
                    )
                )
            else:
                self.lots[key] = lot.model_copy(
                    update={"remaining": remaining, "cumulative_cash": cumulative}
                )
            for pending_key, (order, _) in tuple(self.pending.items()):
                if order.target == key or any(
                    leg_item.symbol in {e.symbol for e in settle_legs} for leg_item in order.legs
                ):
                    self.pending.pop(pending_key)
                    self._log(now, "order_expired", order_id=pending_key)

    def _mark(self, view, now, *, record=True):
        instruments = self._instruments(view)
        mv = gross = 0.0
        by_root, by_sector, greeks = {}, {}, {}
        for lot in self.lots.values():
            for leg in lot.remaining:
                i = instruments[leg.symbol]
                quote = self._quote(view, leg.symbol)
                value = quote.values["bid"] if leg.signed_ratio > 0 else quote.values["ask"]
                amount = leg.signed_ratio * lot.order.packages * i.multiplier
                mv += value * amount
                gross += abs(value * amount)
                by_root[i.underlying] = by_root.get(i.underlying, 0) + abs(value * amount)
                sector = i.sector or "unknown"
                by_sector[sector] = by_sector.get(sector, 0) + abs(value * amount)
                bucket = greeks.setdefault(
                    i.underlying, {k: 0.0 for k in ("delta", "gamma", "theta", "vega")}
                )
                if not i.contract:
                    bucket["delta"] = None if bucket["delta"] is None else bucket["delta"] + amount
                else:
                    analytics = view.latest(
                        "iv", i.symbol, max_age_seconds=self.policy.maximum_quote_age_seconds
                    )
                    for k in bucket:
                        if analytics is None or k not in analytics.values:
                            bucket[k] = None
                        elif bucket[k] is not None:
                            bucket[k] += amount * analytics.values[k]
        equity = self.cash + mv
        if equity <= 0:
            raise ValueError("portfolio_insolvency; result cannot continue")
        reserve = sum(leg_item.reserve for leg_item in self.lots.values()) + sum(
            r for _, r in self.pending.values()
        )
        self.current_equity = equity
        self.peak = max(self.peak, equity)
        if 1 - equity / self.peak >= self.policy.maximum_drawdown_fraction:
            self.halted = True
            for key, (order, _) in tuple(self.pending.items()):
                if order.action == "open":
                    self.pending.pop(key)
            self._log(now, "drawdown_halt", equity=equity)
        if self.cash < self.policy.minimum_cash:
            self.halted = True
            self._log(now, "delivery_or_cash_constraint_breach", cash=self.cash)
        if not record:
            return
        self.points.append(
            EquityPoint(at=now, equity=equity, capital_used=reserve, gross_exposure=gross)
        )
        self.exposures.append(
            {
                "at": now.isoformat(),
                "by_underlying": by_root,
                "by_sector": by_sector,
                "greeks_by_underlying": greeks,
                "reserved_capital": reserve,
                "cash": self.cash,
                "buying_power": max(0, equity - reserve),
                "drawdown": 1 - equity / self.peak,
            }
        )

    def step(self, now: datetime):
        if self.failed:
            raise ValueError("Replay previously failed; start a fresh deterministic run")
        try:
            return self._step(now)
        except Exception:
            self.failed = True
            raise

    def _step(self, now: datetime):
        if now.tzinfo is None or (self.last_at is not None and now <= self.last_at):
            raise ValueError("Replay clock must strictly advance")
        self.last_at = now
        view = self.dataset.view(now)
        self._actions(view, now)
        self._settle(view, now)
        self._mark(view, now, record=False)
        self._fill_pending(view, now)
        self._mark(view, now)
        # Rule evaluation uses only the current liquidation mark. Orders fill later.
        for key, lot in tuple(self.lots.items()):
            if lot.opened_at >= now or any(o.target == key for o, _ in self.pending.values()):
                continue
            try:
                value = sum(
                    leg_item.signed_ratio
                    * lot.order.packages
                    * self._instruments(view)[leg_item.symbol].multiplier
                    * self._quote(view, leg_item.symbol).values[
                        "bid" if leg_item.signed_ratio > 0 else "ask"
                    ]
                    for leg_item in lot.remaining
                )
                pnl = lot.cumulative_cash + value
                base = lot.reserve
                reason = (
                    "stop_loss"
                    if self.policy.stop_loss_fraction is not None
                    and pnl <= -base * self.policy.stop_loss_fraction
                    else "profit_take"
                    if self.policy.profit_take_fraction is not None
                    and pnl >= base * self.policy.profit_take_fraction
                    else None
                )
                if reason:
                    close = ResearchOrder(
                        order_id=f"exit-{key}-{len(self.orders)}",
                        strategy_id=lot.order.strategy_id,
                        legs=lot.remaining,
                        packages=lot.order.packages,
                        created_at=now,
                        action="close",
                        target=key,
                        maximum_cash_outlay_per_package=-(value / lot.order.packages)
                        + sum(
                            abs(leg_item.signed_ratio)
                            * self._instruments(view)[leg_item.symbol].multiplier
                            for leg_item in lot.remaining
                        )
                        * self.policy.slippage_per_unit,
                        rationale=reason,
                    )
                    self.submit(close, now)
            except ValueError:
                pass
        return view

    def result(self):
        if self.failed:
            raise ValueError("Failed replay cannot produce a completed research result")
        if len(self.points) < 2:
            raise ValueError("Need at least two replay clock points")
        orders = tuple(self.orders.values())
        from quant_lab.backtests.metrics import correlations
        from quant_lab.backtests.provenance import implementation_identity

        implementation = implementation_identity()
        known = self._instruments(self.dataset.view(self.last_at))
        roots = sorted({known[leg.symbol].underlying for order in orders for leg in order.legs})
        bars = {
            root: {
                e.event_time: e.values["close"]
                for e in self.dataset.view(self.last_at).series(
                    "bar", root, bar_interval_seconds=86400
                )
            }
            for root in roots
        }
        common = sorted(set.intersection(*(set(b) for b in bars.values()))) if bars else []
        returns = {
            root: tuple(
                bars[root][b] / bars[root][a] - 1 for a, b in zip(common, common[1:], strict=False)
            )
            for root in roots
        }
        correlation = correlations(returns) if returns else {}
        identity = {
            "implementation": implementation,
            "dataset": self.dataset.dataset_id,
            "policy": self.policy.model_dump(mode="json"),
            "orders": [o.model_dump(mode="json") for o in orders],
            "times": [p.at.isoformat() for p in self.points],
        }
        warnings = [
            "Research only; no execution authorization",
            "Atomic all-leg next-event bid/ask fills ignore queue priority and hidden liquidity",
            "Early assignment follows explicit configuration; no stochastic assignment model",
            "Cash-equivalent settlement is an assumption, not actual equity-option delivery",
            "Fixed-universe datasets may contain survivorship bias"
            if self.dataset.universe_policy == "fixed_research_universe"
            else "Membership is limited to the supplied point-in-time universe",
        ]
        return BacktestResult(
            run_id=fingerprint(identity),
            dataset_id=self.dataset.dataset_id,
            code_version=self.dataset.code_version,
            data_export_policy=self.dataset.data_export_policy,
            config=self.policy,
            orders=orders,
            equity=tuple(self.points),
            trades=tuple(self.trades),
            journal=tuple(self.journal),
            open_lots=tuple(self.lots.values()),
            implementation=implementation,
            pending_orders=tuple(o for o, _ in self.pending.values()),
            correlation_by_underlying=correlation,
            performance=performance(
                tuple(self.points), tuple(self.trades), self.policy.metrics
            ).model_dump(mode="json"),
            exposure_history=tuple(self.exposures),
            warnings=tuple(warnings),
        )


def run_backtest(dataset, policy, timestamps, signal):
    replay = Replay(dataset, policy)
    for now in timestamps:
        view = replay.step(now)
        for order in signal(view, tuple(replay.lots.values())):
            replay.submit(order, now)
    return replay.result()
