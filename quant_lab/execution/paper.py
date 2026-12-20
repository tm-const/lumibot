"""Read-only paper account access. No order submission API is exposed."""

from quant_lab.config.settings import Settings


def paper_account_client(settings: Settings, *, raw_data: bool = False, policy=None):
    settings.require_alpaca()
    from alpaca.trading.client import TradingClient

    # The endpoint cannot be overridden by configuration or caller kwargs.
    kwargs = {"raw_data": True} if raw_data else {}
    from quant_lab.data.providers.transport import ReadPolicy
    from quant_lab.execution.readonly import AccountReader

    client = TradingClient(
        settings.alpaca_api_key, settings.alpaca_api_secret, paper=True, **kwargs
    )
    return AccountReader(client, policy or ReadPolicy())


class ExecutionDisabledError(RuntimeError):
    pass


class PaperExecution:
    """Future risk-gated native package execution boundary; submission remains disabled."""

    def __init__(self, settings: Settings):
        settings.assert_paper_only()

    def submit(self, order: object) -> None:
        raise ExecutionDisabledError(
            "Order submission requires future risk/execution qualification"
        )
