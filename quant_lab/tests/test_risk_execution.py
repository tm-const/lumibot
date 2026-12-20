from datetime import timedelta
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from quant_lab.config.settings import ConfigurationError, Settings
from quant_lab.execution.demo import (
    SIM_TIME,
    example_intent,
    example_limits,
    offline_demo,
    synthetic_market,
)
from quant_lab.execution.domain import AccountState, BrokerPosition, PortfolioState, RiskLimits
from quant_lab.execution.ledger import Ledger, LedgerConflict
from quant_lab.execution.lifecycle import OrderLifecycle
from quant_lab.execution.native import PaperExecutionAdapter, native_payload
from quant_lab.execution.paper import ExecutionDisabledError, paper_account_client
from quant_lab.execution.simulation import FillPolicy, Simulator
from quant_lab.portfolio.hedging import HedgeScenario, analyze_hedge
from quant_lab.portfolio.management import reconcile_positions
from quant_lab.risk.engine import RiskEngine
from quant_lab.risk.market import session


@pytest.fixture
def book(tmp_path):
    market, limits = synthetic_market(), example_limits()
    engine = RiskEngine(limits)
    with Ledger(tmp_path / "paper.sqlite3", "synthetic_offline", "test_account") as ledger:
        simulator = Simulator(
            ledger, FillPolicy(slippage_per_leg=0.01, fee_per_contract=0.65), engine
        )
        simulator.initialize(100000, SIM_TIME)
        ledger.set_kill_switch(False, reason="explicit offline test operator")
        adapter = PaperExecutionAdapter(
            Settings(operating_mode="offline_simulation"), engine, ledger, clock=lambda: SIM_TIME
        )
        yield ledger, simulator, adapter, market, example_intent(market)


def assess(book, *, limits=None, account=None, portfolio=None, market=None, intent=None):
    ledger, _, _, default_market, default_intent = book
    return RiskEngine(limits or example_limits()).assess(
        intent or default_intent,
        account or ledger.account(),
        portfolio or ledger.portfolio(SIM_TIME),
        market or default_market,
        SIM_TIME,
    )


def mutate_market(market, intent, edit):
    rows = tuple(edit(row) for row in market.chain.observations)
    mapping = {r.contract.symbol: r for r in rows}
    changed_market = market.model_copy(
        update={"chain": market.chain.model_copy(update={"observations": rows})}
    )
    legs = tuple(
        leg.model_copy(update={"observation": mapping[leg.observation.contract.symbol]})
        for leg in intent.proposal.legs
    )
    changed_intent = intent.model_copy(
        update={"proposal": intent.proposal.model_copy(update={"legs": legs})}
    )
    return changed_market, changed_intent


def test_default_modes_and_offline_network_client_block():
    settings = Settings.load(environ={})
    assert settings.operating_mode == "paper_dry_run"
    assert not settings.enable_paper_order_submission and settings.dry_run
    offline = Settings(
        operating_mode="offline_simulation",
        alpaca_api_key="synthetic",
        alpaca_api_secret="synthetic",
    )
    with pytest.raises(ConfigurationError, match="Offline"):
        paper_account_client(offline)


@pytest.mark.parametrize(
    "environ",
    [
        {"ENABLE_PAPER_ORDER_SUBMISSION": "true"},
        {"DRY_RUN": "false"},
        {"OPERATING_MODE": "live"},
        {"OPERATING_MODE": "paper_execution"},
        {"ENABLE_PAPER_ORDER_SUBMISSION": "yes"},
    ],
)
def test_inconsistent_mode_controls_are_rejected(environ):
    with pytest.raises(ConfigurationError):
        Settings.load(environ=environ)


def test_readonly_facade_exposes_no_order_or_generic_http_methods():
    reader = paper_account_client(
        Settings(alpaca_api_key="synthetic", alpaca_api_secret="synthetic")
    )
    try:
        assert reader.endpoint == "https://paper-api.alpaca.markets/v2"
        for method in ("submit_order", "cancel_order_by_id", "post", "delete", "get", "_session"):
            assert not hasattr(reader, method)
        with pytest.raises(Exception, match="Only GET"):
            reader._client.submit_order(Mock(to_request_fields=lambda: {}))
    finally:
        reader.close()


def test_baseline_approval_is_bound_and_revalidated(book):
    ledger, _, adapter, market, intent = book
    prior = assess(book)
    assert prior.approved
    changed = ledger.account().model_copy(update={"cash": 99999})
    with pytest.raises(LedgerConflict, match="Stale or changed"):
        adapter.prepare(intent, changed, ledger.portfolio(SIM_TIME), market, prior)
    decision, payload = adapter.prepare(
        intent, ledger.account(), ledger.portfolio(SIM_TIME), market, prior
    )
    assert decision.approved and decision.binding
    assert payload["order_class"] == "mleg"
    with pytest.raises(LedgerConflict, match="already recorded"):
        adapter.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market)


def test_missing_risk_configuration_denies(book):
    ledger, _, _, market, intent = book
    result = RiskEngine(None).assess(
        intent, ledger.account(), ledger.portfolio(SIM_TIME), market, SIM_TIME
    )
    assert not result.approved and "risk_limits_unconfigured" in result.reasons
    with pytest.raises(ValidationError):
        RiskLimits.model_validate({})


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("maximum_loss_per_trade", 1, "trade_loss_limit"),
        ("maximum_portfolio_risk", 1, "portfolio_risk_limit"),
        ("maximum_strategy_allocation", 1, "strategy_allocation_limit"),
        ("maximum_underlying_notional", 1, "underlying_notional_limit"),
        ("maximum_contract_quantity", 1, "contract_quantity_limit"),
        ("minimum_buying_power", 100000, "buying_power_limit"),
        ("maximum_expiration_risk_fraction", 0.00001, "expiration_concentration_limit"),
        ("maximum_abs_dollar_delta", 1, "dollar_delta_limit"),
        ("maximum_abs_dollar_gamma", 0.0001, "dollar_gamma_limit"),
        ("maximum_abs_theta", 0.0001, "theta_limit"),
        ("maximum_abs_vega", 0.0001, "vega_limit"),
        ("maximum_abs_rho", 0.0001, "rho_limit"),
    ],
)
def test_each_configurable_exposure_limit(book, field, value, reason):
    limits = RiskLimits.model_validate({**example_limits().model_dump(), field: value})
    result = assess(book, limits=limits)
    assert not result.approved and reason in result.reasons


@pytest.mark.parametrize(
    "updates,reason",
    [
        ({"buying_power": None}, "missing_buying_power"),
        ({"options_buying_power": None}, "missing_buying_power"),
        ({"day_start_equity": None}, "missing_loss_baselines"),
        ({"trading_blocked": None}, "account_not_permitted"),
        ({"options_trading_level": 2}, "account_not_permitted"),
        ({"equity": 97000}, "daily_loss_limit"),
        ({"high_water_equity": 200000}, "drawdown_limit"),
        ({"observed_at": SIM_TIME - timedelta(minutes=3)}, "stale_or_future_account"),
        ({"account_key": "wrong"}, "account_or_environment_mismatch"),
    ],
)
def test_missing_and_unsafe_account_state_denies(book, updates, reason):
    result = assess(book, account=book[0].account().model_copy(update=updates))
    assert not result.approved and reason in result.reasons


@pytest.mark.parametrize(
    "update,reason",
    [
        ({"status": "inactive"}, "inactive_or_non_tradable_contract"),
        ({"tradable": False}, "inactive_or_non_tradable_contract"),
        ({"deliverables_json": None}, "unsupported_or_unverified_deliverables"),
        ({"deliverables_json": "[]"}, "unsupported_or_unverified_deliverables"),
        ({"multiplier": 50, "deliverable_size": 50}, "unsupported_or_unverified_deliverables"),
        (
            {"open_interest_date": SIM_TIME.date() + timedelta(days=1)},
            "missing_or_stale_open_interest_date",
        ),
    ],
)
def test_contract_metadata_and_liquidity_safety(book, update, reason):
    def edit(row):
        return row.model_copy(
            update={
                "contract": row.contract.model_copy(
                    update={"metadata": row.contract.metadata.model_copy(update=update)}
                )
            }
        )

    market, intent = mutate_market(book[3], book[4], edit)
    result = assess(book, market=market, intent=intent)
    assert not result.approved and reason in result.reasons


@pytest.mark.parametrize(
    "update,reason",
    [
        ({"analytics_time": None}, "missing_or_stale_analytics_timestamp"),
        ({"volume_date": None}, "missing_or_stale_volume_date"),
        ({"volume": None}, "missing_or_insufficient_volume"),
    ],
)
def test_analytics_and_volume_dates_cannot_be_fabricated(book, update, reason):
    market, intent = mutate_market(book[3], book[4], lambda row: row.model_copy(update=update))
    result = assess(book, market=market, intent=intent)
    assert not result.approved and reason in result.reasons


@pytest.mark.parametrize(
    "bid,ask,reason", [(5, 4, "crossed_market"), (0, 4, "zero_price"), (1, 10, "spread_limit")]
)
def test_invalid_quotes_deny(book, bid, ask, reason):
    market, intent = mutate_market(
        book[3],
        book[4],
        lambda row: row.model_copy(
            update={"quote": row.quote.model_copy(update={"bid": bid, "ask": ask})}
        ),
    )
    assert reason in assess(book, market=market, intent=intent).reasons


def test_closed_sessions_early_closes_and_expiration_cutoffs(book):
    assert session(SIM_TIME.date() - timedelta(days=2)) == (None, None)
    opens, closes = session(SIM_TIME.date().replace(month=11, day=27))
    assert (closes - opens).total_seconds() == 3.5 * 3600
    market = book[3].model_copy(
        update={"session": book[3].session.model_copy(update={"opens_at": None})}
    )
    assert "market_closed_or_session_mismatch" in assess(book, market=market).reasons
    market = book[3].model_copy(
        update={"session": book[3].session.model_copy(update={"expiry_cutoffs": {}})}
    )
    assert "expired_or_within_expiry_cutoff" in assess(book, market=market).reasons


@pytest.mark.parametrize(
    "strategy,strikes",
    [
        ("bull_call_spread", (100, 105)),
        ("bear_put_spread", (95, 100)),
        ("bull_put_spread", (90, 95)),
        ("bear_call_spread", (105, 110)),
        ("iron_condor", (90, 95, 105, 110)),
        ("iron_butterfly", (95, 100, 100, 105)),
        ("long_butterfly", (95, 100, 105)),
        ("short_butterfly", (95, 100, 105)),
    ],
)
def test_native_payload_supported_structures(book, strategy, strikes):
    intent = example_intent(book[3], strategy=strategy, strikes=strikes)
    payload = native_payload(intent, "qp-test")
    assert payload["order_class"] == "mleg" and payload["type"] == "limit"
    assert payload["time_in_force"] == "day" and payload["qty"] == "1"
    assert "symbol" not in payload and "side" not in payload
    assert 2 <= len(payload["legs"]) <= 4
    assert all(x["position_intent"].endswith("_to_open") for x in payload["legs"])
    if strategy in {
        "bull_put_spread",
        "bear_call_spread",
        "iron_condor",
        "iron_butterfly",
        "short_butterfly",
    }:
        assert float(payload["limit_price"]) < 0


def test_wrong_native_ratios_and_unbounded_structure_rejected(book):
    proposal = book[4].proposal
    leg = proposal.legs[0].model_copy(update={"ratio": 2})
    wrong = book[4].model_copy(
        update={"proposal": proposal.model_copy(update={"legs": (leg, proposal.legs[1])})}
    )
    with pytest.raises(ValueError):
        native_payload(wrong, "qp-wrong")
    straddle = example_intent(book[3], strategy="long_straddle", strikes=(100, 100))
    with pytest.raises(ValueError):
        native_payload(straddle, "qp-straddle")


def test_simulated_balances_partial_packages_close_and_realized_pnl(book):
    ledger, simulator, adapter, market, intent = book
    decision, _ = adapter.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market)
    after = simulator.fill(decision.client_order_id, market, SIM_TIME)
    assert after.cash < 100000 and after.equity == pytest.approx(99974.7)
    assert after.realized_pnl == 0 and after.unrealized_pnl < 0
    lot = ledger.lots()[0]
    closing = example_intent(market, identity="close", action="close", target=lot.lot_id)
    close_decision, payload = adapter.prepare(closing, after, ledger.portfolio(SIM_TIME), market)
    assert close_decision.approved
    assert payload["legs"][0]["position_intent"] == "sell_to_close"
    final = simulator.fill(close_decision.client_order_id, market, SIM_TIME)
    assert not ledger.lots()
    assert final.realized_pnl == pytest.approx(-26.6)
    assert final.cash == pytest.approx(99973.4)
    assert final.equity == final.cash and final.unrealized_pnl == 0
    assert simulator.performance()["bull_call_spread:0.1.0"]["fees"] == pytest.approx(2.6)


def test_partial_package_fills_are_idempotent_and_ratio_balanced(book):
    ledger, simulator, adapter, market, _ = book
    intent = example_intent(market, quantity=2)
    decision, _ = adapter.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market)
    simulator.fill(decision.client_order_id, market, SIM_TIME, packages=1)
    assert ledger.order(decision.client_order_id)["status"] == "partially_filled"
    assert ledger.lots()[0].proposal.quantity == 1
    assert ledger.pending()
    simulator.fill(decision.client_order_id, market, SIM_TIME, packages=1)
    assert ledger.order(decision.client_order_id)["status"] == "filled"
    assert ledger.lots()[0].proposal.quantity == 2
    assert not ledger.pending()
    balance = ledger.account().cash
    with pytest.raises(LedgerConflict):
        simulator.fill(decision.client_order_id, market, SIM_TIME)
    assert ledger.account().cash == balance


def test_scaling_and_partial_reduction(book):
    ledger, simulator, adapter, market, intent = book
    decision, _ = adapter.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market)
    simulator.fill(decision.client_order_id, market, SIM_TIME)
    target = ledger.lots()[0].lot_id
    addition = example_intent(market, identity="add", action="add", target=target)
    more, _ = adapter.prepare(addition, ledger.account(), ledger.portfolio(SIM_TIME), market)
    simulator.fill(more.client_order_id, market, SIM_TIME)
    assert ledger.lots()[0].proposal.quantity == 2
    reduction = example_intent(market, identity="reduce", action="reduce", target=target)
    less, _ = adapter.prepare(reduction, ledger.account(), ledger.portfolio(SIM_TIME), market)
    simulator.fill(less.client_order_id, market, SIM_TIME)
    assert ledger.lots()[0].proposal.quantity == 1
    excessive = example_intent(
        market, identity="too-many", quantity=2, action="reduce", target=target
    )
    rejected, _ = adapter.prepare(excessive, ledger.account(), ledger.portfolio(SIM_TIME), market)
    assert not rejected.approved and "invalid_position_adjustment" in rejected.reasons


def test_no_duplicate_exposure_across_intent_identifiers(book):
    ledger, _, adapter, market, intent = book
    adapter.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market)
    duplicate = intent.model_copy(update={"intent_id": "different-id"})
    with pytest.raises(LedgerConflict, match="economic exposure"):
        adapter.prepare(duplicate, ledger.account(), ledger.portfolio(SIM_TIME), market)
    # Omitting the pending reservation is also rejected before assessment.
    with pytest.raises(LedgerConflict, match="pending reservations"):
        adapter.prepare(
            duplicate,
            ledger.account(),
            ledger.portfolio(SIM_TIME).model_copy(update={"pending": ()}),
            market,
        )


def test_kill_switch_and_submission_flags_never_authorize_broker_orders(book):
    ledger, _, adapter, market, intent = book
    ledger.set_kill_switch(True, reason="emergency")
    with pytest.raises(ExecutionDisabledError, match="kill switch"):
        adapter.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market)
    settings = Settings(
        operating_mode="paper_execution", enable_paper_order_submission=True, dry_run=False
    )
    blocked = PaperExecutionAdapter(settings, RiskEngine(example_limits()), ledger)
    with pytest.raises(ExecutionDisabledError, match="not operator-authorized"):
        blocked.submit(object())


def broker_response(intent, client_id, status="new", filled=0):
    return {
        "id": "synthetic-broker-id",
        "client_order_id": client_id,
        "order_class": "mleg",
        "status": status,
        "filled_qty": str(filled),
        "qty": str(intent.proposal.quantity),
        "legs": [
            {
                "symbol": x.observation.contract.symbol,
                "side": "buy" if x.direction == 1 else "sell",
                "position_intent": x.position_intent,
                "qty": str(x.ratio * intent.proposal.quantity),
                "filled_qty": str(x.ratio * filled),
            }
            for x in intent.proposal.legs
        ],
    }


def test_timeout_reconciliation_never_resubmits_and_unknown_preserves_reservations(book):
    ledger, _, adapter, market, intent = book
    decision, _ = adapter.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market)
    lifecycle = OrderLifecycle(ledger)
    lifecycle.ambiguous_submission(decision.client_order_id, SIM_TIME)
    reader = Mock()
    reader.get_order_by_client_id.side_effect = TimeoutError("synthetic secret must not be logged")
    assert lifecycle.reconcile(decision.client_order_id, reader, SIM_TIME) == "unknown"
    assert ledger.pending()
    reader.get_order_by_client_id.side_effect = None
    reader.get_order_by_client_id.return_value = broker_response(intent, decision.client_order_id)
    assert lifecycle.reconcile(decision.client_order_id, reader, SIM_TIME) == "working"
    reader.submit_order.assert_not_called()


def test_inconsistent_parent_leg_fill_goes_unknown(book):
    ledger, _, adapter, market, _ = book
    intent = example_intent(market, quantity=2)
    decision, _ = adapter.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market)
    response = broker_response(
        intent, decision.client_order_id, status="partially_filled", filled=1
    )
    response["legs"][0]["filled_qty"] = "0"
    reader = Mock()
    reader.get_order_by_client_id.return_value = response
    assert OrderLifecycle(ledger).reconcile(decision.client_order_id, reader, SIM_TIME) == "unknown"
    assert ledger.pending()


def test_restart_recovery_keeps_reservations_and_balance(tmp_path):
    path = tmp_path / "restart.sqlite3"
    with Ledger(path, "synthetic_offline", "test") as ledger:
        engine = RiskEngine(example_limits())
        sim = Simulator(ledger, FillPolicy(slippage_per_leg=0.01, fee_per_contract=0.65), engine)
        sim.initialize(100000, SIM_TIME)
        ledger.set_kill_switch(False, reason="test")
        market = synthetic_market()
        adapter = PaperExecutionAdapter(
            Settings(operating_mode="offline_simulation"), engine, ledger, clock=lambda: SIM_TIME
        )
        decision, _ = adapter.prepare(
            example_intent(market), ledger.account(), ledger.portfolio(SIM_TIME), market
        )
        with ledger.transaction():
            ledger.transition(decision.client_order_id, "submitted", SIM_TIME)
    with Ledger(path, "synthetic_offline", "test") as ledger:
        ledger.recover(SIM_TIME + timedelta(seconds=1))
        assert ledger.order(decision.client_order_id)["status"] == "unknown"
        assert ledger.pending() and ledger.account().cash == 100000
    with pytest.raises(LedgerConflict, match="mismatch"):
        Ledger(path, "alpaca_paper", "test")


def test_broker_unknown_positions_are_never_guessed_as_a_strategy(book):
    unknown = (BrokerPosition(symbol="UNOWNED", signed_quantity=1),)
    assert reconcile_positions((), unknown) == ("position_mismatch:UNOWNED",)
    portfolio = book[0].portfolio(SIM_TIME).model_copy(update={"broker_positions": unknown})
    assert not assess(book, portfolio=portfolio).approved


def test_hedge_analysis_has_no_risk_exception(book):
    ledger, _, _, market, intent = book
    result = analyze_hedge(
        intent,
        ledger.account(),
        ledger.portfolio(SIM_TIME),
        market,
        RiskEngine(example_limits()),
        SIM_TIME,
        (
            HedgeScenario(
                spot_fraction_change=-0.05,
                volatility_percentage_points=5,
                elapsed_days=1,
                adverse_execution_cost=10,
            ),
        ),
    )
    assert result["risk"]["approved"]
    assert result["scenarios"][0]["after_pnl"] is not None
    denied = analyze_hedge(
        intent, ledger.account(), ledger.portfolio(SIM_TIME), market, RiskEngine(None), SIM_TIME, ()
    )
    assert not denied["risk"]["approved"]


def test_runnable_demo_reuses_persistent_ledger_without_duplicating_trade(tmp_path):
    first = offline_demo(tmp_path / "demo.sqlite3")
    assert first["risk"]["approved"] and not first["rejected"]["approved"]
    second = offline_demo(tmp_path / "demo.sqlite3")
    assert second["already_initialized"] and second["account"]["cash"] == first["account"]["cash"]


def test_pending_reservations_are_included_in_limits(book):
    ledger, _, adapter, market, intent = book
    adapter.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market)
    other = example_intent(
        market, identity="other", strategy="bear_call_spread", strikes=(105, 110)
    )
    limits = example_limits().model_copy(update={"maximum_contract_quantity": 3})
    result = RiskEngine(limits).assess(
        other, ledger.account(), ledger.portfolio(SIM_TIME), market, SIM_TIME
    )
    assert not result.approved and "contract_quantity_limit" in result.reasons


def test_stale_approval_and_changed_policy_cannot_be_reused(book):
    ledger, _, adapter, market, intent = book
    prior = assess(book)
    expired = prior.model_copy(update={"expires_at": SIM_TIME - timedelta(seconds=1)})
    with pytest.raises(LedgerConflict, match="Stale or changed"):
        adapter.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market, expired)
    policy = example_limits().model_copy(update={"maximum_loss_per_trade": 1})
    other = PaperExecutionAdapter(
        Settings(operating_mode="offline_simulation"),
        RiskEngine(policy),
        ledger,
        clock=lambda: SIM_TIME,
    )
    with pytest.raises(LedgerConflict, match="Stale or changed"):
        other.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market, prior)


def test_risk_recalculates_local_greeks_instead_of_trusting_zero_exposure(book):
    market = book[3]
    mapping = {
        name: point.model_copy(update={"greeks": point.greeks.scaled(0)})
        for name, point in market.greeks_by_symbol.items()
    }
    result = assess(book, market=market.model_copy(update={"greeks_by_symbol": mapping}))
    assert not result.approved and "risk_greeks_recalculation_mismatch" in result.reasons


def test_kill_switch_persists_and_blocks_fills(book):
    ledger, simulator, adapter, market, intent = book
    decision, _ = adapter.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market)
    ledger.set_kill_switch(True, reason="stop before local fill")
    with pytest.raises(LedgerConflict, match="Kill switch"):
        simulator.fill(decision.client_order_id, market, SIM_TIME)
    assert ledger.account().cash == 100000 and ledger.pending()


def test_simulator_limit_does_not_fill_at_an_unavailable_price(book):
    ledger, simulator, adapter, market, intent = book
    cheap = intent.model_copy(update={"limit_price": 0.01})
    decision, _ = adapter.prepare(cheap, ledger.account(), ledger.portfolio(SIM_TIME), market)
    assert decision.approved
    assert simulator.fill(decision.client_order_id, market, SIM_TIME) is None
    assert ledger.order(decision.client_order_id)["status"] == "working"
    assert ledger.account().cash == 100000


def test_snapshot_cannot_omit_existing_positions(book):
    ledger, simulator, adapter, market, intent = book
    decision, _ = adapter.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market)
    simulator.fill(decision.client_order_id, market, SIM_TIME)
    other = example_intent(
        market, identity="other", strategy="bear_call_spread", strikes=(105, 110)
    )
    omitted = ledger.portfolio(SIM_TIME).model_copy(update={"lots": (), "broker_positions": ()})
    with pytest.raises(LedgerConflict, match="attributed holdings"):
        adapter.prepare(other, ledger.account(), omitted, market)


def test_reduction_hedge_lowers_exposure_after_same_risk_gate(book):
    from quant_lab.portfolio.hedging import reduction_hedge

    ledger, simulator, adapter, market, intent = book
    decision, _ = adapter.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market)
    simulator.fill(decision.client_order_id, market, SIM_TIME)
    lot = ledger.lots()[0]
    close_price = example_intent(
        market, identity="quoted-close", action="close", target=lot.lot_id
    ).limit_price
    hedge = reduction_hedge(lot, market, 1, close_price, 0.65, "hedge-close", SIM_TIME)
    report = analyze_hedge(
        hedge,
        ledger.account(),
        ledger.portfolio(SIM_TIME),
        market,
        RiskEngine(example_limits()),
        SIM_TIME,
        (
            HedgeScenario(
                spot_fraction_change=-0.05,
                volatility_percentage_points=5,
                elapsed_days=1,
                adverse_execution_cost=5,
            ),
        ),
    )
    assert report["risk"]["approved"]
    assert report["after"]["total_contract_count"] == 0


def test_broker_source_of_truth_does_not_guess_strategy_realized_pnl(tmp_path):
    import hashlib

    from quant_lab.portfolio.broker import BrokerPortfolioService

    key = hashlib.sha256(b"mock-account").hexdigest()
    reader = Mock()
    reader.get_account.return_value = {
        "id": "mock-account",
        "equity": "100000",
        "cash": "100000",
        "buying_power": "100000",
        "options_buying_power": "100000",
        "last_equity": "100000",
        "initial_margin": "0",
        "trading_blocked": False,
        "account_blocked": False,
        "trade_suspended_by_user": False,
        "options_trading_level": 3,
    }
    reader.get_all_positions.return_value = []
    reader.get_orders.return_value = []
    with Ledger(tmp_path / "broker.sqlite3", "alpaca_paper", key) as ledger:
        account, portfolio = BrokerPortfolioService(reader).snapshot(ledger, SIM_TIME)
        assert portfolio.reconciled and account.realized_pnl is None
        assert account.high_water_equity is None
        reader.get_all_positions.return_value = [
            {
                "symbol": "UNATTRIBUTED",
                "qty": "1",
                "side": "long",
                "cost_basis": "5",
                "unrealized_pl": "1",
            }
        ]
        _, portfolio = BrokerPortfolioService(reader).snapshot(ledger, SIM_TIME)
        assert not portfolio.reconciled and not portfolio.lots
    reader.submit_order.assert_not_called()


def test_verified_parent_and_leg_fills_can_be_attributed_without_guessing_fees(tmp_path):

    synthetic = synthetic_market()
    rows = tuple(
        row.model_copy(
            update={
                "quote": row.quote.model_copy(
                    update={
                        "provenance": row.quote.provenance.model_copy(
                            update={"source": "alpaca", "nature": ("indicative",)}
                        )
                    }
                )
            }
        )
        for row in synthetic.chain.observations
    )
    market = synthetic.model_copy(
        update={
            "chain": synthetic.chain.model_copy(update={"observations": rows}),
            "session": synthetic.session.model_copy(
                update={"broker_is_open": True, "source": "broker_and_NYSE_calendar"}
            ),
        }
    )
    limits = example_limits().model_copy(update={"allow_indicative_paper_plumbing": True})
    with Ledger(tmp_path / "paper.sqlite3", "alpaca_paper", "mock-account-binding") as ledger:
        ledger.set_kill_switch(False, reason="mock paper dry-run")
        account = AccountState(
            account_key=ledger.account_key,
            environment="alpaca_paper",
            observed_at=SIM_TIME,
            equity=100000,
            cash=100000,
            buying_power=100000,
            options_buying_power=100000,
            day_start_equity=100000,
            high_water_equity=100000,
            trading_blocked=False,
            options_trading_level=3,
            external_flows_since_day_start=0,
        )
        portfolio = PortfolioState(
            account_key=ledger.account_key,
            environment="alpaca_paper",
            observed_at=SIM_TIME,
            lots=(),
            pending=(),
            broker_positions=(),
            reconciled=True,
        )
        intent = example_intent(market, quantity=2)
        decision, _ = PaperExecutionAdapter(
            Settings(), RiskEngine(limits), ledger, clock=lambda: SIM_TIME
        ).prepare(intent, account, portfolio, market)
        assert decision.approved
        reader = Mock()
        lifecycle = OrderLifecycle(ledger)
        for count, status in ((1, "partially_filled"), (2, "filled"), (2, "filled")):
            data = broker_response(intent, decision.client_order_id, status=status, filled=count)
            for index, (leg, actual) in enumerate(
                zip(intent.proposal.legs, data["legs"], strict=True)
            ):
                actual["id"] = "mock-leg-" + str(index)
                actual["filled_avg_price"] = str(
                    leg.observation.quote.ask if leg.direction == 1 else leg.observation.quote.bid
                )
            reader.get_order_by_client_id.return_value = data
            assert lifecycle.reconcile(decision.client_order_id, reader, SIM_TIME) == status
        assert ledger.lots()[0].proposal.quantity == 2
        assert ledger.lots()[0].cost_basis_status == "broker_fill_excluding_unknown_fees"
        assert ledger.lots()[0].realized_pnl is None
        assert ledger.db.execute("SELECT count(*) FROM fills").fetchone()[0] == 2
        assert not ledger.pending()


@pytest.mark.parametrize("status", ["rejected", "canceled", "expired"])
def test_terminal_broker_observations_release_only_unfilled_reservations(book, status):
    ledger, _, adapter, market, intent = book
    decision, _ = adapter.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market)
    with ledger.transaction():
        ledger.transition(decision.client_order_id, "submitted", SIM_TIME)
    reader = Mock()
    reader.get_order_by_client_id.return_value = broker_response(
        intent, decision.client_order_id, status=status
    )
    assert OrderLifecycle(ledger).reconcile(decision.client_order_id, reader, SIM_TIME) == status
    assert not ledger.pending()


def test_multi_underlying_book_keeps_units_separate_and_enforces_position_limit(book):
    from quant_lab.portfolio.management import exposures
    from quant_lab.portfolio.proposals import PositionLot, project_portfolio

    ledger, simulator, adapter, market, intent = book
    decision, _ = adapter.prepare(intent, ledger.account(), ledger.portfolio(SIM_TIME), market)
    simulator.fill(decision.client_order_id, market, SIM_TIME)
    rows, greeks = [], dict(market.greeks_by_symbol)
    for row in market.chain.observations:
        symbol = row.contract.symbol.replace("DEMO", "OTHER")
        metadata = row.contract.metadata.model_copy(
            update={
                "deliverables_json": row.contract.metadata.deliverables_json.replace(
                    "DEMO", "OTHER"
                )
            }
        )
        rows.append(
            row.model_copy(
                update={
                    "contract": row.contract.model_copy(
                        update={"symbol": symbol, "underlying": "OTHER", "metadata": metadata}
                    ),
                    "quote": row.quote.model_copy(update={"symbol": symbol}),
                }
            )
        )
        greeks[symbol] = market.greeks_by_symbol[row.contract.symbol]
    chain = market.chain.model_copy(
        update={
            "underlying": "OTHER",
            "observations": tuple(rows),
            "underlying_price": market.chain.underlying_price.model_copy(
                update={"symbol": "OTHER"}
            ),
        }
    )
    combined = market.model_copy(
        update={"chain": chain, "additional_chains": (market.chain,), "greeks_by_symbol": greeks}
    )
    second = example_intent(combined, identity="other-underlying")
    limits = example_limits().model_copy(update={"maximum_open_positions": 1})
    limited = RiskEngine(limits).assess(
        second, ledger.account(), ledger.portfolio(SIM_TIME), combined, SIM_TIME
    )
    assert "position_count_limit" in limited.reasons
    next_decision, _ = adapter.prepare(
        second, ledger.account(), ledger.portfolio(SIM_TIME), combined
    )
    assert next_decision.approved
    simulator.fill(next_decision.client_order_id, combined, SIM_TIME)
    report = exposures(ledger.portfolio(SIM_TIME), combined, SIM_TIME, 120)
    assert set(report.raw_greeks_by_underlying) == {"DEMO", "OTHER"}
    assert report.gross_notional_by_underlying == {"DEMO": 20000, "OTHER": 20000}
    assert "aggregate_greeks" not in report.model_dump()
    lots = tuple(
        PositionLot(
            lot_id=x.lot_id,
            proposal=x.proposal,
            greeks_per_package=x.greeks_per_package,
            greeks_observed_at=x.greeks_observed_at,
        )
        for x in ledger.lots()
    )
    assert project_portfolio(lots, SIM_TIME).aggregate_greeks is None


def test_daily_loss_adjusts_external_cash_inflows(book):
    account = (
        book[0]
        .account()
        .model_copy(update={"equity": 101000, "external_flows_since_day_start": 5000})
    )
    result = assess(book, account=account)
    assert "daily_loss_limit" in result.reasons


def test_second_connection_cannot_omit_first_connection_reservation(book):
    ledger, _, adapter, market, intent = book
    old = ledger.portfolio(SIM_TIME)
    adapter.prepare(intent, ledger.account(), old, market)
    path = ledger.db.execute("PRAGMA database_list").fetchone()[2]
    with Ledger(path, ledger.environment, ledger.account_key) as other:
        peer = PaperExecutionAdapter(
            Settings(operating_mode="offline_simulation"),
            RiskEngine(example_limits()),
            other,
            clock=lambda: SIM_TIME,
        )
        request = intent.model_copy(update={"intent_id": "concurrent"})
        with pytest.raises(LedgerConflict, match="pending reservations"):
            peer.prepare(request, ledger.account(), old, market)


def test_day_roll_requires_prior_session_closing_mark(book):
    from datetime import datetime

    ledger, simulator, _, _, _ = book
    next_day = SIM_TIME + timedelta(days=1)
    with pytest.raises(LedgerConflict, match="prior-session"):
        simulator.roll_day(next_day)
    close = session(SIM_TIME.date())[1]
    with ledger.transaction():
        ledger.save_account(ledger.account().model_copy(update={"observed_at": close}))
    rolled = simulator.roll_day(next_day)
    assert rolled.day_start_equity == 100000 and rolled.observed_at == next_day
    assert isinstance(rolled.observed_at, datetime)
