"""Lazy SDK construction only. Import and factory construction do not fetch market data."""

from quant_lab.config.settings import Settings


def alpaca_market_data_clients(settings: Settings, *, raw_data: bool = False, policy=None):
    settings.require_alpaca()
    from alpaca.data.historical import OptionHistoricalDataClient, StockHistoricalDataClient

    from quant_lab.data.providers.transport import ReadPolicy
    from quant_lab.execution.readonly import OptionReader, StockReader

    shared = policy or ReadPolicy()

    return (
        StockReader(
            StockHistoricalDataClient(
                settings.alpaca_api_key, settings.alpaca_api_secret, raw_data=raw_data
            ),
            shared,
        ),
        OptionReader(
            OptionHistoricalDataClient(
                settings.alpaca_api_key, settings.alpaca_api_secret, raw_data=raw_data
            ),
            shared,
        ),
    )


def databento_metadata_client(settings: Settings):
    settings.require_databento()
    import databento as db

    return db.Historical(key=settings.databento_api_key)
