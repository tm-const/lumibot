"""Narrow SDK facades. No public HTTP, order submission or cancellation methods."""

from quant_lab.data.providers.transport import ReadPolicy, protect_sdk


class AccountReader:
    __slots__ = ("_client",)

    def __init__(self, client, policy: ReadPolicy):
        if client._base_url + "/" + client._api_version != "https://paper-api.alpaca.markets/v2":
            raise ValueError("Only the fixed Alpaca paper endpoint is permitted")
        self._client = protect_sdk(client, policy)

    @property
    def endpoint(self):
        return "https://paper-api.alpaca.markets/v2"

    def get_account(self):
        return self._client.get_account()

    def get_all_positions(self):
        return self._client.get_all_positions()

    def get_option_contracts(self, request):
        return self._client.get_option_contracts(request)

    def get_orders(self, request):
        return self._client.get_orders(request)

    def get_order_by_client_id(self, client_id):
        return self._client.get_order_by_client_id(client_id)

    def get_clock(self):
        return self._client.get_clock()

    def get_calendar(self, request):
        return self._client.get_calendar(request)

    def close(self):
        self._client._session.close()


class StockReader:
    __slots__ = ("_client",)

    def __init__(self, client, policy):
        self._client = protect_sdk(client, policy)

    def get_stock_bars(self, request):
        return self._client.get_stock_bars(request)

    def get_stock_latest_trade(self, request):
        return self._client.get_stock_latest_trade(request)

    def close(self):
        self._client._session.close()


class OptionReader:
    __slots__ = ("_client",)

    def __init__(self, client, policy):
        self._client = protect_sdk(client, policy)

    def get_option_chain(self, request):
        return self._client.get_option_chain(request)

    def close(self):
        self._client._session.close()
