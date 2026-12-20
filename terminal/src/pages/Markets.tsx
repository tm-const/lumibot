import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, query, type MarketView } from "../api";
import type { TerminalContext } from "../context";
import {
  Card,
  Chart,
  Empty,
  Field,
  Loading,
  Metric,
  Notice,
  num,
  pct,
  Tabs,
  JsonView,
} from "../components";
export default function Markets({
  context,
  route,
}: {
  context: TerminalContext;
  route: string;
}) {
  const [search, setSearch] = useState(context.symbol);
  const [tab, setTab] = useState("Price & volume");
  const [scale, setScale] = useState<"linear" | "log">("linear");
  const [interval, setInterval] = useState(86400);
  const [overlays, setOverlays] = useState(true);
  const client = useQueryClient();
  useEffect(() => {
    setSearch(context.symbol);
  }, [context.symbol]);
  const symbols = useQuery({
    queryKey: ["symbols", context.dataset?.id, search],
    queryFn: () =>
      api<{
        items: Array<{ symbol: string; asset_class: string }>;
        total: number;
      }>(
        "/market/" +
          context.dataset?.id +
          "/symbols?" +
          query({ q: search, limit: 20 }),
      ),
    enabled: !!context.dataset,
  });
  const market = useQuery({
    queryKey: [
      "bars",
      context.dataset?.id,
      context.symbol,
      context.asOf,
      interval,
    ],
    queryFn: () =>
      api<MarketView>(
        "/market/" +
          context.dataset?.id +
          "/bars?" +
          query({ symbol: context.symbol, as_of: context.asOf, interval }),
      ),
    enabled: !!context.dataset && !!context.asOf,
  });
  if (market.isPending) return <Loading />;
  if (market.isError)
    return <Notice kind="error">{market.error.message}</Notice>;
  const data = market.data;
  const regime = data.regime;
  async function saveWatchlist() {
    await api("/research", {
      kind: "watchlist",
      title: context.symbol + " watchlist",
      tags: ["market"],
      payload: { symbols: [context.symbol], dataset_id: context.dataset?.id },
    });
    client.invalidateQueries({ queryKey: ["library"] });
    context.notify("Watchlist saved to your research library.");
  }
  const searchPanel = (
    <div className="toolbar">
      <Field label="Symbol search">
        <input
          id="symbol-search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search loaded assets"
          onKeyDown={(e) => {
            if (e.key === "Enter") context.setSymbol(search.toUpperCase());
          }}
        />
      </Field>
      <div className="symbol-results">
        {symbols.data?.items
          .filter((i) => i.asset_class === "equity")
          .map((i) => (
            <button
              key={i.symbol}
              className={context.symbol === i.symbol ? "active" : ""}
              onClick={() => context.setSymbol(i.symbol)}
            >
              {i.symbol}
            </button>
          ))}
      </div>
      <button onClick={saveWatchlist}>Save watchlist</button>
      <Field label="Timeframe">
        <select
          value={interval}
          onChange={(e) => setInterval(Number(e.target.value))}
        >
          <option value={86400}>Daily</option>
          <option value={60}>1 minute</option>
        </select>
      </Field>
    </div>
  );
  if (route === "regimes")
    return (
      <>
        {searchPanel}
        <div className="metric-grid">
          {regime.labels.map((label) => (
            <Metric
              key={label}
              label="Current classification"
              value={label.replaceAll("_", " ")}
              detail={"Rule strength " + pct(regime.strength[label])}
            />
          ))}
        </div>
        <Notice>
          Classification uses only observations available at the selected
          snapshot. Strength is deterministic, not a forecast probability.
        </Notice>
        <div className="grid-two">
          <Card title="Supporting indicators">
            <div className="indicator-grid">
              {Object.entries(regime.indicators).map(([k, v]) => (
                <Metric
                  key={k}
                  label={k.replaceAll("_", " ")}
                  value={num(v, 4)}
                />
              ))}
            </div>
          </Card>
          <Card title="Evidence and quality">
            <p>{regime.explanation.join(". ")}</p>
            <p className="caption">
              {regime.ruleset_version} · {regime.at}
            </p>
            {regime.quality.map((q) => (
              <Notice key={q} kind="warning">
                {q.replaceAll("_", " ")}
              </Notice>
            ))}
          </Card>
        </div>
        <Card title="Historical indicator transitions">
          <Chart
            data={[
              {
                x: data.indicators.map((p) => p.at),
                y: data.indicators.map((p) => p.realized_volatility),
                type: "scatter",
                mode: "lines",
                name: "Realized volatility",
                line: { color: "#63b3ee" },
              },
            ]}
            title="Historical realized volatility"
          />
        </Card>
      </>
    );
  return (
    <>
      {searchPanel}
      <Tabs
        tabs={["Price & volume", "Technical analysis", "Cross-asset & macro"]}
        selected={tab}
        onChange={setTab}
      />
      {tab === "Cross-asset & macro" ? (
        <>
          <Card title="Macroeconomic coverage">
            <Empty title="No macro release or vintage dataset is configured">
              Policy rates, yield curves, inflation and employment are
              unavailable. Configure a qualified point-in-time provider before
              macro research.
            </Empty>
          </Card>
          <Card title="Cross-asset research">
            <p>
              Choose loaded assets for independent market inspection. Aligned
              portfolio correlations are available in Portfolio; no observations
              are filled to create an overlap.
            </p>
          </Card>
        </>
      ) : (
        <>
          <div className="metric-grid">
            <Metric label="Asset" value={context.symbol} detail={data.source} />
            <Metric
              label="Latest observed close"
              value={num(data.candles.at(-1)?.close)}
              detail="Historical candle, not a live quote"
            />
            <Metric
              label="Trend regime"
              value={regime.labels[0]?.replaceAll("_", " ") ?? "unknown"}
            />
            <Metric
              label="Observed bars"
              value={data.raw_bar_count.toLocaleString()}
              detail={new Date(data.as_of).toLocaleString()}
            />
          </div>
          <Card
            title={context.symbol + " · OHLCV"}
            aside={
              <div className="inline-controls">
                <label>
                  <input
                    type="checkbox"
                    checked={overlays}
                    onChange={(e) => setOverlays(e.target.checked)}
                  />{" "}
                  Indicators
                </label>
                <button
                  onClick={() =>
                    setScale(scale === "linear" ? "log" : "linear")
                  }
                >
                  {scale === "linear" ? "Log scale" : "Linear scale"}
                </button>
              </div>
            }
          >
            {data.candles.length ? (
              <Chart
                title="Historical candlestick chart"
                height={410}
                data={[
                  {
                    type: "candlestick",
                    name: context.symbol,
                    x: data.candles.map((c) => c.at),
                    open: data.candles.map((c) => c.open),
                    high: data.candles.map((c) => c.high),
                    low: data.candles.map((c) => c.low),
                    close: data.candles.map((c) => c.close),
                    increasing: { line: { color: "#45d6bd" } },
                    decreasing: { line: { color: "#ee8479" } },
                  },
                  ...(overlays
                    ? [
                        {
                          type: "scatter" as const,
                          mode: "lines" as const,
                          name: "SMA 20",
                          x: data.indicators.map((p) => p.at),
                          y: data.indicators.map((p) => p.sma_20),
                          line: { color: "#e4bf78", width: 1.5 },
                        },
                      ]
                    : []),
                ]}
                layout={{
                  xaxis: { rangeslider: { visible: false } },
                  yaxis: { type: scale },
                }}
              />
            ) : (
              <Empty title="No completed bars at this timeframe">
                Missing data stays unavailable. Try another loaded interval or
                symbol.
              </Empty>
            )}
            <p className="chart-caption">
              As of {data.as_of} · {data.methodology}
            </p>
          </Card>
          <div className="grid-two">
            <Card title="Volume">
              <Chart
                title="Observed trading volume"
                height={200}
                data={[
                  {
                    type: "bar",
                    name: "Volume",
                    x: data.candles.map((c) => c.at),
                    y: data.candles.map((c) => c.volume),
                    marker: { color: "#377d8f" },
                  },
                ]}
              />
            </Card>
            <Card title="Momentum & RSI">
              <Chart
                title="Backend relative strength index"
                height={200}
                data={[
                  {
                    type: "scatter",
                    mode: "lines",
                    name: "RSI 14",
                    x: data.indicators.map((c) => c.at),
                    y: data.indicators.map((c) => c.rsi),
                    line: { color: "#c3a4ef" },
                  },
                ]}
                layout={{ yaxis: { range: [0, 100] } }}
              />
            </Card>
          </div>
          {tab === "Technical analysis" && (
            <>
              <div className="grid-two">
                <Card title="Volatility bands">
                  <Chart
                    title="Bollinger bands"
                    data={(
                      ["bollinger_upper", "sma_20", "bollinger_lower"] as const
                    ).map((key, index) => ({
                      type: "scatter",
                      mode: "lines",
                      name: key,
                      x: data.indicators.map((p) => p.at),
                      y: data.indicators.map((p) => p[key]),
                      line: {
                        color: ["#63b3ee", "#e4bf78", "#63b3ee"][index],
                        width: 1.3,
                      },
                    }))}
                  />
                </Card>
                <Card title="MACD">
                  <Chart
                    title="MACD and signal"
                    data={["macd", "macd_signal"].map((key, index) => ({
                      type: "scatter",
                      mode: "lines",
                      name: key,
                      x: data.indicators.map((p) => p.at),
                      y: data.indicators.map((p) => p[key]),
                      line: { color: index ? "#e4bf78" : "#63b3ee" },
                    }))}
                  />
                </Card>
              </div>
              <ManualLevels context={context} />
            </>
          )}
        </>
      )}
    </>
  );
}
function ManualLevels({ context }: { context: TerminalContext }) {
  const [high, setHigh] = useState("110");
  const [low, setLow] = useState("90");
  return (
    <Card title="Manual research annotations">
      <p className="subtle">
        Save analyst-selected levels separately from observed prices. Automatic
        support/resistance projections are not qualified.
      </p>
      <div className="toolbar">
        <Field label="Selected high">
          <input
            type="number"
            value={high}
            onChange={(e) => setHigh(e.target.value)}
          />
        </Field>
        <Field label="Selected low">
          <input
            type="number"
            value={low}
            onChange={(e) => setLow(e.target.value)}
          />
        </Field>
        <button
          onClick={async () => {
            await api("/research", {
              kind: "scenario",
              title: context.symbol + " manual levels",
              tags: ["manual"],
              payload: {
                symbol: context.symbol,
                high: Number(high),
                low: Number(low),
                basis: "analyst_selected",
                as_of: context.asOf,
              },
            });
            context.notify(
              "Manual annotations saved; these are not model predictions.",
            );
          }}
        >
          Save selected levels
        </button>
      </div>
    </Card>
  );
}
