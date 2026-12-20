"""Bounded typed HTTP contracts. No Python, shell, URL or file-path execution input."""

from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, SecretStr

from quant_lab.backtests.cli import Experiment, RankingRequest, WalkForwardRequest
from quant_lab.backtests.replay import BacktestResult
from quant_lab.backtests.validation import MonteCarloConfig
from quant_lab.data.models import Record
from quant_lab.data.processing.history import HistoricalDataset
from quant_lab.execution.domain import (
    AccountState,
    MarketState,
    OrderIntent,
    PortfolioState,
    RiskLimits,
)
from quant_lab.models.pricing.european import ModelInputs
from quant_lab.models.regime_detection.rules import RegimeConfig
from quant_lab.strategies.construction import StrategyProposal

Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,128}$")]


class Envelope(Record):
    data: object
    request_id: str
    environment: Literal["demo", "research"]
    currency: Literal["USD"] = "USD"
    units: str = "prices per share; explicit multiplier; theta/day; vega/rho per percentage point"


class LoginRequest(Record):
    token: SecretStr = Field(min_length=32, max_length=512, repr=False)


class DatasetUpload(Record):
    dataset: HistoricalDataset
    title: str = Field(min_length=1, max_length=120)
    shared: bool = False
    retention_hours: float = Field(gt=0, le=168)


class WorkspaceInput(Record):
    kind: Literal[
        "note", "watchlist", "preferences", "strategy", "scenario", "experiment", "research"
    ]
    title: str = Field(min_length=1, max_length=120)
    tags: tuple[str, ...] = Field(default=(), max_length=20)
    payload: dict


class BuildRequest(Record):
    dataset_id: Identifier
    as_of: AwareDatetime
    strategy_id: str
    expiration: date
    strikes: tuple[float, ...] = Field(min_length=1, max_length=4)
    quantity: int = Field(default=1, ge=1, le=100, strict=True)
    fee_per_contract: float = Field(default=0.65, ge=0, le=100)
    risk_free_rate: float = Field(ge=-1, le=1)
    dividend_yield: float = Field(ge=-1, le=1)
    volatility: float | None = Field(default=None, gt=0, le=5)
    scenario_prices: tuple[float, ...] = Field(default=(), max_length=100)


class ScenarioRequest(Record):
    proposal: StrategyProposal
    as_of: AwareDatetime
    expires_at: AwareDatetime
    spots: tuple[float, ...] = Field(min_length=1, max_length=30)
    volatilities: tuple[float, ...] = Field(min_length=1, max_length=20)
    elapsed_days: tuple[float, ...] = Field(min_length=1, max_length=20)
    risk_free_rate: float = Field(ge=-1, le=1)
    dividend_yield: float = Field(ge=-1, le=1)
    fee_per_contract: float = Field(ge=0, le=100)


class ContractComparison(Record):
    underlying: str = Field(min_length=1, max_length=32)
    as_of: AwareDatetime
    symbols: tuple[str, ...] = Field(min_length=1, max_length=6)
    risk_free_rate: float = Field(ge=-1, le=1)
    dividend_yield: float = Field(ge=-1, le=1)
    volatility: float | None = Field(default=None, gt=0, le=5)


class RegimeRequest(Record):
    dataset_id: Identifier
    symbol: str = Field(min_length=1, max_length=32)
    as_of: AwareDatetime
    config: RegimeConfig = Field(default_factory=RegimeConfig)


class RiskRequest(Record):
    intent: OrderIntent
    account: AccountState
    portfolio: PortfolioState
    market: MarketState
    limits: RiskLimits | None
    as_of: AwareDatetime


class BacktestJob(Record):
    operation: Literal["backtest"]
    dataset_id: Identifier
    experiment: Experiment
    driver: Literal["replay", "lumibot"] = "replay"


class MonteCarloJob(Record):
    operation: Literal["monte_carlo"]
    observations: tuple[float, ...] = Field(min_length=3, max_length=10000)
    config: MonteCarloConfig
    adverse_return_shock: float = Field(default=0, gt=-1, le=0)


class WalkForwardJob(Record):
    operation: Literal["walk_forward"]
    request: WalkForwardRequest


class ReportJob(Record):
    operation: Literal["report"]
    backtest_job_id: Identifier
    benchmark_job_id: Identifier | None = None


class RankJob(Record):
    operation: Literal["ranking"]
    request: RankingRequest
    # Candidate proposals embed quote snapshots; never persist them indefinitely.
    retention_hours: float = Field(gt=0, le=168)


JobRequest = Annotated[
    BacktestJob | MonteCarloJob | WalkForwardJob | ReportJob | RankJob,
    Field(discriminator="operation"),
]


class PricingRequest(Record):
    inputs: ModelInputs
    multiplier: float = Field(gt=0, le=10000)
    signed_contracts: int = Field(ge=-10000, le=10000)


class ReportInput(Record):
    result: BacktestResult
    benchmark: BacktestResult | None = None
