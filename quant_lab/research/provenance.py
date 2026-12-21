"""Portable quantitative-worker implementation and dependency identity."""

from importlib.metadata import PackageNotFoundError, version
from importlib.resources import files

from quant_lab.execution.domain import fingerprint


def quantitative_identity():
    root = files("quant_lab")
    paths = (
        "utils/time.py",
        "research/datasets.py",
        "research/statistics.py",
        "research/factors.py",
        "research/regimes.py",
        "research/ml.py",
        "research/discovery.py",
        "research/allocation.py",
        "research/monitoring.py",
        "research/provenance.py",
        "models/forecasting/classical.py",
        "backtests/replay.py",
        "backtests/validation.py",
        "data/processing/history.py",
        "strategies/construction.py",
        "strategies/payoff.py",
        "strategies/analysis.py",
        "data/scanner.py",
        "models/regime_detection/rules.py",
        "models/pricing/european.py",
        "risk/engine.py",
        "risk/market.py",
        "terminal/jobs.py",
        "terminal/quantitative.py",
        "terminal/schemas.py",
    )
    dependencies = {}
    for package in (
        "numpy",
        "pandas",
        "scipy",
        "statsmodels",
        "scikit-learn",
        "pydantic",
        "lumibot",
    ):
        try:
            dependencies[package] = version(package)
        except PackageNotFoundError:
            dependencies[package] = None
    return {
        "source_id": fingerprint({p: root.joinpath(p).read_text() for p in paths}),
        "dependencies": dependencies,
    }
