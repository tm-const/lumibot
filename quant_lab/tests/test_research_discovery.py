"""Quote-based typed rule discovery preserves native replay risk gates."""

from datetime import timedelta

from quant_lab.research.datasets import FeatureConfig


def test_discovery_uses_native_replay_and_preserves_risk_rejections():
    from quant_lab.backtests.examples import example_dataset, example_order, example_policy
    from quant_lab.backtests.validation import Fold
    from quant_lab.research.discovery import DiscoveryPlan, RuleCandidate, discover

    data, original_times = example_dataset()
    times = tuple(original_times[0] + timedelta(minutes=i) for i in range(37))
    latest = [e for e in data.events if e.event_time == original_times[-1]]
    additions = tuple(
        e.model_copy(update={"event_time": at, "available_at": at})
        for at in times[5:]
        for e in latest
    )
    data = data.model_copy(update={"events": (*data.events, *additions), "created_at": times[-1]})
    legs = example_order(data, times[0]).legs
    candidate = RuleCandidate(
        strategy_id="bull_call_spread",
        legs=legs,
        feature="close",
        comparison="ge",
        threshold=0,
        holding_steps=1,
        packages=1,
        maximum_entry_cash_per_package=1000,
        maximum_exit_cash_per_package=1000,
    )
    plan = DiscoveryPlan(
        hypothesis="Synthetic quote-backed strategy research",
        features=FeatureConfig(
            symbol="DEMO",
            timestamps=times,
            features=("close",),
            interval_seconds=60,
            periods_per_year=252 * 390,
            maximum_bar_age_seconds=60,
            maximum_quote_age_seconds=60,
        ),
        fold=Fold(
            train_start=times[0],
            train_end=times[12],
            validation_end=times[24],
            test_end=times[36],
            purge_seconds=0,
            embargo_seconds=0,
        ),
        policy=example_policy(),
        candidates=(candidate,),
        maximum_trials=1,
        seed=1,
        minimum_closed_trades=1,
        evaluate_test=True,
    )
    report = discover(data, plan)
    assert report["trials"][0]["status"] == "evaluated"
    assert report["out_of_sample"]["closed_trades"] >= 1
    assert report["robustness"]["passed"] is False
    denied = plan.model_copy(
        update={"policy": plan.policy.model_copy(update={"maximum_loss_per_trade": 1})}
    )
    failed = discover(data, denied)
    assert failed["trials"][0]["status"] == "rejected"
    assert failed["state"] == "rejected" and failed["selected_trial"] is None


