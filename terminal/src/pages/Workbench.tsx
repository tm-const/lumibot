import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  api,
  submitJob,
  type Job,
  type WorkspaceItem,
  type MetricReport,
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
  Tabs,
  cash,
  num,
  pct,
} from "../components";
interface Backtest {
  run_id: string;
  dataset_id: string;
  equity: Array<{ at: string; equity: number }>;
  performance: MetricReport;
  trades: Array<Record<string, unknown>>;
  journal: Array<Record<string, unknown>>;
  config: Record<string, unknown>;
  warnings: string[];
}
const terminalStates = [
  "succeeded",
  "failed",
  "canceled",
  "timed_out",
  "interrupted",
  "expired",
];
export default function Workbench({ context }: { context: TerminalContext }) {
  const client = useQueryClient();
  const [tab, setTab] = useState("Backtest");
  const [template, setTemplate] = useState("");
  const [wire, setWire] = useState("");
  const [dataset, setDataset] = useState("");
  const [error, setError] = useState("");
  const [jobId, setJobId] = useState("");
  const [busy, setBusy] = useState(false);
  const [title, setTitle] = useState("Research experiment");
  const [mc, setMC] = useState(
    '{"observations":[-0.01,0.02,0.005,-0.015,0.01],"config":{"seed":42,"simulations":1000,"horizon":100,"block_size":2,"starting_capital":100000,"capital_floor":90000}}',
  );
  const [wf, setWF] = useState("");
  const templates = context.library.filter(
    (i) => i.kind === "experiment" && i.title.endsWith("configuration"),
  );
  useEffect(() => {
    if (!template && templates.length)
      setTemplate(
        templates.find((t) =>
          t.title.startsWith(context.dataset?.title ?? "unknown"),
        )?.id ?? templates[0].id,
      );
  }, [templates, template, context.dataset?.title]);
  const saved = useQuery({
    queryKey: ["item", template],
    queryFn: () => api<WorkspaceItem>("/research/" + template),
    enabled: !!template,
  });
  useEffect(() => {
    if (saved.data?.payload) {
      setWire(JSON.stringify(saved.data.payload.experiment, null, 2));
      setDataset(
        String(saved.data.payload.dataset_id ?? context.dataset?.id ?? ""),
      );
    }
  }, [saved.data]);
  const jobs = useQuery({
    queryKey: ["jobs"],
    queryFn: () => api<Job[]>("/jobs"),
    refetchInterval: context.pollingSeconds * 1000,
  });
  const job = useQuery({
    queryKey: ["job", jobId],
    queryFn: () => api<Job>("/jobs/" + jobId),
    enabled: !!jobId,
    refetchInterval: (q) =>
      q.state.data && terminalStates.includes(q.state.data.status)
        ? false
        : context.pollingSeconds * 1000,
  });
  useEffect(() => {
    if (job.data && terminalStates.includes(job.data.status)) {
      client.invalidateQueries({ queryKey: ["library"] });
      client.invalidateQueries({ queryKey: ["jobs"] });
    }
  }, [job.data?.status]);
  async function launch(operation: string) {
    setError("");
    setBusy(true);
    try {
      const body =
        operation === "backtest"
          ? {
              operation,
              dataset_id: dataset || context.dataset?.id,
              experiment: JSON.parse(wire),
            }
          : operation === "monte_carlo"
            ? { operation, ...JSON.parse(mc) }
            : { operation, request: JSON.parse(wf) };
      const value = await submitJob(body);
      setJobId(value.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid research request");
    } finally {
      setBusy(false);
    }
  }
  function parameter(key: string, value: number) {
    try {
      const spec = JSON.parse(wire);
      spec.policy[key] = value;
      setWire(JSON.stringify(spec, null, 2));
    } catch {
      setError("Load a valid experiment before editing its parameters.");
    }
  }
  let parsed: Record<string, unknown> = {};
  try {
    parsed = JSON.parse(wire)?.policy ?? {};
  } catch {}
  const result =
    job.data?.operation === "backtest" && job.data.status === "succeeded"
      ? (job.data.result as unknown as Backtest)
      : undefined;
  return (
    <>
      <Tabs
        tabs={["Backtest", "Walk-forward", "Monte Carlo", "Jobs & results"]}
        selected={tab}
        onChange={setTab}
      />
      <div className="grid-builder">
        <Card
          title={
            tab === "Backtest"
              ? "Configure reproducible backtest"
              : tab === "Walk-forward"
                ? "Chronological validation"
                : tab === "Monte Carlo"
                  ? "Conditional risk simulation"
                  : "Background jobs"
          }
        >
          {tab === "Backtest" ? (
            <>
              <Field label="Saved experiment template">
                <select
                  value={template}
                  onChange={(e) => setTemplate(e.target.value)}
                >
                  <option value="">Choose a saved experiment</option>
                  {templates.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.title}
                    </option>
                  ))}
                </select>
              </Field>
              <p className="caption">
                Experiment dataset: {dataset.slice(0, 16) || "not selected"} ·
                Shared cash and risk policy
              </p>
              <div className="form-grid">
                <Field label="Starting capital (USD)">
                  <input
                    type="number"
                    value={String(parsed.starting_capital ?? "")}
                    onChange={(e) =>
                      parameter("starting_capital", Number(e.target.value))
                    }
                  />
                </Field>
                <Field label="Fee per option contract">
                  <input
                    type="number"
                    step="0.01"
                    value={String(parsed.fee_per_contract ?? "")}
                    onChange={(e) =>
                      parameter("fee_per_contract", Number(e.target.value))
                    }
                  />
                </Field>
                <Field label="Slippage per unit">
                  <input
                    type="number"
                    step="0.01"
                    value={String(parsed.slippage_per_unit ?? "")}
                    onChange={(e) =>
                      parameter("slippage_per_unit", Number(e.target.value))
                    }
                  />
                </Field>
                <Field label="Maximum trade loss">
                  <input
                    type="number"
                    value={String(parsed.maximum_loss_per_trade ?? "")}
                    onChange={(e) =>
                      parameter(
                        "maximum_loss_per_trade",
                        Number(e.target.value),
                      )
                    }
                  />
                </Field>
              </div>
              <Field label="Experiment JSON · sizing, entries, exits and assumptions">
                <textarea
                  rows={9}
                  value={wire}
                  onChange={(e) => setWire(e.target.value)}
                  spellCheck={false}
                />
              </Field>
              <div className="form-actions">
                <button
                  className="primary"
                  onClick={() => launch("backtest")}
                  disabled={busy || !wire}
                >
                  Run backtest
                </button>
                <button
                  onClick={async () => {
                    try {
                      await api("/research", {
                        kind: "experiment",
                        title: title + " — configuration",
                        tags: ["configuration"],
                        payload: {
                          dataset_id: dataset,
                          experiment: JSON.parse(wire),
                        },
                      });
                      client.invalidateQueries({ queryKey: ["library"] });
                      context.notify("Experiment configuration saved.");
                    } catch (err) {
                      setError(
                        err instanceof Error
                          ? err.message
                          : "Invalid experiment",
                      );
                    }
                  }}
                >
                  Save experiment
                </button>
              </div>
              <Field label="Experiment name">
                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                />
              </Field>
            </>
          ) : tab === "Monte Carlo" ? (
            <>
              <Notice>
                Illustrative observations below are synthetic inputs. Supply
                historical portfolio returns or trade P&L deliberately.
              </Notice>
              <Field label="Monte Carlo request JSON">
                <textarea
                  rows={12}
                  value={mc}
                  onChange={(e) => setMC(e.target.value)}
                />
              </Field>
              <button
                className="primary"
                onClick={() => launch("monte_carlo")}
                disabled={busy}
              >
                Run Monte Carlo
              </button>
            </>
          ) : tab === "Walk-forward" ? (
            <>
              {context.dataset?.environment === "demo" && (
                <button
                  onClick={async () => {
                    try {
                      const value = await api<{ walk_forward: unknown }>(
                        "/system/demo-templates",
                      );
                      setWF(JSON.stringify(value.walk_forward, null, 2));
                    } catch (err) {
                      setError(
                        err instanceof Error
                          ? err.message
                          : "Template unavailable",
                      );
                    }
                  }}
                >
                  Load synthetic validation example
                </button>
              )}
              <p className="subtle">
                Use a saved Phase 5 WalkForwardRequest. Training, validation and
                out-of-sample labels remain chronological and purged.
              </p>
              <Field label="Walk-forward request JSON">
                <textarea
                  rows={12}
                  value={wf}
                  onChange={(e) => setWF(e.target.value)}
                  placeholder="Paste labeled samples, folds, grid and the maintained model identifier"
                />
              </Field>
              <button
                className="primary"
                onClick={() => launch("walk_forward")}
                disabled={busy || !wf}
              >
                Run walk-forward
              </button>
            </>
          ) : (
            <div className="job-list">
              {jobs.data?.length ? (
                jobs.data.map((j) => (
                  <button
                    className={j.id === jobId ? "selected" : ""}
                    key={j.id}
                    onClick={() => setJobId(j.id)}
                  >
                    <strong>{j.operation.replaceAll("_", " ")}</strong>
                    <span className="pill">{j.status}</span>
                    <small>{j.id.slice(0, 12)}</small>
                  </button>
                ))
              ) : (
                <Empty title="No background jobs" />
              )}
            </div>
          )}
          {error && <Notice kind="error">{error}</Notice>}
        </Card>
        <Card title="Job status and result">
          {jobId ? (
            <>
              {job.isPending ? (
                <Loading />
              ) : job.isError ? (
                <Notice kind="error">{job.error.message}</Notice>
              ) : (
                <>
                  <div className="job-status">
                    <span className={"pill " + job.data.status}>
                      {job.data.status}
                    </span>
                    <strong>{job.data.operation.replaceAll("_", " ")}</strong>
                    <small>{job.data.id.slice(0, 16)}</small>
                  </div>
                  {!terminalStates.includes(job.data.status) && (
                    <>
                      <Loading />
                      <button
                        onClick={async () => {
                          await api("/jobs/" + jobId + "/cancel", {});
                          client.invalidateQueries({
                            queryKey: ["job", jobId],
                          });
                        }}
                      >
                        Cancel job safely
                      </button>
                    </>
                  )}
                  {job.data.error && (
                    <Notice kind="error">{job.data.error}</Notice>
                  )}
                  {result && (
                    <>
                      <div className="metric-grid two">
                        <Metric
                          label="Total return"
                          value={pct(result.performance.metrics.total_return)}
                        />
                        <Metric
                          label="Maximum drawdown"
                          value={pct(
                            result.performance.metrics.maximum_drawdown,
                          )}
                        />
                        <Metric
                          label="Sharpe"
                          value={num(result.performance.metrics.sharpe)}
                          detail={result.performance.undefined.sharpe}
                        />
                        <Metric
                          label="Closed trades"
                          value={result.trades.length}
                        />
                      </div>
                      <Chart
                        title="Backtest equity result"
                        data={[
                          {
                            type: "scatter",
                            mode: "lines",
                            name: "Equity",
                            x: result.equity.map((e) => e.at),
                            y: result.equity.map((e) => e.equity),
                            line: { color: "#45d6bd" },
                          },
                        ]}
                      />
                      <button
                        onClick={async () => {
                          const report = await submitJob({
                            operation: "report",
                            backtest_job_id: jobId,
                          });
                          setJobId(report.id);
                        }}
                      >
                        Generate QuantStats HTML report
                      </button>
                    </>
                  )}
                  {job.data.status === "succeeded" &&
                    job.data.operation === "monte_carlo" && (
                      <MonteCarloView result={job.data.result ?? {}} />
                    )}
                  {job.data.status === "succeeded" &&
                    job.data.operation === "walk_forward" && (
                      <WalkForwardView result={job.data.result ?? {}} />
                    )}
                  {job.data.status === "succeeded" &&
                    job.data.operation === "report" && (
                      <>
                        <JsonView value={job.data.result} />
                        {typeof job.data.result?.artifact_id === "string" && (
                          <>
                            <a
                              className="button"
                              href={
                                "/api/v1/reports/artifacts/" +
                                job.data.result.artifact_id
                              }
                              target="_blank"
                              rel="noreferrer"
                            >
                              Open isolated tear sheet
                            </a>
                            <iframe
                              title="Sandboxed QuantStats tear sheet"
                              sandbox=""
                              src={
                                "/api/v1/reports/artifacts/" +
                                job.data.result.artifact_id
                              }
                              className="report-frame"
                            />
                          </>
                        )}
                      </>
                    )}
                  {job.data.result && (
                    <details>
                      <summary>
                        Inspect structured results and provenance
                      </summary>
                      <JsonView value={job.data.result} />
                    </details>
                  )}
                </>
              )}
            </>
          ) : (
            <Empty title="No selected job">
              Launch a bounded research job or inspect a saved result.
              Computation runs in the backend worker.
            </Empty>
          )}
        </Card>
      </div>
      {result && (
        <Card title="Trade ledger and assumptions">
          <JsonView
            value={{
              trades: result.trades,
              warnings: result.warnings,
              configuration: result.config,
              run_id: result.run_id,
            }}
          />
        </Card>
      )}
    </>
  );
}
function MonteCarloView({ result }: { result: Record<string, unknown> }) {
  const terminal = (result.terminal_capital as Record<string, number>) ?? {};
  const drawdown = (result.maximum_drawdown as Record<string, number>) ?? {};
  return (
    <>
      <Metric
        label="Conditional capital-floor breach frequency"
        value={pct(result.capital_breach_probability as number)}
      />
      <Chart
        title="Monte Carlo terminal-capital percentiles"
        data={[
          {
            type: "bar",
            x: Object.keys(terminal),
            y: Object.values(terminal),
            marker: { color: "#63b3ee" },
            name: "Terminal capital",
          },
        ]}
      />
      <Chart
        title="Monte Carlo drawdown percentiles"
        data={[
          {
            type: "bar",
            x: Object.keys(drawdown),
            y: Object.values(drawdown),
            marker: { color: "#ed9c74" },
            name: "Maximum drawdown",
          },
        ]}
      />
      <Notice>
        Percentiles come from the existing engine. Full-path fan charts are
        unavailable because individual paths are not retained.
      </Notice>
    </>
  );
}
function WalkForwardView({ result }: { result: Record<string, unknown> }) {
  const folds = (result.folds ?? []) as Array<{
    parameters: Record<string, number>;
    in_sample: { validation_score: number; training_score: number };
    out_of_sample: { score: number };
    flags: string[];
  }>;
  return (
    <>
      <Chart
        title="Separate validation and out-of-sample scores"
        data={[
          {
            type: "bar",
            name: "Validation",
            x: folds.map((_, n) => "Fold " + (n + 1)),
            y: folds.map((f) => f.in_sample.validation_score),
            marker: { color: "#63b3ee" },
          },
          {
            type: "bar",
            name: "Out of sample",
            x: folds.map((_, n) => "Fold " + (n + 1)),
            y: folds.map((f) => f.out_of_sample.score),
            marker: { color: "#45d6bd" },
          },
        ]}
      />
      <JsonView
        value={folds.map((f) => ({ parameters: f.parameters, flags: f.flags }))}
      />
    </>
  );
}
