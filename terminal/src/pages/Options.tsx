import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import {
  api,
  query,
  submitJob,
  type Analysis,
  type OptionRow,
  type Scenario,
  type Strategy,
  type Job,
} from "../api";
import type { TerminalContext } from "../context";
import {
  Card,
  Chart,
  Empty,
  Field,
  JsonView,
  Loading,
  Metric,
  Notice,
  Table,
  Tabs,
  cash,
  num,
  pct,
} from "../components";
export default function Options({
  context,
  route,
}: {
  context: TerminalContext;
  route: string;
}) {
  if (route === "builder") return <Builder context={context} />;
  if (route === "scanner") return <Scanner context={context} />;
  if (route === "volatility") return <Volatility context={context} />;
  return <Chain context={context} />;
}
function useChain(
  context: TerminalContext,
  filters: Record<string, string | number | undefined> = {},
) {
  return useQuery({
    queryKey: [
      "chain",
      context.dataset?.id,
      context.symbol,
      context.asOf,
      filters,
    ],
    queryFn: () =>
      api<{ items: OptionRow[]; total: number; note: string }>(
        "/options/" +
          context.dataset?.id +
          "?" +
          query({
            underlying: context.symbol,
            as_of: context.asOf,
            limit: 200,
            ...filters,
          }),
      ),
    enabled: !!context.dataset && !!context.asOf,
  });
}
function Chain({ context }: { context: TerminalContext }) {
  const [right, setRight] = useState("");
  const [expiration, setExpiration] = useState("");
  const [minimum, setMinimum] = useState("");
  const [maximum, setMaximum] = useState("");
  const [oi, setOI] = useState("");
  const [sort, setSort] = useState("strike");
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<OptionRow[]>([]);
  const [columns, setColumns] = useState(false);
  const [advanced, setAdvanced] = useState<Record<string, string>>({});
  const [rate, setRate] = useState("0.04");
  const [yieldRate, setYieldRate] = useState("0");
  const [volatility, setVolatility] = useState("");
  const comparison = useMutation({
    mutationFn: () =>
      api<{
        items: Array<{
          symbol: string;
          theoretical_price: number | null;
          midpoint_minus_model: number | null;
          warnings: string[];
        }>;
        interpretation: string;
      }>("/options/" + context.dataset?.id + "/compare", {
        underlying: context.symbol,
        as_of: context.asOf,
        symbols: selected.map((r) => r.symbol),
        risk_free_rate: Number(rate),
        dividend_yield: Number(yieldRate),
        volatility: volatility ? Number(volatility) : null,
      }),
  });
  const filters = {
    ...Object.fromEntries(
      Object.entries(advanced)
        .filter(([, v]) => v !== "")
        .map(([k, v]) => [
          k,
          k === "moneyness" || k.startsWith("expiration_") ? v : Number(v),
        ]),
    ),
    right: right || undefined,
    expiration: expiration || undefined,
    min_strike: minimum ? Number(minimum) : undefined,
    max_strike: maximum ? Number(maximum) : undefined,
    min_oi: oi ? Number(oi) : undefined,
    sort,
    offset: page * 50,
    limit: 50,
  };
  const chain = useChain(context, filters);
  const universe = useChain(context, { limit: 200 });
  useEffect(() => {
    setPage(0);
    setSelected([]);
  }, [context.dataset?.id, right, expiration, minimum, maximum, oi, advanced]);
  useEffect(
    () => comparison.reset(),
    [selected, rate, yieldRate, volatility, context.asOf],
  );
  const tableColumns: ColumnDef<OptionRow>[] = [
    {
      id: "compare",
      header: "Compare",
      cell: ({ row }) => (
        <input
          type="checkbox"
          aria-label={"Compare " + row.original.symbol}
          checked={selected.some((r) => r.symbol === row.original.symbol)}
          onChange={(e) =>
            setSelected(
              e.target.checked
                ? [...selected.slice(-5), row.original]
                : selected.filter((r) => r.symbol !== row.original.symbol),
            )
          }
        />
      ),
    },
    {
      accessorKey: "symbol",
      header: "Contract",
      cell: (i) => (
        <span className="contract-symbol">{i.getValue<string>()}</span>
      ),
    },
    { accessorKey: "expiration", header: "Expiry" },
    {
      accessorKey: "strike",
      header: "Strike",
      cell: (i) => num(i.getValue<number>()),
    },
    { accessorKey: "right", header: "Type" },
    {
      accessorKey: "bid",
      header: "Bid",
      cell: (i) => num(i.getValue<number | null>()),
    },
    {
      accessorKey: "ask",
      header: "Ask",
      cell: (i) => num(i.getValue<number | null>()),
    },
    {
      accessorKey: "midpoint",
      header: "Mid",
      cell: (i) => num(i.getValue<number | null>()),
    },
    {
      accessorKey: "iv",
      header: "IV",
      cell: (i) => pct(i.getValue<number | null>()),
    },
    {
      id: "delta",
      header: "Delta",
      cell: (i) => num(i.row.original.greeks?.delta, 3),
    },
    {
      accessorKey: "open_interest",
      header: "OI",
      cell: (i) => num(i.getValue<number | null>(), 0),
    },
    {
      accessorKey: "quality",
      header: "Quality",
      cell: (i) => (
        <span
          className={"pill " + (i.row.original.quality.length ? "warn" : "")}
        >
          {i.row.original.quality.length
            ? i.row.original.quality.join(", ")
            : "at snapshot"}
        </span>
      ),
    },
    ...(columns
      ? ([
          {
            id: "theta",
            header: "Theta/day",
            cell: (i: { row: { original: OptionRow } }) =>
              num(i.row.original.greeks?.theta, 4),
          },
          {
            id: "vega",
            header: "Vega/pp",
            cell: (i: { row: { original: OptionRow } }) =>
              num(i.row.original.greeks?.vega, 4),
          },
          { accessorKey: "volume", header: "Volume" },
          {
            id: "gamma",
            header: "Gamma",
            cell: (i: { row: { original: OptionRow } }) =>
              num(i.row.original.greeks?.gamma, 4),
          },
          {
            id: "rho",
            header: "Rho/pp",
            cell: (i: { row: { original: OptionRow } }) =>
              num(i.row.original.greeks?.rho, 4),
          },
          { accessorKey: "last_trade", header: "Last trade" },
          { accessorKey: "intrinsic", header: "Intrinsic" },
          { accessorKey: "midpoint_extrinsic", header: "Mid extrinsic" },
          { accessorKey: "dte", header: "DTE" },
          { accessorKey: "analytics_time", header: "Analytics UTC" },
          { accessorKey: "volume_date", header: "Volume date" },
          { accessorKey: "open_interest_date", header: "OI date" },
          { accessorKey: "multiplier", header: "Multiplier" },
          { accessorKey: "moneyness", header: "Moneyness" },
          { accessorKey: "event_time", header: "Quote UTC" },
        ] as ColumnDef<OptionRow>[])
      : []),
  ];
  return (
    <>
      <div className="toolbar wrap">
        <Field label="Option type">
          <select value={right} onChange={(e) => setRight(e.target.value)}>
            <option value="">Calls & puts</option>
            <option value="call">Calls</option>
            <option value="put">Puts</option>
          </select>
        </Field>
        <Field label="Expiration">
          <select
            value={expiration}
            onChange={(e) => setExpiration(e.target.value)}
          >
            <option value="">All expirations</option>
            {[...new Set(universe.data?.items.map((r) => r.expiration))].map(
              (exp) => (
                <option key={exp}>{exp}</option>
              ),
            )}
          </select>
        </Field>
        <Field label="Minimum strike">
          <input
            type="number"
            value={minimum}
            onChange={(e) => setMinimum(e.target.value)}
          />
        </Field>
        <Field label="Maximum strike">
          <input
            type="number"
            value={maximum}
            onChange={(e) => setMaximum(e.target.value)}
          />
        </Field>
        <Field label="Minimum OI">
          <input
            type="number"
            value={oi}
            onChange={(e) => setOI(e.target.value)}
          />
        </Field>
        <Field label="Sort">
          <select value={sort} onChange={(e) => setSort(e.target.value)}>
            {[
              "strike",
              "expiration",
              "iv",
              "volume",
              "open_interest",
              "spread",
              "dte",
            ].map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </Field>
      </div>
      <details className="card">
        <summary>Advanced chain filters</summary>
        <div className="form-grid">
          {[
            ["min_volume", "Minimum daily volume"],
            ["max_spread", "Maximum bid–ask spread"],
            ["min_iv", "Minimum IV (fraction)"],
            ["max_iv", "Maximum IV (fraction)"],
            ["min_delta", "Minimum delta"],
            ["max_delta", "Maximum delta"],
            ["min_premium", "Minimum midpoint premium"],
            ["max_premium", "Maximum midpoint premium"],
            ["expiration_start", "Expiration from"],
            ["expiration_end", "Expiration through"],
          ].map(([key, label]) => (
            <Field key={key} label={label}>
              <input
                type={key.startsWith("expiration_") ? "date" : "number"}
                step="any"
                value={advanced[key] ?? ""}
                onChange={(e) =>
                  setAdvanced({ ...advanced, [key]: e.target.value })
                }
              />
            </Field>
          ))}
          <Field label="Moneyness">
            <select
              value={advanced.moneyness ?? ""}
              onChange={(e) =>
                setAdvanced({ ...advanced, moneyness: e.target.value })
              }
            >
              <option value="">All</option>
              {["ATM", "ITM", "OTM"].map((m) => (
                <option key={m}>{m}</option>
              ))}
            </select>
          </Field>
        </div>
      </details>
      <Notice>
        Historical snapshot · {context.asOf}. Missing last trades and analytics
        remain unavailable. Midpoints are research marks.
      </Notice>
      <Card
        title={`${context.symbol} options`}
        aside={
          <button onClick={() => setColumns(!columns)}>
            {columns ? "Compact columns" : "More columns"}
          </button>
        }
      >
        {chain.isPending ? (
          <Loading />
        ) : chain.isError ? (
          <Notice kind="error">{chain.error.message}</Notice>
        ) : (
          <>
            <Table
              rows={chain.data.items}
              columns={tableColumns}
              caption="Options chain with source quality"
            />
            <div className="pagination">
              <span>
                {chain.data.total} contracts · page {page + 1}
              </span>
              <button disabled={!page} onClick={() => setPage(page - 1)}>
                Previous
              </button>
              <button
                disabled={(page + 1) * 50 >= chain.data.total}
                onClick={() => setPage(page + 1)}
              >
                Next
              </button>
            </div>
          </>
        )}
      </Card>
      {selected.length > 0 && (
        <Card title="Contract comparison">
          <div className="toolbar wrap">
            <Field label="Comparison annual rate (fraction)">
              <input
                type="number"
                step="0.001"
                value={rate}
                onChange={(e) => setRate(e.target.value)}
              />
            </Field>
            <Field label="Comparison dividend yield (fraction)">
              <input
                type="number"
                step="0.001"
                value={yieldRate}
                onChange={(e) => setYieldRate(e.target.value)}
              />
            </Field>
            <Field label="Comparison volatility override (fraction; optional)">
              <input
                type="number"
                step="0.01"
                value={volatility}
                onChange={(e) => setVolatility(e.target.value)}
                placeholder="Use dated chain IV"
              />
            </Field>
            <button
              disabled={comparison.isPending}
              onClick={() => comparison.mutate()}
            >
              Compare with European model
            </button>
          </div>
          {comparison.isError && (
            <Notice kind="error">{comparison.error.message}</Notice>
          )}
          {comparison.data && (
            <>
              <Notice>
                {comparison.data.interpretation}. Rates and continuous dividend
                yield above are explicit research assumptions.
              </Notice>
              <Table
                rows={comparison.data.items}
                columns={[
                  { accessorKey: "symbol", header: "Contract" },
                  {
                    accessorKey: "theoretical_price",
                    header: "European model / share",
                    cell: (i) => num(i.getValue<number | null>(), 4),
                  },
                  {
                    accessorKey: "midpoint_minus_model",
                    header: "Midpoint minus model / share",
                    cell: (i) => num(i.getValue<number | null>(), 4),
                  },
                  {
                    accessorKey: "warnings",
                    header: "Quality and model limitations",
                  },
                ]}
                caption="Backend European model comparison"
              />
              <details>
                <summary>Model inputs, timestamps and provenance</summary>
                <JsonView value={comparison.data} />
              </details>
            </>
          )}
          <Table
            rows={selected}
            columns={[
              { accessorKey: "symbol", header: "Contract" },
              { accessorKey: "expiration", header: "Expiry" },
              { accessorKey: "dte", header: "DTE" },
              {
                accessorKey: "midpoint",
                header: "Observed midpoint",
                cell: (i) => num(i.getValue<number | null>()),
              },
              {
                accessorKey: "intrinsic",
                header: "Intrinsic",
                cell: (i) => num(i.getValue<number | null>()),
              },
              {
                accessorKey: "midpoint_extrinsic",
                header: "Mid extrinsic",
                cell: (i) => num(i.getValue<number | null>()),
              },
              {
                accessorKey: "spread",
                header: "Spread",
                cell: (i) => num(i.getValue<number | null>()),
              },
              {
                id: "provenance",
                header: "Source / nature",
                cell: (i) =>
                  i.row.original.source +
                  " / " +
                  i.row.original.nature.join(", "),
              },
            ]}
            caption="Selected option contracts"
          />
          <Notice kind="warning">
            A model difference alone does not establish mispricing. Review
            liquidity, quote timestamps, adjustments and costs.
          </Notice>
        </Card>
      )}
    </>
  );
}
function Volatility({ context }: { context: TerminalContext }) {
  const chain = useChain(context, { right: "call" });
  const [tab, setTab] = useState("Smile & skew");
  if (chain.isPending) return <Loading />;
  if (chain.isError) return <Notice kind="error">{chain.error.message}</Notice>;
  const rows = chain.data.items.filter((r) => r.iv !== null);
  const expiries = [...new Set(rows.map((r) => r.expiration))];
  if (!rows.length)
    return (
      <Empty title="No observed implied volatility in this snapshot">
        No volatility values or surface points will be synthesized.
      </Empty>
    );
  return (
    <>
      <Tabs
        tabs={["Smile & skew", "Term structure", "Observed 3D points"]}
        selected={tab}
        onChange={setTab}
      />
      <Notice>
        Observed IV only · {context.asOf}. Lines connect observations; no
        surface interpolation or extrapolation is applied.
      </Notice>
      <Card title={tab}>
        {tab === "Observed 3D points" ? (
          <Chart
            title="Observed IV by strike and expiry"
            height={480}
            data={[
              {
                type: "scatter3d",
                mode: "markers",
                x: rows.map((r) => r.strike),
                y: rows.map((r) => r.dte),
                z: rows.map((r) => r.iv),
                marker: {
                  size: 4,
                  color: rows.map((r) => r.iv ?? 0),
                  colorscale: "Viridis",
                },
                text: rows.map((r) => r.symbol),
              },
            ]}
            layout={{
              scene: {
                xaxis: { title: { text: "Strike" } },
                yaxis: { title: { text: "DTE" } },
                zaxis: { title: { text: "Observed IV" } },
              },
            }}
          />
        ) : tab === "Term structure" ? (
          <Chart
            title="Fixed-strike implied volatility term structure"
            height={370}
            data={[...new Set(rows.map((r) => r.strike))].map(
              (strike, index) => ({
                type: "scatter",
                mode: "lines+markers",
                name: "Strike " + strike,
                x: rows
                  .filter((r) => r.strike === strike)
                  .map((r) => r.expiration),
                y: rows.filter((r) => r.strike === strike).map((r) => r.iv),
                line: { width: 1.5 },
              }),
            )}
          />
        ) : (
          <Chart
            title="Implied volatility smile by expiration"
            height={370}
            data={expiries.map((exp) => ({
              type: "scatter",
              mode: "lines+markers",
              name: exp,
              x: rows.filter((r) => r.expiration === exp).map((r) => r.strike),
              y: rows.filter((r) => r.expiration === exp).map((r) => r.iv),
              line: { width: 1.5 },
            }))}
          />
        )}
      </Card>
      <Card title="Method and limitations">
        <p>
          Historical normalized provider/synthetic observations are preserved
          with their analytics timestamps. Fitted surfaces, extrapolated points
          and implied movement forecasts are unavailable until separately
          qualified.
        </p>
        <p className="caption">
          Local Greeks: theta per day; vega/rho per percentage point. Source
          values stay separate from explicit-input European estimates.
        </p>
      </Card>
    </>
  );
}
function Builder({ context }: { context: TerminalContext }) {
  const client = useQueryClient();
  const chain = useChain(context, { right: "call" });
  const registry = useQuery({
    queryKey: ["strategies"],
    queryFn: () => api<Strategy[]>("/strategies"),
  });
  const [strategy, setStrategy] = useState("bull_call_spread");
  const [expiration, setExpiration] = useState("");
  const [strikes, setStrikes] = useState("100,105");
  const [quantity, setQuantity] = useState(1);
  const [fee, setFee] = useState(0.65);
  const [rate, setRate] = useState(0.04);
  const [dividend, setDividend] = useState(0);
  const [vol, setVol] = useState(0.25);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [scenarios, setScenarios] = useState<Scenario | null>(null);
  const [spots, setSpots] = useState("90,95,100,105,110");
  const [days, setDays] = useState("0,7,14");
  const build = useMutation({
    mutationFn: () =>
      api<Analysis>("/strategies/build", {
        dataset_id: context.dataset?.id,
        as_of: context.asOf,
        strategy_id: strategy,
        expiration: expiration || chain.data?.items[0]?.expiration,
        strikes: strikes.split(",").map(Number),
        quantity,
        fee_per_contract: fee,
        risk_free_rate: rate,
        dividend_yield: dividend,
        volatility: vol,
        scenario_prices: spots.split(",").map(Number),
      }),
    onSuccess: (data) => {
      setAnalysis(data);
      setScenarios(null);
    },
  });
  const stress = useMutation({
    mutationFn: () =>
      api<Scenario>("/pricing/scenarios", {
        proposal: analysis?.construction.proposal,
        as_of: context.asOf,
        expires_at: analysis?.model_assumptions.expires_at,
        spots: spots.split(",").map(Number),
        volatilities: [Math.max(0.01, vol - 0.05), vol, vol + 0.05],
        elapsed_days: days.split(",").map(Number),
        risk_free_rate: rate,
        dividend_yield: dividend,
        fee_per_contract: fee,
      }),
    onSuccess: setScenarios,
  });
  async function save() {
    await api("/research", {
      kind: "strategy",
      title: strategy + " research configuration",
      tags: ["options", "draft"],
      payload: {
        dataset_id: context.dataset?.id,
        as_of: context.asOf,
        strategy_id: strategy,
        strikes: strikes.split(",").map(Number),
        quantity,
        fee_per_contract: fee,
        risk_free_rate: rate,
        dividend_yield: dividend,
        volatility: vol,
      },
    });
    client.invalidateQueries({ queryKey: ["library"] });
    context.notify("Draft strategy configuration saved. No order was created.");
  }
  const presets: Record<string, string> = {
    bull_call_spread: "100,105",
    bear_put_spread: "95,100",
    bull_put_spread: "95,100",
    bear_call_spread: "100,105",
    iron_condor: "90,95,105,110",
    iron_butterfly: "90,100,100,110",
    long_butterfly: "95,100,105",
    short_butterfly: "95,100,105",
    long_straddle: "100,100",
    long_strangle: "95,105",
  };
  return (
    <>
      <Notice>
        Proposal-only research. European model estimates do not confer American
        pricing accuracy, risk approval or execution eligibility.
      </Notice>
      <div className="grid-builder">
        <Card title="Configure option package">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              build.mutate();
            }}
            className="form-grid"
          >
            <Field label="Strategy">
              <select
                value={strategy}
                onChange={(e) => {
                  setStrategy(e.target.value);
                  setStrikes(presets[e.target.value] ?? "");
                }}
              >
                {registry.data
                  ?.filter((s) => s.proposal_builder)
                  .map((s) => (
                    <option value={s.strategy_id} key={s.strategy_id}>
                      {s.name}
                    </option>
                  ))}
              </select>
            </Field>
            <Field label="Expiration">
              <select
                value={expiration || chain.data?.items[0]?.expiration || ""}
                onChange={(e) => setExpiration(e.target.value)}
              >
                {[...new Set(chain.data?.items.map((r) => r.expiration))].map(
                  (e) => (
                    <option key={e}>{e}</option>
                  ),
                )}
              </select>
            </Field>
            <Field label="Leg strikes, in registry order">
              <input
                value={strikes}
                onChange={(e) => setStrikes(e.target.value)}
                required
              />
            </Field>
            <Field label="Package quantity">
              <input
                type="number"
                min={1}
                max={100}
                value={quantity}
                onChange={(e) => setQuantity(Number(e.target.value))}
              />
            </Field>
            <Field label="Fee / contract (USD)">
              <input
                type="number"
                min={0}
                step="0.01"
                value={fee}
                onChange={(e) => setFee(Number(e.target.value))}
              />
            </Field>
            <Field label="Annual rate (fraction)">
              <input
                type="number"
                step="0.01"
                value={rate}
                onChange={(e) => setRate(Number(e.target.value))}
              />
            </Field>
            <Field label="Dividend yield (fraction)">
              <input
                type="number"
                step="0.01"
                value={dividend}
                onChange={(e) => setDividend(Number(e.target.value))}
              />
            </Field>
            <Field label="Assumed volatility (fraction)">
              <input
                type="number"
                min="0.01"
                max="5"
                step="0.01"
                value={vol}
                onChange={(e) => setVol(Number(e.target.value))}
              />
            </Field>
            <div className="form-actions">
              <button
                className="primary"
                disabled={
                  build.isPending ||
                  !context.asOf ||
                  !(expiration || chain.data?.items[0]?.expiration)
                }
              >
                {build.isPending ? "Analyzing…" : "Analyze package"}
              </button>
              <button type="button" onClick={save}>
                Save configuration
              </button>
            </div>
          </form>
          {build.isError && <Notice kind="error">{build.error.message}</Notice>}
        </Card>
        <Card title="Payoff and research risk">
          {analysis?.payoff ? (
            <>
              <div className="metric-grid two">
                <Metric
                  label="Estimated net cash outlay"
                  value={cash(analysis.payoff.estimated_entry_cash_outlay)}
                />
                <Metric
                  label="Maximum terminal loss"
                  value={
                    analysis.payoff.loss_unbounded
                      ? "Unbounded"
                      : cash(analysis.payoff.maximum_loss)
                  }
                />
                <Metric
                  label="Maximum terminal profit"
                  value={
                    analysis.payoff.profit_unbounded
                      ? "Unbounded"
                      : cash(analysis.payoff.maximum_profit)
                  }
                />
                <Metric label="Entry fees" value={cash(analysis.payoff.fees)} />
              </div>
              <Chart
                title="Same-expiry package payoff"
                data={[
                  {
                    type: "scatter",
                    mode: "lines+markers",
                    name: "Terminal P&L",
                    x: analysis.payoff.scenarios.map((s) => s.underlying_price),
                    y: analysis.payoff.scenarios.map((s) => s.pnl),
                    line: { color: "#45d6bd" },
                  },
                ]}
                layout={{
                  xaxis: { title: { text: "Underlying at expiry" } },
                  yaxis: { title: { text: "P&L (USD)" } },
                }}
              />
              <p className="caption">
                Breakevens:{" "}
                {analysis.payoff.break_even_prices
                  .map((x) => num(x))
                  .join(", ") || "none"}
              </p>
              <div className="greek-row">
                {Object.entries(analysis.local_model_greeks ?? {}).map(
                  ([k, v]) => (
                    <Metric key={k} label={k} value={num(v, 3)} />
                  ),
                )}
              </div>
            </>
          ) : analysis ? (
            <Empty title={analysis.construction.status}>
              <JsonView value={analysis.construction.rejected} />
            </Empty>
          ) : (
            <Empty title="Build a proposal to inspect payoff and Greeks">
              Quotes, ratios, multiplier and costs are validated on the backend.
            </Empty>
          )}
        </Card>
      </div>
      {analysis?.construction.proposal && (
        <Card title="Scenario & sensitivity workbench">
          <div className="toolbar">
            <Field label="Underlying price targets">
              <input value={spots} onChange={(e) => setSpots(e.target.value)} />
            </Field>
            <Field label="Elapsed calendar days">
              <input value={days} onChange={(e) => setDays(e.target.value)} />
            </Field>
            <button
              className="primary"
              onClick={() => stress.mutate()}
              disabled={stress.isPending}
            >
              {stress.isPending ? "Calculating…" : "Run scenario"}
            </button>
          </div>
          {stress.isError && (
            <Notice kind="error">{stress.error.message}</Notice>
          )}
          {scenarios && (
            <>
              <div className="grid-two">
                <Chart
                  title="Theoretical P&L versus underlying"
                  data={[
                    {
                      type: "scatter",
                      mode: "lines+markers",
                      name: "Assumed IV " + pct(vol),
                      x: scenarios.grid
                        .filter(
                          (p) =>
                            p.elapsed_days === 0 &&
                            Math.abs(p.volatility - vol) < 1e-9,
                        )
                        .map((p) => p.spot),
                      y: scenarios.grid
                        .filter(
                          (p) =>
                            p.elapsed_days === 0 &&
                            Math.abs(p.volatility - vol) < 1e-9,
                        )
                        .map((p) => p.estimated_pnl),
                      line: { color: "#63b3ee" },
                    },
                  ]}
                />
                <Chart
                  title="Price versus volatility P&L heatmap"
                  data={[
                    {
                      type: "heatmap",
                      x: [...new Set(scenarios.grid.map((p) => p.spot))],
                      y: [...new Set(scenarios.grid.map((p) => p.volatility))],
                      z: [
                        ...new Set(scenarios.grid.map((p) => p.volatility)),
                      ].map((v) =>
                        [...new Set(scenarios.grid.map((p) => p.spot))].map(
                          (s) =>
                            scenarios.grid.find(
                              (p) =>
                                p.elapsed_days === 0 &&
                                p.volatility === v &&
                                p.spot === s,
                            )?.estimated_pnl ?? null,
                        ),
                      ),
                      colorscale: "RdBu",
                      reversescale: true,
                    },
                  ]}
                />
              </div>
              <Notice>{scenarios.model}</Notice>
              <details>
                <summary>Inspect scenario values and assumptions</summary>
                <JsonView value={scenarios} />
              </details>
            </>
          )}
        </Card>
      )}
      <Card title="Builder coverage">
        <p className="subtle">
          The registry includes 20 definitions; this builder exposes the 10
          implemented same-expiry constructors. Long single contracts can be
          inspected in Options; stock-option combinations and calendars retain
          their separate replay assumptions.
        </p>
      </Card>
    </>
  );
}
function Scanner({ context }: { context: TerminalContext }) {
  const [minOI, setMinOI] = useState(10);
  const [minimumVolume, setVolume] = useState(10);
  const [output, setOutput] = useState<{
    eligible_symbols: string[];
    rejected: Record<string, string[]>;
  } | null>(null);
  const [ranking, setRanking] = useState("");
  const [error, setError] = useState("");
  const [job, setJob] = useState("");
  const [retention, setRetention] = useState("1");
  const ranked = useQuery({
    queryKey: ["job", job],
    queryFn: () => api<Job>("/jobs/" + job),
    enabled: !!job,
    refetchInterval: (q) =>
      q.state.data &&
      [
        "succeeded",
        "failed",
        "canceled",
        "expired",
        "timed_out",
        "interrupted",
      ].includes(q.state.data.status)
        ? false
        : 1500,
  });
  async function scan() {
    try {
      setError("");
      setOutput(
        await api(
          "/scanner/" +
            context.dataset?.id +
            "?" +
            query({
              underlying: context.symbol,
              as_of: context.asOf,
              min_oi: minOI,
              min_volume: minimumVolume,
            }),
        ),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Scan failed");
    }
  }
  return (
    <>
      <div className="grid-two">
        <Card title="Contract eligibility scan">
          <div className="toolbar">
            <Field label="Minimum open interest">
              <input
                type="number"
                min={0}
                value={minOI}
                onChange={(e) => setMinOI(Number(e.target.value))}
              />
            </Field>
            <Field label="Minimum daily volume">
              <input
                type="number"
                min={0}
                value={minimumVolume}
                onChange={(e) => setVolume(Number(e.target.value))}
              />
            </Field>
            <button className="primary" onClick={scan}>
              Scan snapshot
            </button>
          </div>
          {error && <Notice kind="error">{error}</Notice>}
          {output && (
            <>
              <Metric
                label="Eligible contracts"
                value={output.eligible_symbols.length}
              />
              {!output.eligible_symbols.length && (
                <Empty title="No eligible candidate">
                  Filters remain enforced; no missing analytics were
                  substituted.
                </Empty>
              )}
              <details>
                <summary>Inspect eligibility and rejection reasons</summary>
                <JsonView value={output} />
              </details>
            </>
          )}
        </Card>
        <Card title="Risk-gated strategy ranking">
          {context.dataset?.environment === "demo" && (
            <button
              onClick={async () => {
                try {
                  const templates = await api<{ ranking: unknown }>(
                    "/system/demo-templates",
                  );
                  setRanking(JSON.stringify(templates.ranking, null, 2));
                } catch (err) {
                  setError(
                    err instanceof Error ? err.message : "Template unavailable",
                  );
                }
              }}
            >
              Load synthetic ranking example
            </button>
          )}
          <p className="subtle">
            Submit an existing Phase 5 RankingRequest with explicit historical
            evidence and account/portfolio limits. Missing evidence produces
            no-trade.
          </p>
          <Field label="Typed ranking request JSON">
            <textarea
              rows={8}
              value={ranking}
              onChange={(e) => setRanking(e.target.value)}
              placeholder="Paste a saved RankingRequest; no Python or URLs accepted"
            />
          </Field>
          <Field label="Licensed ranking snapshot retention (hours)">
            <input
              type="number"
              min={0.01}
              max={168}
              step={0.01}
              value={retention}
              onChange={(e) => setRetention(e.target.value)}
            />
          </Field>
          <p className="caption">
            Candidate inputs contain quotes. Choose retention allowed by your
            license; ranking snapshots cannot be exported.
          </p>
          <button
            onClick={async () => {
              try {
                const value = await submitJob({
                  operation: "ranking",
                  request: JSON.parse(ranking),
                  retention_hours: Number(retention),
                });
                setJob(value.id);
                context.notify(
                  "Ranking job queued. Inspect its result in Backtesting.",
                );
              } catch (err) {
                setError(
                  err instanceof Error ? err.message : "Invalid request",
                );
              }
            }}
          >
            Rank research candidates
          </button>
          {job && (
            <p className="caption">
              Job {job} · {ranked.data?.status ?? "loading"}
            </p>
          )}
          {ranked.data?.result && (
            <div aria-label="Strategy ranking result">
              <JsonView value={ranked.data.result} />
            </div>
          )}
          {ranked.data?.error && (
            <Notice kind="error">{ranked.data.error}</Notice>
          )}
        </Card>
      </div>
      <Notice>
        Contract liquidity filtering and research strategy ranking are separate.
        Scores never override the existing risk engine.
      </Notice>
    </>
  );
}
