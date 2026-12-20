"""Offline research CLI; explicit local datasets and configuration, no provider downloads."""

import argparse
import json
from datetime import datetime
from pathlib import Path

from pydantic import AwareDatetime, Field, model_validator

from quant_lab.backtests.metrics import correlations
from quant_lab.backtests.replay import ReplayPolicy, ResearchOrder, run_backtest
from quant_lab.backtests.storage import ResearchStore
from quant_lab.backtests.validation import (
    Fold,
    LabeledSample,
    MonteCarloConfig,
    monte_carlo,
    walk_forward,
)
from quant_lab.data.models import Record
from quant_lab.data.processing.history import HistoricalDataset
from quant_lab.data.storage.local import MarketStore
from quant_lab.execution.domain import AccountState, MarketState, PortfolioState, RiskLimits
from quant_lab.models.regime_detection.rules import RegimeConfig, RegimeResult, classify
from quant_lab.risk.engine import RiskEngine
from quant_lab.strategies.selection import ScoringConfig, SelectionCandidate, recommend


class Experiment(Record):
    policy: ReplayPolicy
    timestamps: tuple[AwareDatetime, ...]
    orders: tuple[ResearchOrder, ...]

    @model_validator(mode="after")
    def clocks(self):
        if len(self.timestamps) < 2 or tuple(sorted(set(self.timestamps))) != self.timestamps:
            raise ValueError("Experiment requires at least two strictly ordered timestamps")
        if any(o.created_at not in self.timestamps for o in self.orders):
            raise ValueError("Every configured order must belong to the experiment clock")
        if len({o.order_id for o in self.orders}) != len(self.orders):
            raise ValueError("Duplicate scheduled order IDs")
        return self


class RankingRequest(Record):
    candidates: tuple[SelectionCandidate, ...]
    regime: RegimeResult
    account: AccountState
    portfolio: PortfolioState
    markets: dict[str, MarketState]
    risk_limits: RiskLimits | None
    scoring: ScoringConfig
    at: AwareDatetime


class WalkForwardRequest(Record):
    samples: tuple[LabeledSample, ...]
    folds: tuple[Fold, ...]
    grid: dict[str, tuple[float, ...]]
    model: str = Field(default="constant_mean_threshold", pattern="^constant_mean_threshold$")


def _scheduled(spec):
    return lambda view, lots: tuple(o for o in spec.orders if o.created_at == view.as_of)


def evaluate_experiment(
    dataset, spec, *, driver="replay", output_directory=Path(".cache/phase5/framework")
):
    if driver == "lumibot":
        from quant_lab.backtests.lumibot_adapter import run_with_lumibot

        return run_with_lumibot(
            dataset,
            spec.policy,
            spec.timestamps,
            _scheduled(spec),
            output_directory=output_directory,
        )
    return run_backtest(dataset, spec.policy, spec.timestamps, _scheduled(spec))


def evaluate_walk_forward(request):
    # Maintained demonstration model: fitted historical mean with fixed threshold.
    # Product strategies can supply their own pure fit/evaluate callbacks to the service.
    import numpy as np

    def fit(samples, parameters):
        return float(np.mean([s.target for s in samples])) - parameters["threshold"]

    def evaluate(model, samples):
        direction = 1 if model > 0 else 0
        return float(np.mean([direction * s.target for s in samples]))

    return walk_forward(request.samples, request.folds, request.grid, fit, evaluate)


def synthetic_demo(directory):
    from quant_lab.backtests.examples import example_dataset, example_orders, example_policy

    dataset, times = example_dataset()
    directory.mkdir(parents=True, exist_ok=True)
    spec = Experiment(
        policy=example_policy(), timestamps=times, orders=example_orders(dataset, times)
    )
    result = evaluate_experiment(dataset, spec)
    regime = classify(dataset.view(times[-1]), "DEMO")
    returns = tuple(
        b.equity / a.equity - 1 for a, b in zip(result.equity, result.equity[1:], strict=False)
    )
    mc = monte_carlo(
        returns,
        MonteCarloConfig(
            seed=42,
            simulations=100,
            horizon=10,
            block_size=2,
            starting_capital=100000,
            capital_floor=95000,
        ),
    )
    from quant_lab.backtests.examples import example_validation_requests

    rank_request, walk_request, mc_request = example_validation_requests(result)
    ranking = recommend(
        rank_request.candidates,
        rank_request.regime,
        rank_request.account,
        rank_request.portfolio,
        rank_request.markets,
        RiskEngine(rank_request.risk_limits),
        rank_request.scoring,
        rank_request.at,
    )
    walk = evaluate_walk_forward(walk_request)
    (directory / "ranking-request.json").write_text(rank_request.model_dump_json(indent=2) + "\n")
    (directory / "walk-forward-request.json").write_text(
        walk_request.model_dump_json(indent=2) + "\n"
    )
    (directory / "monte-carlo-request.json").write_text(json.dumps(mc_request, indent=2) + "\n")
    (directory / "dataset.json").write_text(dataset.model_dump_json(indent=2) + "\n")
    (directory / "experiment.json").write_text(spec.model_dump_json(indent=2) + "\n")
    market = MarketStore(directory / "research.duckdb")
    try:
        store = ResearchStore(market)
        report_id = store.put(
            "backtest",
            result.model_dump(mode="json"),
            dataset_ids=(dataset.dataset_id,),
            code_version=dataset.code_version,
            now=times[-1],
            export_policy="synthetic_fixture",
        )
        store.export(report_id, directory / "backtest.json")
        store.export(report_id, directory / "backtest.csv")
        for kind, payload in (
            ("regime", regime.model_dump(mode="json")),
            ("monte_carlo", mc),
            ("ranking", ranking),
            ("walk_forward", walk),
        ):
            key = store.put(
                kind,
                payload,
                dataset_ids=(dataset.dataset_id,),
                code_version=dataset.code_version,
                now=times[-1],
                export_policy="synthetic_fixture",
            )
            store.export(key, directory / (kind + ".json"))
    finally:
        market.close()
    return {
        "research_only": True,
        "synthetic": True,
        "dataset_id": dataset.dataset_id,
        "run_id": result.run_id,
        "performance": result.performance,
        "regimes": regime.labels,
        "monte_carlo": mc,
        "orders": len(result.orders),
        "ranking_decision": ranking["decision"],
        "walk_forward_folds": len(walk),
        "closed_trades": len(result.trades),
        "risk_rejections": [j for j in result.journal if j["kind"] == "risk_rejection"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo")
    demo.add_argument("--directory", type=Path, default=Path(".cache/phase5/demo"))
    for command in ("backtest", "portfolio", "compare"):
        p = sub.add_parser(command)
        p.add_argument("--dataset", type=Path, required=True)
        p.add_argument(
            "--spec", type=Path, required=True, nargs="+" if command == "compare" else None
        )
        p.add_argument("--driver", choices=("replay", "lumibot"), default="replay")
        p.add_argument("--output", type=Path, required=True)
    p = sub.add_parser("regime")
    p.add_argument("--dataset", type=Path, required=True)
    p.add_argument("--symbol", required=True)
    p.add_argument("--as-of", type=datetime.fromisoformat, required=True)
    p.add_argument("--config", type=Path)
    p.add_argument("--output", type=Path, required=True)
    for command in ("rank", "walk-forward", "monte-carlo"):
        p = sub.add_parser(command)
        p.add_argument("--request", type=Path, required=True)
        p.add_argument("--output", type=Path, required=True)
    p = sub.add_parser("export")
    p.add_argument("--db", type=Path, required=True)
    p.add_argument("--report-id", required=True)
    p.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "demo":
        print(json.dumps(synthetic_demo(args.directory), indent=2))
        return
    if args.command == "export":
        store = MarketStore(args.db)
        try:
            ResearchStore(store).export(args.report_id, args.output)
        finally:
            store.close()
        return
    if args.command in {"backtest", "portfolio", "compare", "regime"}:
        dataset = HistoricalDataset.model_validate_json(args.dataset.read_text())
        if dataset.data_export_policy == "local_only":
            raise ValueError("JSON output requires explicit dataset/license export permission")
        if args.command == "regime":
            cfg = (
                RegimeConfig.model_validate_json(args.config.read_text())
                if args.config
                else RegimeConfig()
            )
            payload = classify(dataset.view(args.as_of), args.symbol, cfg).model_dump(mode="json")
        elif args.command == "compare":
            results = [
                evaluate_experiment(
                    dataset, Experiment.model_validate_json(path.read_text()), driver=args.driver
                )
                for path in args.spec
            ]
            common = [tuple(p.at for p in r.equity) for r in results]
            if len(set(common)) != 1:
                raise ValueError("Comparisons require identical evaluation clocks")
            payload = {
                "runs": [r.model_dump(mode="json") for r in results],
                "correlations": correlations(
                    {
                        str(n): tuple(
                            b.equity / a.equity - 1
                            for a, b in zip(r.equity, r.equity[1:], strict=False)
                        )
                        for n, r in enumerate(results)
                    }
                ),
            }
        else:
            spec = Experiment.model_validate_json(args.spec.read_text())
            payload = evaluate_experiment(dataset, spec, driver=args.driver).model_dump(mode="json")
    else:
        raw = args.request.read_text()
        if args.command == "rank":
            request = RankingRequest.model_validate_json(raw)
            payload = recommend(
                request.candidates,
                request.regime,
                request.account,
                request.portfolio,
                request.markets,
                RiskEngine(request.risk_limits),
                request.scoring,
                request.at,
            )
        elif args.command == "walk-forward":
            payload = evaluate_walk_forward(WalkForwardRequest.model_validate_json(raw))
        else:
            request = json.loads(raw)
            payload = monte_carlo(
                tuple(request["observations"]),
                MonteCarloConfig.model_validate(request["config"]),
                adverse_return_shock=request.get("adverse_return_shock", 0),
            )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
