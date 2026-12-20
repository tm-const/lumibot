"""Offline persistent simulation or separate read-only Alpaca paper dry-run."""

import argparse
import hashlib
import json
import math
from datetime import UTC, date, datetime
from pathlib import Path

from quant_lab.config.settings import Settings
from quant_lab.data.models import Greeks
from quant_lab.data.providers.alpaca import AlpacaProvider
from quant_lab.execution.domain import (
    GreekObservation,
    MarketState,
    OrderIntent,
    RiskLimits,
)
from quant_lab.execution.ledger import Ledger
from quant_lab.execution.native import PaperExecutionAdapter, native_payload
from quant_lab.execution.paper import paper_account_client
from quant_lab.execution.simulation import FillPolicy, Simulator
from quant_lab.models.pricing.european import ModelInputs, price
from quant_lab.portfolio.broker import BrokerPortfolioService
from quant_lab.portfolio.management import exposures
from quant_lab.risk.engine import RiskEngine
from quant_lab.risk.market import session_state
from quant_lab.strategies.construction import construct
from quant_lab.strategies.demo import DEMO_EXPIRY, parameters, synthetic_chain

SIM_TIME = datetime(2026, 12, 21, 15, tzinfo=UTC)


def example_limits() -> RiskLimits:
    """Explicit synthetic-demo limits; not an investment or deployment recommendation."""
    return RiskLimits(
        maximum_loss_per_trade=1000,
        maximum_portfolio_risk=5000,
        maximum_strategy_allocation=3000,
        maximum_underlying_notional=1000000,
        maximum_daily_loss=2000,
        maximum_drawdown_fraction=0.1,
        maximum_open_positions=3,
        maximum_contract_quantity=20,
        minimum_buying_power=1000,
        maximum_snapshot_age=120,
        maximum_quote_age=60,
        maximum_spread=0.5,
        maximum_expiration_risk_fraction=0.1,
        maximum_abs_dollar_delta=100000,
        maximum_abs_dollar_gamma=10000,
        maximum_abs_theta=1000,
        maximum_abs_vega=1000,
        maximum_abs_rho=1000,
        maximum_analytics_age=120,
        maximum_liquidity_age_sessions=1,
        minimum_open_interest=10,
        minimum_volume=10,
        cutoff_buffer_seconds=900,
        approval_ttl_seconds=30,
        allow_indicative_paper_plumbing=False,
    )


def synthetic_market(now: datetime = SIM_TIME) -> MarketState:
    template = synthetic_chain()
    rows, greeks = [], {}
    for row in template.observations:
        contract = row.contract
        value = price(
            ModelInputs(
                spot=100,
                strike=contract.strike,
                right=contract.right,
                observed_at=now,
                expires_at=DEMO_EXPIRY,
                volatility=0.25,
                risk_free_rate=0.04,
                dividend_yield=0,
            )
        )
        stamp = row.quote.provenance.model_copy(update={"event_time": now, "received_at": now})
        deliverable = [
            {
                "type": "equity",
                "symbol": "DEMO",
                "amount": "100",
                "allocation_percentage": "100",
                "settlement_type": "T+1",
                "settlement_method": "BTOB",
                "delayed_settlement": False,
            }
        ]
        metadata = contract.metadata.model_copy(
            update={
                "status": "active",
                "tradable": True,
                "exercise_style": "american",
                "open_interest_date": now.date(),
                "deliverables_json": json.dumps(deliverable),
            }
        )
        contract = contract.model_copy(update={"metadata": metadata, "provenance": stamp})
        quote = row.quote.model_copy(
            update={
                "bid": max(0.01, value.theoretical_value - 0.05),
                "ask": max(0.02, value.theoretical_value + 0.05),
                "provenance": stamp,
            }
        )
        rows.append(
            row.model_copy(
                update={
                    "contract": contract,
                    "quote": quote,
                    "greeks": Greeks(**value.greeks.model_dump()),
                    "analytics_time": now,
                    "volume_date": now.date(),
                }
            )
        )
        greeks[contract.symbol] = GreekObservation(
            greeks=value.greeks,
            observed_at=now,
            source="local_model",
            units="per_share_theta_day_vega_rho_per_pct",
            model_inputs=value.inputs,
        )
    chain = template.model_copy(
        update={
            "observations": tuple(rows),
            "provenance": template.provenance.model_copy(
                update={"event_time": now, "received_at": now}
            ),
            "underlying_price": template.underlying_price.model_copy(
                update={
                    "provenance": template.underlying_price.provenance.model_copy(
                        update={"event_time": now, "received_at": now}
                    )
                }
            ),
        }
    )
    return MarketState(
        chain=chain, greeks_by_symbol=greeks, session=session_state(now, (DEMO_EXPIRY.date(),))
    )


def example_intent(
    market,
    *,
    identity="demo-open",
    quantity=1,
    action="open",
    target=None,
    strategy="bull_call_spread",
    strikes=(100, 105),
):
    now = market.chain.provenance.received_at
    result = construct(
        strategy, market.chain, parameters(DEMO_EXPIRY.date(), strikes, quantity), now
    )
    if result.proposal is None:
        raise ValueError("No research proposal available")
    proposal = result.proposal
    net = sum(
        leg.direction
        * leg.ratio
        * (leg.observation.quote.ask if leg.direction == 1 else leg.observation.quote.bid)
        for leg in proposal.legs
    )
    if action in {"reduce", "close"}:
        net = sum(
            -leg.direction
            * leg.ratio
            * (leg.observation.quote.ask if leg.direction == -1 else leg.observation.quote.bid)
            for leg in proposal.legs
        )
    limit = math.ceil((net + 0.05) * 100) / 100
    return OrderIntent(
        intent_id=identity,
        action=action,
        target_lot_id=target,
        proposal=proposal,
        limit_price=limit,
        fee_per_contract=0.65,
        created_at=now,
        strategy_version="0.1.0",
        rationale="Explicitly synthetic demonstration of deterministic risk and package fills",
    )


def offline_demo(path: Path):
    now = SIM_TIME
    market, limits = synthetic_market(now), example_limits()
    engine = RiskEngine(limits)
    with Ledger(path, "synthetic_offline", "synthetic_demo") as ledger:
        simulator = Simulator(
            ledger, FillPolicy(slippage_per_leg=0.01, fee_per_contract=0.65), engine
        )
        if ledger.db.execute("SELECT count(*) FROM equity_history").fetchone()[0]:
            return {
                "environment": "synthetic_offline",
                "already_initialized": True,
                "account": ledger.account().model_dump(mode="json"),
                "performance": simulator.performance(),
                "recovery_note": "Existing ledger preserved; no duplicate trade or balance reset",
            }
        simulator.initialize(100000, now)
        ledger.set_kill_switch(False, reason="Explicit synthetic demo operator readiness")
        intent = example_intent(market)
        adapter = PaperExecutionAdapter(
            Settings(operating_mode="offline_simulation"), engine, ledger, clock=lambda: now
        )
        decision, payload = adapter.prepare(intent, ledger.account(), ledger.portfolio(now), market)
        if not decision.approved:
            raise ValueError("Synthetic setup did not pass risk: " + ",".join(decision.reasons))
        simulator.fill(decision.client_order_id, market, now)
        account, portfolio = ledger.account(), ledger.portfolio(now)
        excessive = example_intent(
            market,
            identity="demo-rejected",
            quantity=100,
            action="add",
            target=portfolio.lots[0].lot_id,
        )
        rejected, _ = adapter.prepare(excessive, account, portfolio, market)
        report = exposures(portfolio, market, now, limits.maximum_analytics_age)
        return {
            "environment": "synthetic_offline",
            "not_backtest_or_broker_fill": True,
            "risk": {
                "approved": decision.approved,
                "maximum_loss": decision.maximum_loss,
                "binding": decision.binding,
                "purpose": decision.purpose,
            },
            "native_payload": payload,
            "account": account.model_dump(mode="json"),
            "positions": [
                {
                    "strategy": lot.proposal.strategy_id,
                    "packages": lot.proposal.quantity,
                    "cost_basis": lot.signed_cost_basis,
                    "unrealized_pnl": lot.unrealized_pnl,
                    "reserved_risk": lot.reserved_risk,
                }
                for lot in portfolio.lots
            ],
            "exposures": report.model_dump(mode="json"),
            "performance": simulator.performance(),
            "rejected": {"approved": rejected.approved, "reasons": rejected.reasons},
            "journal_entries": ledger.db.execute("SELECT count(*) FROM journal").fetchone()[0],
        }


def paper_dry_run(env_file: Path, symbol: str, expiration: date, strikes, db: Path):
    settings = Settings.load(env_file)
    if settings.operating_mode != "paper_dry_run":
        raise ValueError("Read-only demo requires paper_dry_run mode")
    reader = paper_account_client(settings, raw_data=True)
    provider = AlpacaProvider(settings)
    try:
        now = datetime.now(UTC)
        raw = reader.get_account()
        key = hashlib.sha256(str(raw["id"]).encode()).hexdigest()
        with Ledger(db, "alpaca_paper", key) as ledger:
            account, portfolio = BrokerPortfolioService(reader).snapshot(ledger, now)
            chain = provider.chain(symbol, expiration, expiration)
            result = construct(
                "bull_call_spread", chain, parameters(expiration, tuple(strikes)), datetime.now(UTC)
            )
            # Structural SDK validation uses a separately labeled synthetic package. It does not
            # combine synthetic balances/quotes with broker risk inputs or create a live order.
            sample = example_intent(synthetic_market())
            payload = native_payload(sample, "qp-synthetic-validation-only")
            return {
                "environment": "alpaca_paper",
                "submission_enabled": False,
                "account_read": {
                    "trading_blocked": account.trading_blocked,
                    "options_level": account.options_trading_level,
                },
                "portfolio": {
                    "reconciled": portfolio.reconciled,
                    "issues": portfolio.reconciliation_issues,
                    "broker_position_count": len(portfolio.broker_positions),
                },
                "research_construction": result.status,
                "diagnostics": result.diagnostics,
                "native_payload_validation": {
                    "source": "separate_synthetic_fixture",
                    "payload": payload,
                },
                "readiness": "denied: no operator authorization; "
                "risk baselines and complete execution data required",
            }
    finally:
        reader.close()
        provider.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path(".cache/sprint4/simulation.sqlite3"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--alpaca-dry-run", action="store_true")
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--symbol", default="SPY")
    parser.add_argument("--expiration", type=date.fromisoformat)
    parser.add_argument("--strikes", nargs=2, type=float)
    args = parser.parse_args()
    if args.alpaca_dry_run and (
        args.env_file is None or args.expiration is None or args.strikes is None
    ):
        parser.error("Dry-run requires explicit env file, expiry, strikes and a separate --db")
    try:
        result = (
            paper_dry_run(args.env_file, args.symbol, args.expiration, args.strikes, args.db)
            if args.alpaca_dry_run
            else offline_demo(args.db)
        )
        text = json.dumps(result, indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text + "\n")
        print(text)
    except Exception:
        parser.exit(
            1,
            "Demo failed; inspect validated inputs and local ledger diagnostics. "
            "No broker order was submitted.\n",
        )


if __name__ == "__main__":
    main()
