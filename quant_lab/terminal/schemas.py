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
from quant_lab.research.allocation import AllocationRequest
from quant_lab.research.datasets import FeatureConfig, LabelConfig
from quant_lab.research.discovery import DiscoveryPlan
from quant_lab.research.factors import FactorRequest
from quant_lab.research.ml import MLPlan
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


class FeatureJob(Record):
    operation: Literal["features"]
    dataset_id: Identifier
    config: FeatureConfig
    label: LabelConfig | None = None


class MLJob(Record):
    operation: Literal["model_training"]
    dataset_id: Identifier
    plan: MLPlan


class DiscoveryJob(Record):
    operation: Literal["strategy_discovery"]
    dataset_id: Identifier
    plan: DiscoveryPlan


class StatisticsJob(Record):
    operation: Literal["statistics"]
    dataset_id: Identifier
    features: FeatureConfig
    seed: int = Field(ge=0, le=2**32 - 1, strict=True)
    block_length: int = Field(ge=2, le=100)
    hac_lags: int = Field(ge=0, le=30)
    bootstrap_samples: int = Field(default=300, ge=100, le=2000)


class TemporalJob(Record):
    operation: Literal["temporal_research"]
    dataset_id: Identifier
    features: FeatureConfig
    ar_lags: int = Field(ge=1, le=5)
    steps: int = Field(ge=1, le=20)
    ewma_decay: float = Field(gt=0, lt=1)
    training_observations: int = Field(ge=40, le=400)
    window: int = Field(ge=5, le=30)
    clusters: int = Field(ge=2, le=3)
    seed: int = Field(ge=0, le=2**32 - 1, strict=True)


class FactorJob(Record):
    operation: Literal["factor_research"]
    request: FactorRequest
    retention_hours: float = Field(gt=0, le=168)


class AllocationJob(Record):
    operation: Literal["portfolio_optimization"]
    request: AllocationRequest
    retention_hours: float = Field(gt=0, le=168)


class DriftJob(Record):
    operation: Literal["model_monitoring"]
    model_id: Identifier
    dataset_id: Identifier
    features: FeatureConfig
    maximum_standardized_mean_shift: float = Field(gt=0, le=20)
    maximum_missing_fraction: float = Field(ge=0, le=1)
    maximum_training_age_days: int = Field(ge=1, le=3650)


class OptionsComparisonJob(Record):
    operation: Literal["options_research"]
    dataset_id: Identifier
    requests: tuple[BuildRequest, ...] = Field(min_length=1, max_length=20)
    minimum_open_interest: int = Field(ge=0)
    minimum_volume: int = Field(ge=0)
    maximum_spread_fraction: float = Field(gt=0, le=1)
    risk_limits: RiskLimits | None


class StressJob(Record):
    operation: Literal["stress_research"]
    request: ScenarioRequest
    retention_hours: float = Field(gt=0, le=168)


JobRequest = Annotated[
    BacktestJob
    | MonteCarloJob
    | WalkForwardJob
    | ReportJob
    | RankJob
    | FeatureJob
    | MLJob
    | DiscoveryJob
    | StatisticsJob
    | TemporalJob
    | FactorJob
    | AllocationJob
    | DriftJob
    | OptionsComparisonJob
    | StressJob,
    Field(discriminator="operation"),
]


class PricingRequest(Record):
    inputs: ModelInputs
    multiplier: float = Field(gt=0, le=10000)
    signed_contracts: int = Field(ge=-10000, le=10000)


class ReportInput(Record):
    result: BacktestResult
    benchmark: BacktestResult | None = None
