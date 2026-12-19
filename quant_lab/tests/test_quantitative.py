from datetime import timedelta

import numpy as np
import pytest
from pydantic import ValidationError

from quant_lab.config.settings import Settings
from quant_lab.data.models import Candle
from quant_lab.data.scanner import ScanFilters
from quant_lab.execution.paper import ExecutionDisabledError, PaperExecution
from quant_lab.models.pricing.european import ModelInputs, implied_volatility, price
from quant_lab.models.volatility.analytics import (
    VolatilityPoint,
    implied_realized_spread,
    realized_volatility,
    skew,
    term_structure,
)
from quant_lab.portfolio.proposals import PositionLot, project_portfolio, propose_change
from quant_lab.risk.contracts import DenyAllRiskValidator
from quant_lab.strategies.construction import (
    RULES,
    ConstructionParameters,
    LegTarget,
    construct,
)
from quant_lab.strategies.demo import DEMO_EXPIRY, DEMO_TIME, parameters, run_demo, synthetic_chain
from quant_lab.strategies.payoff import TransactionCosts, analyze_payoff
from quant_lab.strategies.registry import StrategyRegistry


def inputs(**updates):
    values = dict(
        spot=100,
        strike=100,
        right="call",
        observed_at=DEMO_TIME,
        expires_at=DEMO_TIME + timedelta(days=365),
        volatility=0.2,
        risk_free_rate=0.05,
        dividend_yield=0,
    )
    return ModelInputs(**{**values, **updates})


@pytest.mark.parametrize("right,expected", [("call", 10.4505835722), ("put", 5.5735260223)])
def test_european_pricing_benchmarks(right, expected):
    assert price(inputs(right=right)).theoretical_value == pytest.approx(expected, abs=1e-9)


@pytest.mark.parametrize("dividend", [0, 0.02, 0.1])
def test_put_call_parity(dividend):
    call = price(inputs(dividend_yield=dividend)).theoretical_value
    put = price(inputs(right="put", dividend_yield=dividend)).theoretical_value
    assert call - put == pytest.approx(100 * np.exp(-dividend) - 100 * np.exp(-0.05))


@pytest.mark.parametrize("right", ["call", "put"])
@pytest.mark.parametrize("sigma", [0.05, 0.2, 0.8])
def test_iv_inversion(right, sigma):
    model = inputs(right=right, volatility=sigma)
    solved = implied_volatility(price(model).theoretical_value, model)
    assert solved.status == "converged"
    assert solved.volatility == pytest.approx(sigma, abs=1e-7)
    assert abs(solved.price_error) < 1e-5


def test_iv_invalid_bounds_and_nonconvergence():
    model = inputs()
    target = price(model).theoretical_value
    assert implied_volatility(101, model).status == "outside_price_bounds"
    assert implied_volatility(target, model, upper=0.1).status == "outside_volatility_bracket"
    assert implied_volatility(target, model, max_iterations=1).status == "nonconverged"
    assert (
        implied_volatility(price(inputs(volatility=0)).theoretical_value, model).status
        == "zero_volatility_boundary"
    )
    with pytest.raises(ValueError):
        implied_volatility(-1, model)


@pytest.mark.parametrize(
    "changes",
    [
        {"spot": 0},
        {"strike": -1},
        {"volatility": None},
        {"volatility": -1},
        {"risk_free_rate": float("nan")},
        {"expires_at": DEMO_TIME - timedelta(days=1)},
        {"observed_at": DEMO_TIME.replace(tzinfo=None)},
    ],
)
def test_invalid_model_inputs(changes):
    with pytest.raises(ValidationError):
        inputs(**changes)


def test_expiry_zero_vol_and_european_extrinsic():
    assert price(inputs(spot=110, expires_at=DEMO_TIME)).theoretical_value == 10
    assert price(inputs(volatility=0)).greeks is None
    value = price(inputs(spot=150, volatility=0.01, dividend_yield=0.2))
    assert value.extrinsic_value < 0  # Do not clamp a European price to American intrinsic.


@pytest.mark.parametrize("right", ["call", "put"])
def test_greeks_against_finite_differences(right):
    x = inputs(right=right, dividend_yield=0.02)
    greek = price(x).greeks

    def value(**change):
        return price(inputs(**{**x.model_dump(), **change})).theoretical_value

    h = 0.01
    assert greek.delta == pytest.approx(
        (value(spot=100 + h) - value(spot=100 - h)) / (2 * h), abs=1e-7
    )
    assert greek.gamma == pytest.approx(
        (value(spot=100 + h) - 2 * value() + value(spot=100 - h)) / h**2, abs=1e-7
    )
    h = 1e-5
    assert greek.vega == pytest.approx(
        (value(volatility=0.2 + h) - value(volatility=0.2 - h)) / (2 * h) * 0.01, rel=1e-7
    )
    assert greek.rho == pytest.approx(
        (value(risk_free_rate=0.05 + h) - value(risk_free_rate=0.05 - h)) / (2 * h) * 0.01, rel=1e-7
    )
    dt = timedelta(seconds=60)
    theta = (value(observed_at=DEMO_TIME + dt) - value(observed_at=DEMO_TIME - dt)) / 120 * 86400
    assert greek.theta == pytest.approx(theta, rel=1e-7)


CASES = {
    "bull_call_spread": (95, 105),
    "bear_put_spread": (95, 105),
    "bull_put_spread": (90, 95),
    "bear_call_spread": (105, 110),
    "long_straddle": (100, 100),
    "long_strangle": (95, 105),
    "long_butterfly": (95, 100, 105),
    "short_butterfly": (95, 100, 105),
    "iron_condor": (90, 95, 105, 110),
    "iron_butterfly": (95, 100, 100, 105),
}


def build(identity, quantity=1, chain=None):
    result = construct(
        identity,
        chain or synthetic_chain(),
        parameters(DEMO_EXPIRY.date(), CASES[identity], quantity),
        DEMO_TIME,
    )
    assert result.status == "constructed", result
    return result.proposal


@pytest.mark.parametrize("identity", CASES)
def test_all_builders_have_correct_directions_ratios_and_intents(identity):
    proposal = build(identity, 2)
    assert (
        tuple((x.observation.contract.right, x.direction, x.ratio) for x in proposal.legs)
        == RULES[identity]
    )
    assert len({x.observation.contract.expiration for x in proposal.legs}) == 1
    assert not proposal.execution_eligible
    assert all((x.position_intent == "buy_to_open") == (x.direction == 1) for x in proposal.legs)


def test_selection_target_delta_uses_fresh_timestamp_and_missing_metadata_fails():
    chain = synthetic_chain()
    target = LegTarget(filters=ScanFilters(), target_delta=0.5)
    params = ConstructionParameters(expiration=DEMO_EXPIRY.date(), targets=(target, target))
    assert construct("bull_call_spread", chain, params, DEMO_TIME).proposal is not None
    for change in ({"analytics_time": None}, {"greeks": None}):
        rows = tuple(row.model_copy(update=change) for row in chain.observations)
        result = construct(
            "bull_call_spread", chain.model_copy(update={"observations": rows}), params, DEMO_TIME
        )
        assert result.status == "no_candidate"
    rows = tuple(
        row.model_copy(
            update={
                "contract": row.contract.model_copy(
                    update={
                        "metadata": row.contract.metadata.model_copy(update={"multiplier": None})
                    }
                )
            }
        )
        for row in chain.observations
    )
    assert (
        construct(
            "bull_call_spread", chain.model_copy(update={"observations": rows}), params, DEMO_TIME
        ).status
        == "no_candidate"
    )


def test_stale_quote_and_insufficient_size_do_not_loosen_filters():
    chain = synthetic_chain()
    for change in ({"ask_size": 0}, {"bid_size": 1}):
        modified = chain.model_copy(
            update={
                "observations": tuple(
                    row.model_copy(update={"quote": row.quote.model_copy(update=change)})
                    for row in chain.observations
                )
            }
        )
        result = construct(
            "iron_condor",
            modified,
            parameters(DEMO_EXPIRY.date(), CASES["iron_condor"], 2),
            DEMO_TIME,
        )
        assert result.status == "no_candidate"
    assert (
        construct(
            "bull_call_spread",
            chain,
            parameters(DEMO_EXPIRY.date(), (95, 105)),
            DEMO_TIME + timedelta(hours=1),
        ).status
        == "no_candidate"
    )


def test_invalid_strikes_and_quantity_are_rejected():
    assert (
        construct(
            "long_butterfly",
            synthetic_chain(),
            parameters(DEMO_EXPIRY.date(), (90, 95, 105)),
            DEMO_TIME,
        ).status
        == "no_candidate"
    )
    with pytest.raises(ValidationError):
        parameters(DEMO_EXPIRY.date(), (95, 105), 0)
    assert (
        construct(
            "calendar_spread",
            synthetic_chain(),
            parameters(DEMO_EXPIRY.date(), (95, 105)),
            DEMO_TIME,
        ).status
        == "unsupported"
    )


def quoted_proposal(identity, quotes):
    proposal = build(identity)
    legs = tuple(
        leg.model_copy(
            update={
                "observation": leg.observation.model_copy(
                    update={
                        "quote": leg.observation.quote.model_copy(update={"bid": bid, "ask": ask})
                    }
                )
            }
        )
        for leg, (bid, ask) in zip(proposal.legs, quotes, strict=True)
    )
    return proposal.model_copy(update={"legs": legs})


def test_vertical_analytical_payoff_with_fees_and_scaling():
    proposal = quoted_proposal("bull_call_spread", ((6.9, 7.1), (1.9, 2.1)))
    result = analyze_payoff(proposal, (80, 100, 120), TransactionCosts(per_contract_fee=0.5))
    assert result.estimated_entry_debit == pytest.approx(520)
    assert result.fees == 1
    assert result.maximum_loss == pytest.approx(521)
    assert result.maximum_profit == pytest.approx(479)
    assert result.break_even_prices == pytest.approx((100.21,))
    assert [p.pnl for p in result.scenarios] == pytest.approx([-521, -21, 479])
    scaled = analyze_payoff(
        proposal.model_copy(update={"quantity": 3}), (), TransactionCosts(per_contract_fee=0.5)
    )
    assert scaled.maximum_loss == pytest.approx(result.maximum_loss * 3)


def test_condor_credit_and_butterfly_payoffs():
    condor = quoted_proposal("iron_condor", ((0.4, 0.5), (1.5, 1.6), (1.5, 1.6), (0.4, 0.5)))
    result = analyze_payoff(condor, (0, 97, 200))
    assert result.estimated_entry_credit == pytest.approx(200)
    assert result.maximum_profit == pytest.approx(200)
    assert result.maximum_loss == pytest.approx(300)
    assert result.break_even_prices == pytest.approx((93, 107))
    butterfly = quoted_proposal("long_butterfly", ((6.9, 7), (3, 3.1), (0.9, 1)))
    result = analyze_payoff(butterfly, (0, 100, 200))
    assert result.estimated_entry_debit == 200
    assert result.maximum_loss == 200
    assert result.maximum_profit == 300
    assert result.break_even_prices == (97, 103)


@pytest.mark.parametrize("identity", ["long_straddle", "long_strangle"])
def test_unbounded_profit_and_bounded_loss(identity):
    proposal = quoted_proposal(identity, ((1.9, 2), (1.9, 2)))
    result = analyze_payoff(proposal, (0, 100, 200))
    assert result.profit_unbounded and result.maximum_profit is None
    assert result.maximum_loss == 400
    assert result.break_even_prices == ((96, 104) if identity == "long_straddle" else (91, 109))


def test_short_call_unbounded_loss_and_cross_expiry_refusal():
    proposal = build("bear_call_spread")
    single = proposal.model_copy(update={"legs": (proposal.legs[0],)})
    assert analyze_payoff(single, ()).loss_unbounded
    legs = list(proposal.legs)
    row = legs[1].observation
    legs[1] = legs[1].model_copy(
        update={
            "observation": row.model_copy(
                update={
                    "contract": row.contract.model_copy(
                        update={"expiration": row.contract.expiration + timedelta(days=30)}
                    )
                }
            )
        }
    )
    mixed = proposal.model_copy(update={"legs": tuple(legs)})
    assert analyze_payoff(mixed, ()).status == "unsupported_cross_expiration"


def test_strategy_service_greeks_and_registry_separate_execution():
    result = run_demo(
        synthetic_chain(), DEMO_TIME, DEMO_EXPIRY, volatility=0.25, rate=0.04, dividend_yield=0
    )[0]
    assert result.local_model_greeks is not None
    assert not result.execution_eligible and not result.risk_approved
    assert all(v.source == "local_model" for v in result.local_model_values.values())
    assert len(StrategyRegistry.load().implementations()) == 20
    assert (
        sum(
            m.implementation_status == "proposal_prototype"
            for m in StrategyRegistry.load().implementations()
        )
        == 10
    )
    assert all(not d.execution_eligible for d in StrategyRegistry.load().definitions)


def test_missing_volatility_is_unknown_not_arbitrary():
    results = run_demo(
        synthetic_chain(), DEMO_TIME, DEMO_EXPIRY, volatility=None, rate=0.04, dividend_yield=0
    )
    assert results[0].payoff is not None
    assert results[0].local_model_greeks is None
    assert results[0].local_model_values == {}


def test_position_stacking_reductions_risk_scaling_and_aggregate_greeks():
    analysis = run_demo(
        synthetic_chain(), DEMO_TIME, DEMO_EXPIRY, volatility=0.25, rate=0.04, dividend_yield=0
    )[0]
    lot = PositionLot(
        lot_id="one",
        proposal=analysis.construction.proposal,
        greeks_per_package=analysis.local_model_greeks,
        greeks_observed_at=DEMO_TIME,
    )
    added = propose_change(lot, 2)
    assert added.after_quantity == 3 and not added.risk_approved
    projection = project_portfolio((added.remaining_lot,), DEMO_TIME)
    assert projection.aggregate_greeks.delta == pytest.approx(analysis.local_model_greeks.delta * 3)
    assert projection.sum_standalone_terminal_losses == pytest.approx(
        analyze_payoff(lot.proposal, ()).maximum_loss * 3
    )
    reduced = propose_change(added.remaining_lot, -2)
    assert reduced.after_quantity == 1
    assert propose_change(lot, -1).remaining_lot is None
    with pytest.raises(ValueError):
        propose_change(lot, -2)
    assert project_portfolio((lot,), DEMO_TIME + timedelta(hours=1)).aggregate_greeks is None


def test_realized_volatility_and_future_data_rejection():
    stamp = synthetic_chain().underlying_price.provenance
    candles = tuple(
        Candle(
            symbol="DEMO",
            timeframe="1Day",
            open=value,
            close=value,
            low=value,
            high=value,
            volume=100,
            provenance=stamp.model_copy(update={"event_time": DEMO_TIME - timedelta(days=3 - i)}),
        )
        for i, value in enumerate((100, 102, 101, 104))
    )
    result = realized_volatility(candles, DEMO_TIME, 252)
    assert result.annualized_volatility == pytest.approx(
        np.std(np.diff(np.log([100, 102, 101, 104])), ddof=1) * np.sqrt(252)
    )
    with pytest.raises(ValueError):
        realized_volatility(candles, DEMO_TIME - timedelta(seconds=1), 252)
    point = VolatilityPoint(
        underlying="DEMO",
        strike=100,
        right="call",
        volatility=0.2,
        observed_at=DEMO_TIME,
        available_at=DEMO_TIME,
        expiration=DEMO_EXPIRY.date(),
        source="synthetic",
    )
    assert implied_realized_spread(point, result, DEMO_TIME) == pytest.approx(
        0.2 - result.annualized_volatility
    )
    later = point.model_copy(update={"expiration": point.expiration + timedelta(days=30)})
    assert term_structure((later, point), DEMO_TIME) == (point, later)
    higher = point.model_copy(update={"strike": 105})
    assert skew((higher, point), DEMO_TIME) == (point, higher)


def test_execution_and_risk_remain_disabled():
    with pytest.raises(ExecutionDisabledError):
        PaperExecution(Settings()).submit(build("iron_condor"))
    assert not DenyAllRiskValidator().validate(build("iron_condor"), object()).approved


def test_nonstandard_explicit_multiplier_scales_cash_and_model_greeks():
    chain = synthetic_chain()
    rows = tuple(
        row.model_copy(
            update={
                "contract": row.contract.model_copy(
                    update={
                        "metadata": row.contract.metadata.model_copy(
                            update={"multiplier": 50, "deliverable_size": 50}
                        )
                    }
                )
            }
        )
        for row in chain.observations
    )
    half = build("bull_call_spread", chain=chain.model_copy(update={"observations": rows}))
    full = build("bull_call_spread")
    assert analyze_payoff(half, ()).maximum_loss == pytest.approx(
        analyze_payoff(full, ()).maximum_loss / 2
    )


def test_lot_factory_normalizes_multiple_package_greeks_and_multiple_strategy_projection():
    first = run_demo(
        synthetic_chain(),
        DEMO_TIME,
        DEMO_EXPIRY,
        volatility=0.25,
        rate=0.04,
        dividend_yield=0,
        quantity=3,
    )[0]
    lot = PositionLot.from_analysis("first", first)
    assert lot.greeks_per_package.delta * 3 == pytest.approx(first.local_model_greeks.delta)
    second = run_demo(
        synthetic_chain(), DEMO_TIME, DEMO_EXPIRY, volatility=0.25, rate=0.04, dividend_yield=0
    )[1]
    other = PositionLot.from_analysis("second", second)
    projected = project_portfolio((lot, other), DEMO_TIME)
    assert projected.package_count == 4
    assert projected.option_contract_count == 10
    assert projected.aggregate_greeks.delta == pytest.approx(
        first.local_model_greeks.delta + second.local_model_greeks.delta
    )
    unknown = other.model_copy(update={"greeks_per_package": None})
    assert project_portfolio((lot, unknown), DEMO_TIME).aggregate_greeks is None


def test_put_spread_and_short_butterfly_analytic_credit_payoffs():
    bear_put = quoted_proposal("bear_put_spread", ((1.9, 2), (6.9, 7)))
    result = analyze_payoff(bear_put, (0, 100, 200))
    assert result.estimated_entry_debit == pytest.approx(510)
    assert result.maximum_profit == pytest.approx(490)
    assert result.maximum_loss == pytest.approx(510)
    butterfly = quoted_proposal("short_butterfly", ((7, 7.1), (2.9, 3), (1, 1.1)))
    result = analyze_payoff(butterfly, (0, 100, 200))
    assert result.estimated_entry_credit == 200
    assert result.maximum_loss == 300
    assert result.maximum_profit == 200


def test_puts_with_no_provider_analytics_do_not_get_assumed_delta():
    chain = synthetic_chain()
    rows = tuple(
        row.model_copy(update={"greeks": None, "analytics_time": None})
        for row in chain.observations
    )
    target = LegTarget(filters=ScanFilters(min_delta=-0.8, max_delta=-0.2), target_delta=-0.5)
    result = construct(
        "bear_put_spread",
        chain.model_copy(update={"observations": rows}),
        ConstructionParameters(expiration=DEMO_EXPIRY.date(), targets=(target, target)),
        DEMO_TIME,
    )
    assert result.status == "no_candidate"


def test_analysis_missing_underlying_price_preserves_payoff_but_not_model_greeks():
    chain = synthetic_chain().model_copy(update={"underlying_price": None})
    result = run_demo(chain, DEMO_TIME, DEMO_EXPIRY, volatility=0.25, rate=0.04, dividend_yield=0)[
        0
    ]
    assert result.payoff is not None
    assert result.local_model_greeks is None
    assert result.model_assumptions.volatility_by_symbol


def test_separate_expirations_remain_separate_position_lots():
    chain = synthetic_chain()
    expiry = DEMO_EXPIRY + timedelta(days=30)
    rows = []
    for row in chain.observations:
        symbol = row.contract.symbol + "_LATER_SYNTHETIC"
        rows.append(
            row.model_copy(
                update={
                    "contract": row.contract.model_copy(
                        update={"symbol": symbol, "expiration": expiry.date()}
                    ),
                    "quote": row.quote.model_copy(update={"symbol": symbol}),
                }
            )
        )
    later_chain = chain.model_copy(update={"observations": tuple(rows)})
    original = run_demo(
        chain, DEMO_TIME, DEMO_EXPIRY, volatility=0.25, rate=0.04, dividend_yield=0
    )[0]
    later = run_demo(later_chain, DEMO_TIME, expiry, volatility=0.25, rate=0.04, dividend_yield=0)[
        0
    ]
    lots = (
        PositionLot.from_analysis("original", original),
        PositionLot.from_analysis("later", later),
    )
    assert len({lot.proposal.legs[0].observation.contract.expiration for lot in lots}) == 2
    result = project_portfolio(lots, DEMO_TIME)
    assert result.package_count == 2
    assert result.sum_standalone_terminal_losses is not None


def test_skew_summary_reports_signed_iv_slope():
    from quant_lab.models.volatility.analytics import skew_summary

    point = VolatilityPoint(
        underlying="DEMO",
        strike=100,
        right="call",
        volatility=0.2,
        observed_at=DEMO_TIME,
        available_at=DEMO_TIME,
        expiration=DEMO_EXPIRY.date(),
        source="synthetic",
    )
    other = point.model_copy(update={"strike": 105, "volatility": 0.25})
    result = skew_summary((other, point), DEMO_TIME)
    assert result.high_minus_low_iv == pytest.approx(0.05)
    assert result.adjacent_iv_per_strike_unit == pytest.approx((0.01,))
