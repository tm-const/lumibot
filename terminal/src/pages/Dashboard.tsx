import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type Portfolio, type Job, type System } from "../api";
import {
  Card,
  Chart,
  Empty,
  Loading,
  Metric,
  Notice,
  Table,
  cash,
  num,
  pct,
  JsonView,
} from "../components";
import type { TerminalContext } from "../context";
export default function Dashboard({
  context,
  route,
}: {
  context: TerminalContext;
  route: string;
}) {
  const results = context.library.filter((i) => i.kind === "research");
  const [selected, setSelected] = useState("");
  const id = selected || results[0]?.id;
  const portfolio = useQuery({
    queryKey: ["portfolio", id],
    queryFn: () => api<Portfolio>("/portfolio/" + id),
    enabled: !!id,
  });
  const jobs = useQuery({
    queryKey: ["jobs"],
    queryFn: () => api<Job[]>("/jobs"),
    refetchInterval: context.pollingSeconds * 1000,
  });
  const system = useQuery({
    queryKey: ["system"],
    queryFn: () => api<System>("/system"),
    staleTime: 30000,
  });
  if (!id)
    return (
      <Empty title="No portfolio result yet">
        Run a backtest to create an explicitly labeled research portfolio.
      </Empty>
    );
  if (portfolio.isPending) return <Loading />;
  if (portfolio.isError)
    return <Notice kind="error">{portfolio.error.message}</Notice>;
  const p = portfolio.data;
  const m = p.metrics.metrics;
  const source = (
    <div className="result-source">
      <label>
        Portfolio result{" "}
        <select
          aria-label="Portfolio result"
          value={id}
          onChange={(e) => setSelected(e.target.value)}
        >
          {results.map((i) => (
            <option value={i.id} key={i.id}>
              {i.title}
            </option>
          ))}
        </select>
      </label>
      <span>
        {p.synthetic ? "Synthetic replay" : "Historical replay"} ·{" "}
        {new Date(p.as_of).toLocaleString()}
      </span>
    </div>
  );
  const equityData = [
    {
      x: p.equity.map((e) => e.at),
      y: p.equity.map((e) => e.equity),
      type: "scatter" as const,
      mode: "lines" as const,
      name: "Portfolio equity",
      line: { color: "#45d6bd", width: 2 },
    },
  ];
  if (route === "risk")
    return (
      <>
        {source}
        <Notice>
          Risk limits come from the saved backend run. This dashboard cannot
          override them.
        </Notice>
        <div className="metric-grid">
          <Metric
            label="Reserved capital"
            value={cash(p.exposures.reserved_capital)}
          />
          <Metric label="Available capital" value={cash(p.available_capital)} />
          <Metric label="Maximum drawdown" value={pct(m.maximum_drawdown)} />
          <Metric label="Risk rejections" value={p.risk_rejections.length} />
        </div>
        <div className="grid-two">
          <Card title="Portfolio exposures">
            <JsonView value={p.exposures} />
          </Card>
          <Card title="Greeks by underlying">
            <JsonView value={p.greeks_by_underlying} />
          </Card>
        </div>
        <Card title="Risk events and rejection reasons">
          {p.risk_rejections.length ? (
            <JsonView value={p.risk_rejections} />
          ) : (
            <Empty title="No recorded risk rejections in this run" />
          )}
        </Card>
        <Card title="VaR and conditional VaR">
          <div className="metric-grid">
            <Metric label="Historical loss VaR" value={pct(m.value_at_risk)} />
            <Metric
              label="Conditional loss VaR"
              value={pct(m.conditional_value_at_risk)}
            />
          </div>
          <p className="caption">
            Undefined samples remain unavailable. {p.metrics.convention}
          </p>
        </Card>
      </>
    );
  return (
    <>
      {source}
      <div className="metric-grid">
        <Metric
          label="Portfolio NAV"
          value={cash(p.nav)}
          detail="End-of-run research equity"
        />
        <Metric
          label="Available capital"
          value={cash(p.available_capital)}
          detail="After shared capital reservations"
        />
        <Metric
          label="Total return"
          value={pct(m.total_return)}
          tone={(m.total_return ?? 0) >= 0 ? "positive" : "negative"}
          detail={`${p.metrics.sample_count} observed return periods`}
        />
        <Metric
          label="Maximum drawdown"
          value={pct(m.maximum_drawdown)}
          detail="Peak-to-trough equity loss"
        />
      </div>
      <div className="grid-main">
        <Card
          title="Portfolio equity"
          aside={
            <span className="pill">
              {p.synthetic ? "SYNTHETIC REPLAY" : "HISTORICAL"}
            </span>
          }
        >
          <Chart
            data={equityData}
            title="Portfolio equity curve"
            height={330}
            layout={{
              yaxis: {
                tickprefix: "$",
                tickformat: ",.0f",
                autorange: true,
                rangemode: "normal",
              },
              xaxis: { rangeslider: { visible: false } },
            }}
          />
          <div className="chart-caption">
            <span>Source: saved Phase 5 replay</span>
            <span>Benchmark: not supplied</span>
          </div>
        </Card>
        <Card title="Research snapshot">
          <div className="metric-list">
            <Metric
              label="Realized P&L"
              value={cash(p.realized_pnl)}
              tone={p.realized_pnl >= 0 ? "positive" : "negative"}
            />
            <Metric label="Unrealized P&L" value={cash(p.unrealized_pnl)} />
            <Metric
              label="Sharpe ratio"
              value={num(m.sharpe)}
              detail={
                p.metrics.undefined.sharpe ??
                `${p.metrics.periods_per_year} periods/year`
              }
            />
            <Metric
              label="Portfolio volatility"
              value={pct(m.portfolio_volatility)}
            />
            <Metric label="Closed positions" value={p.trades.length} />
          </div>
        </Card>
      </div>
      <div className="grid-two">
        <Card title="Drawdown">
          <Chart
            data={[
              {
                x: p.drawdown.map((e) => e.at),
                y: p.drawdown.map((e) => -e.drawdown),
                type: "scatter",
                mode: "lines",
                name: "Drawdown",
                line: { color: "#ed9c74" },
              },
            ]}
            title="Backend portfolio drawdown"
            height={180}
            layout={{ yaxis: { tickformat: ".2%" } }}
          />
          <p className="caption">
            Maximum drawdown {pct(m.maximum_drawdown)}. Drawdown observations
            come directly from the replay exposure history.
          </p>
        </Card>
        <Card title="Research activity">
          <div className="activity-list">
            {jobs.data?.length ? (
              jobs.data.slice(0, 4).map((j) => (
                <div key={j.id}>
                  <span className={"status-dot " + j.status} />
                  <strong>{j.operation.replaceAll("_", " ")}</strong>
                  <span className="pill">{j.status}</span>
                </div>
              ))
            ) : (
              <Empty title="No background jobs yet">
                Start a backtest in the workbench.
              </Empty>
            )}
            <div>
              <span className="status-dot" />
              <strong>Local database</strong>
              <span>{system.data?.database ?? "checking"}</span>
            </div>
            <div>
              <span className="status-dot" />
              <strong>Broker submission</strong>
              <span>disabled</span>
            </div>
          </div>
        </Card>
      </div>
      {route === "portfolio" && (
        <>
          <Card title="Closed trade ledger">
            <Table
              rows={p.trades}
              caption="Closed research positions"
              columns={[
                { accessorKey: "strategy_id", header: "Strategy" },
                { accessorKey: "opened_at", header: "Entry UTC" },
                { accessorKey: "closed_at", header: "Exit UTC" },
                {
                  accessorKey: "net_pnl",
                  header: "Net P&L",
                  cell: (i) => cash(i.getValue<number>()),
                },
              ]}
            />
          </Card>
          <div className="grid-two">
            <Card title="Current allocations">
              <JsonView
                value={{
                  underlying: p.exposures.by_underlying,
                  sector: p.exposures.by_sector,
                }}
              />
            </Card>
            <Card title="Historical correlation">
              <JsonView value={p.correlations} />
            </Card>
          </div>
          <Card title="Open positions">
            {p.positions.length ? (
              <JsonView value={p.positions} />
            ) : (
              <Empty title="No open positions at the end of this replay" />
            )}
          </Card>
        </>
      )}
      <Card title="Assumptions and provenance">
        <details>
          <summary>Review model, source and execution assumptions</summary>
          <ul>
            {p.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
          <p className="caption">Run {p.run_id}</p>
        </details>
      </Card>
    </>
  );
}
