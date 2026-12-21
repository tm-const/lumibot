"""Research contracts, not prompts or a replacement agent runtime. No provider I/O."""

from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from quant_lab.data.models import Record

Role = Literal[
    "supervisor",
    "macro",
    "cross_asset",
    "technical",
    "fundamental",
    "news",
    "commentary",
    "options",
    "quantitative",
    "strategy",
    "validation",
    "portfolio",
    "risk_review",
    "bull",
    "bear",
    "neutral",
]
ResearchTool = Literal[
    "retained_market",
    "retained_options",
    "european_pricing",
    "strategy_registry",
    "regimes",
    "saved_backtest",
    "portfolio_result",
    "risk_explanation",
    "owned_evidence",
    "owned_hypotheses",
]


class ResearchBudget(Record):
    maximum_agents: int = Field(ge=1, le=16, strict=True)
    maximum_rounds: int = Field(ge=1, le=5, strict=True)
    maximum_tool_calls: int = Field(ge=1, le=100, strict=True)
    maximum_model_calls: int = Field(ge=1, le=50, strict=True)
    maximum_seconds: int = Field(ge=1, le=600, strict=True)
    maximum_tokens: int = Field(ge=1, le=1000000, strict=True)
    maximum_estimated_usd: Decimal = Field(ge=0, le=100)


class AgentDefinition(Record):
    agent_id: Role
    version: str
    native_runtime: Literal["lumibot"] = "lumibot"
    allowed_tools: tuple[ResearchTool, ...]
    model_id: str | None = None
    prompt_version: str | None = None
    enabled: Literal[False] = False
    allow_trading: Literal[False] = False
    qualification: Literal["pending_real_evals"] = "pending_real_evals"


def registry():
    tools = {
        "macro": ("owned_evidence",),
        "cross_asset": ("retained_market", "regimes"),
        "technical": ("retained_market", "regimes"),
        "fundamental": ("owned_evidence",),
        "news": ("owned_evidence",),
        "commentary": ("owned_evidence", "owned_hypotheses"),
        "options": ("retained_options", "european_pricing"),
        "quantitative": ("retained_market", "saved_backtest"),
        "strategy": ("strategy_registry", "retained_options", "saved_backtest"),
        "validation": ("saved_backtest",),
        "portfolio": ("portfolio_result",),
        "risk_review": ("risk_explanation", "owned_evidence", "saved_backtest"),
        "bull": ("owned_evidence",),
        "bear": ("owned_evidence",),
        "neutral": ("owned_evidence",),
        "supervisor": ("owned_evidence", "owned_hypotheses"),
    }
    return tuple(
        AgentDefinition(agent_id=role, version="research-contract-1", allowed_tools=allowed)
        for role, allowed in tools.items()
    )


class ResearchClaim(Record):
    text: str = Field(min_length=1, max_length=3000)
    nature: Literal[
        "reported_observation",
        "calculation_reference",
        "opinion",
        "model_inference",
        "hypothetical_forecast",
        "unsupported_claim",
    ]
    evidence_ids: tuple[str, ...] = Field(default=(), max_length=50)
    calculation_ids: tuple[str, ...] = Field(default=(), max_length=20)

    @model_validator(mode="after")
    def attributed(self):
        if self.nature == "calculation_reference" and not self.calculation_ids:
            raise ValueError("Authoritative calculations must reference saved backend output")
        if self.nature in {"reported_observation", "opinion"} and not self.evidence_ids:
            raise ValueError("Attributed claims require evidence")
        return self


class ResearchOutput(Record):
    run_id: str
    agent_id: Role
    agent_version: str
    prompt_version: str
    model_id: str
    objective: str = Field(min_length=1, max_length=4000)
    as_of: AwareDatetime
    supporting: tuple[ResearchClaim, ...]
    contradictory: tuple[ResearchClaim, ...]
    assumptions: tuple[str, ...]
    missing_data: tuple[str, ...]
    invalidation_conditions: tuple[str, ...]
    status: Literal["complete", "partial", "insufficient_evidence", "failed"]
    execution_eligible: Literal[False] = False


class IndependentRiskReview(Record):
    reviewer: Literal["risk_review"] = "risk_review"
    candidate_author: Role
    issues: tuple[str, ...]
    disposition: Literal["challenge", "reject", "insufficient_evidence"]
    trading_authority: Literal[False] = False

    @model_validator(mode="after")
    def independent(self):
        if self.candidate_author == self.reviewer:
            raise ValueError("Candidate author cannot independently review its own proposal")
        return self
