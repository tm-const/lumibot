# Registry contracts

research_models.py defines sixteen planned roles: supervisor, macro, cross_asset,
technical, fundamental, news, commentary, options, quantitative, strategy,
validation, portfolio, risk_review, bull, bear and neutral. These are typed
capability contracts, **not running specialist agents**. All are disabled,
allow_trading=False, without a selected model or prompt version, and pending
real evaluations. The API cannot enable them or accept arbitrary tool names.

ResearchOutput requires model/agent/prompt versions, cutoff, claims, supporting
and contradictory evidence, assumptions, missing data, invalidation and status.
Calculation claims require references; reported facts/opinions require evidence.
Independent risk review cannot review its own authored candidate and cannot grant
trading authority. Native AgentManager registration is the planned inference owner;
provider capabilities, prompt qualification and safe configuration reload remain pending.
