"""Content identity for the installed research implementation, independent of file paths."""

from importlib.metadata import version
from importlib.resources import files
from platform import python_version

from quant_lab.execution.domain import fingerprint

MODULES = (
    "utils/time.py",
    "backtests/replay.py",
    "backtests/metrics.py",
    "backtests/validation.py",
    "backtests/lumibot_adapter.py",
    "data/processing/history.py",
    "models/regime_detection/rules.py",
    "strategies/selection.py",
    "risk/engine.py",
    "risk/market.py",
    "portfolio/management.py",
)


def implementation_identity():
    root = files("quant_lab")
    sources = {name: root.joinpath(name).read_text() for name in MODULES}
    versions = {
        name: version(name)
        for name in (
            "quant-platform-lab",
            "lumibot",
            "numpy",
            "pandas-market-calendars",
            "pydantic",
        )
    }
    versions["python"] = python_version()
    # Includes the actual pinned framework algorithm; no installation path is persisted.
    framework = files("lumibot").joinpath("backtesting/backtesting_broker.py").read_text()
    return {
        "implementation_id": fingerprint({"sources": sources, "framework": framework}),
        "versions": versions,
    }
