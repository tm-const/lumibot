# Planned service permissions

Registry tool identifiers are bounded to retained market/options, European pricing,
strategy registry, regimes, saved backtests, portfolio results, risk explanations,
owned evidence and hypotheses. They are planned service scopes, not an exposed
arbitrary tool-call API. Roles have no brokerage mutation, approval, account,
credential, shell, environment-switching or unrestricted MCP capability.

Before native activation, bind each scope to existing typed quantitative services
and the requesting actor, not a strategy's unbounded broker object. Review model
provider egress separately from data-provider access. A model must never grant
itself new scopes, approve its own candidate, or override deterministic risk.
The upstream platform's general capabilities and provider choices remain unchanged.
