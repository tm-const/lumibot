"""Synthetic quantitative demo or explicitly selected read-only Alpaca analysis."""

import argparse
import json
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from quant_lab.config.settings import Settings
from quant_lab.data.models import (
    AssetClass,
    ContractMetadata,
    EquityInstrument,
    Greeks,
    OptionChain,
    OptionContract,
    OptionObservation,
    OptionQuote,
    Provenance,
    UnderlyingPrice,
)
from quant_lab.data.providers.alpaca import AlpacaProvider
from quant_lab.data.scanner import ScanFilters
from quant_lab.models.pricing.european import ModelInputs, price
from quant_lab.strategies.analysis import ModelAssumptions, VolatilityInput, analyze_strategy
from quant_lab.strategies.construction import ConstructionParameters, LegTarget
from quant_lab.strategies.payoff import TransactionCosts
from quant_lab.strategies.registry import StrategyRegistry

DEMO_TIME = datetime(2026, 12, 19, 15, tzinfo=UTC)
DEMO_EXPIRY = datetime(2027, 1, 15, 21, tzinfo=UTC)


def synthetic_chain() -> OptionChain:
    now = DEMO_TIME

    def stamp(asset):
        return Provenance(
            source="synthetic_fixture",
            feed="synthetic",
            asset_class=asset,
            event_time=now,
            received_at=now,
            nature=("synthetic",),
        )

    rows = []
    for right in ("call", "put"):
        for strike in (90, 95, 100, 105, 110):
            symbol = f"DEMO270115{right[0].upper()}{strike * 1000:08d}"
            model = price(
                ModelInputs(
                    spot=100,
                    strike=strike,
                    right=right,
                    observed_at=now,
                    expires_at=DEMO_EXPIRY,
                    volatility=0.25,
                    risk_free_rate=0.04,
                    dividend_yield=0,
                )
            )
            contract = OptionContract(
                symbol=symbol,
                underlying="DEMO",
                expiration=DEMO_EXPIRY.date(),
                strike=strike,
                right=right,
                provenance=stamp(AssetClass.OPTION),
                metadata=ContractMetadata(
                    multiplier=100,
                    deliverable_size=100,
                    exercise_style="european",
                    tradable=True,
                    open_interest=1000,
                    open_interest_date=now.date(),
                ),
            )
            value = model.theoretical_value
            rows.append(
                OptionObservation(
                    contract=contract,
                    quote=OptionQuote(
                        symbol=symbol,
                        bid=max(0.01, value - 0.05),
                        ask=max(0.02, value + 0.05),
                        bid_size=100,
                        ask_size=100,
                        provenance=stamp(AssetClass.OPTION),
                    ),
                    greeks=Greeks(**model.greeks.model_dump()),
                    implied_volatility=0.25,
                    analytics_time=now,
                    volume=100,
                )
            )
    return OptionChain(
        underlying="DEMO",
        observations=tuple(rows),
        provenance=stamp(AssetClass.OPTION),
        underlying_price=UnderlyingPrice(
            symbol="DEMO", price=100, price_type="last_trade", provenance=stamp(AssetClass.EQUITY)
        ),
    )


def parameters(
    expiration: date, strikes: tuple[float, ...], quantity: int = 1
) -> ConstructionParameters:
    return ConstructionParameters(
        expiration=expiration,
        quantity=quantity,
        targets=tuple(
            LegTarget(
                filters=ScanFilters(min_strike=strike, max_strike=strike), target_strike=strike
            )
            for strike in strikes
        ),
    )


def run_demo(
    chain: OptionChain,
    as_of: datetime,
    expiry: datetime,
    *,
    volatility: float | None,
    rate: float,
    dividend_yield: float,
    quantity: int = 1,
    vertical_strikes: tuple[float, float] = (100, 105),
    condor_strikes: tuple[float, float, float, float] = (90, 95, 105, 110),
):
    source = (
        "explicit_demo_assumption" if chain.underlying == "DEMO" else "explicit_user_assumption"
    )
    assumptions = ModelAssumptions(
        risk_free_rate=rate,
        dividend_yield=dividend_yield,
        observed_at=as_of,
        expires_at=expiry,
        volatility_by_symbol=(
            {
                row.contract.symbol: VolatilityInput(
                    value=volatility, observed_at=as_of, source=source
                )
                for row in chain.observations
            }
            if volatility is not None
            else {}
        ),
    )
    instrument = EquityInstrument(
        symbol=chain.underlying,
        provenance=chain.provenance.model_copy(update={"asset_class": AssetClass.EQUITY}),
    )
    definitions = {d.strategy_id: d for d in StrategyRegistry.load().definitions}
    results = []
    for identity, strikes in (
        ("bull_call_spread", vertical_strikes),
        ("iron_condor", condor_strikes),
    ):
        results.append(
            analyze_strategy(
                instrument,
                chain,
                definitions[identity],
                parameters(expiry.date(), strikes, quantity),
                assumptions,
                as_of,
                tuple(float(x) for x in range(70, 131, 5)),
                TransactionCosts(per_contract_fee=0.65),
            )
        )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--alpaca", action="store_true")
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--symbol", default="SPY")
    parser.add_argument("--expiration", type=date.fromisoformat)
    parser.add_argument("--vertical-strikes", nargs=2, type=float)
    parser.add_argument("--condor-strikes", nargs=4, type=float)
    parser.add_argument("--volatility", type=float)
    parser.add_argument("--risk-free-rate", type=float)
    parser.add_argument("--dividend-yield", type=float)
    parser.add_argument("--quantity", type=int, default=1)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    provider = None
    try:
        if args.alpaca:
            if any(
                value is None
                for value in (
                    args.expiration,
                    args.vertical_strikes,
                    args.condor_strikes,
                    args.risk_free_rate,
                    args.dividend_yield,
                )
            ):
                parser.error(
                    "Alpaca mode requires expiry, both strike sets, rate and dividend yield"
                )
            provider = AlpacaProvider(Settings.load(args.env_file))
            chain = provider.chain(args.symbol.upper(), args.expiration, args.expiration)
            now = datetime.now(UTC)
            expiry = datetime.combine(
                args.expiration, datetime.min.time().replace(hour=16), ZoneInfo("America/New_York")
            )
            results = run_demo(
                chain,
                now,
                expiry,
                volatility=args.volatility,
                rate=args.risk_free_rate,
                dividend_yield=args.dividend_yield,
                quantity=args.quantity,
                vertical_strikes=tuple(args.vertical_strikes),
                condor_strikes=tuple(args.condor_strikes),
            )
        else:
            results = run_demo(
                synthetic_chain(),
                DEMO_TIME,
                DEMO_EXPIRY,
                volatility=0.25,
                rate=0.04,
                dividend_yield=0,
                quantity=args.quantity,
            )
        payload = [result.model_dump(mode="json") for result in results]
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(payload, indent=2) + "\n")
        for result in results:
            payoff = result.payoff
            print(
                json.dumps(
                    {
                        "strategy": result.strategy_id,
                        "status": result.construction.status,
                        "debit": payoff.estimated_entry_debit if payoff else None,
                        "credit": payoff.estimated_entry_credit if payoff else None,
                        "max_profit": payoff.maximum_profit if payoff else None,
                        "max_loss": payoff.maximum_loss if payoff else None,
                        "greeks": (
                            result.local_model_greeks.model_dump()
                            if result.local_model_greeks
                            else None
                        ),
                        "diagnostics": result.construction.diagnostics,
                        "rejected_contracts": len(result.construction.rejected),
                        "rejection_reasons": dict(
                            Counter(
                                reason
                                for reasons in result.construction.rejected.values()
                                for reason in reasons
                            )
                        ),
                    }
                )
            )
    except Exception:
        parser.exit(
            1, "Analysis failed; check explicit inputs, contract metadata and data quality.\n"
        )
    finally:
        if provider:
            provider.close()


if __name__ == "__main__":
    main()
