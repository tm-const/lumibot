# Alpaca paper prerequisites

The fixed trading root is `https://paper-api.alpaca.markets/v2`. Use only
`ALPACA_API_KEY`, `ALPACA_API_SECRET`, `ALPACA_IS_PAPER=true`, and the existing
paper/dry-run configuration in `.env.example`. Supply secrets to the server
environment or an explicitly selected private configuration; never to browser
storage, URLs, tracked files or test fixtures. Do not silently search dotenv files.

Existing `paper_account_client` returns the GET-only `AccountReader`;
`BrokerPortfolioService.snapshot` checks the opaque ledger account binding,
reads balances/positions/open orders, and blocks unmatched attribution. Free stock
requests explicitly use IEX; option requests use indicative data. No paid upgrade
or account entitlement is inferred. No broker connectivity was exercised here.

External submission is **not implemented/qualified** in this candidate. Required
next work: explicit account allowlist verified at the paper host; equity lifecycle
and risk integration; durable human approval bound to exact order/account and
fresh state; a nonretrying paper-only transport using the existing LumiBot adapter;
restart, unknown-outcome and cancel/replace controls; then authorized equity
acceptance. Existing option payload tests do not satisfy these requirements.
No actual order approval is requested while this path is incomplete.
