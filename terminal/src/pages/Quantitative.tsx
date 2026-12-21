import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, query, submitJob, type Job } from "../api";
import type { TerminalContext } from "../context";
import {
  Card,
  Chart,
  Field,
  JsonView,
  Notice,
  Table,
  Tabs,
  Metric,
  num,
} from "../components";

type Draft = Record<string, unknown>;
interface ModelRow {
  id: string;
  state: string;
  created_at: string;
  reviewed_at: string | null;
}
interface FeatureResult {
  frame: {
    config: { features: string[] };
    rows: { at: string; values: (number | null)[] }[];
  };
  summary: { columns: Record<string, unknown>[] };
}
interface ModelResult {
  state: string;
  validation_relative_improvement?: number;
  trials: {
    trial_id: string;
    status: string;
    objective?: number;
    duration_seconds: number;
    configuration: { kind: string };
    rejection_reason?: string;
  }[];
  robustness?: { passed: boolean; reasons: string[] };
}
const tabs = [
  "Features",
  "Model laboratory",
  "Statistics",
  "Strategy optimization",
  "Portfolio allocation",
  "Registry & monitoring",
  "Experiments",
];
const operations: Record<string, string> = {
  Features: "features",
  "Model laboratory": "model_training",
  Statistics: "statistics",
  "Strategy optimization": "strategy_discovery",
  "Portfolio allocation": "portfolio_optimization",
};
function object(value: unknown): Draft {
  if (!value || typeof value !== "object" || Array.isArray(value))
    throw new Error("Expected an object configuration");
  return value as Draft;
}
function optionalObject(value: unknown): Draft {
  try {
    return object(value);
  } catch {
    return {};
  }
}
export default function Quantitative({
  context,
}: {
  context: TerminalContext;
}) {
  const client = useQueryClient();
  const [tab, setTab] = useState(tabs[0]);
  const [draft, setDraft] = useState("");
  const [jobId, setJobId] = useState("");
  const [error, setError] = useState("");
  const [selectedModel, setSelectedModel] = useState("");
  const [review, setReview] = useState("evaluated");
  const [note, setNote] = useState("");
  const [compare, setCompare] = useState<string[]>([]);
  const canWrite = context.session.role !== "viewer";
  const id = context.dataset?.id;
  useEffect(() => {
    setDraft("");
    setJobId("");
    setError("");
    setSelectedModel("");
    setCompare([]);
  }, [id, context.symbol]);
  const models = useQuery({
    queryKey: ["quant-models"],
    queryFn: () => api<ModelRow[]>("/models"),
  });
  const experiments = useQuery({
    queryKey: ["quant-experiments"],
    queryFn: () => api<Job[]>("/experiments"),
  });
  const model = useQuery({
    queryKey: ["quant-model", selectedModel],
    queryFn: () => api<Job>("/models/" + selectedModel),
    enabled: !!selectedModel,
  });
  const job = useQuery({
    queryKey: ["quant-job", jobId],
    queryFn: () => api<Job>("/jobs/" + jobId),
    enabled: !!jobId,
    refetchInterval: (q) =>
      ["queued", "running", "canceling"].includes(q.state.data?.status ?? "")
        ? context.pollingSeconds * 1000
        : false,
  });
  const comparison = useQuery({
    queryKey: ["quant-comparison", ...compare],
    queryFn: () => Promise.all(compare.map((key) => api<Job>("/jobs/" + key))),
    enabled: !!compare.length,
  });
  useEffect(() => {
    if (
      job.data &&
      !["queued", "running", "canceling"].includes(job.data.status)
    ) {
      client.invalidateQueries({ queryKey: ["quant-models"] });
      client.invalidateQueries({ queryKey: ["quant-experiments"] });
      client.invalidateQueries({ queryKey: ["library"] });
    }
  }, [job.data?.status, client]);
  function changeTab(next: string) {
    setTab(next);
    setDraft("");
    setJobId("");
    setError("");
  }
  async function defaults() {
    try {
      setError("");
      const templates = await api<Record<string, Draft>>(
        "/features/templates/" + id + "?" + query({ symbol: context.symbol }),
      );
      setDraft(JSON.stringify(templates[operations[tab]], null, 2));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Defaults unavailable");
    }
  }
  function updateModel(key: string, value: unknown) {
    try {
      const body = object(JSON.parse(draft));
      const plan = object(body.plan);
      setDraft(
        JSON.stringify({ ...body, plan: { ...plan, [key]: value } }, null, 2),
      );
    } catch {
      setError("Load a research configuration first.");
    }
  }
  async function run() {
    try {
      setError("");
      const body = object(JSON.parse(draft));
      if (body.operation !== operations[tab])
        throw new Error(
          "Configuration operation does not match this workbench",
        );
      const submitted = await submitJob(body);
      setJobId(submitted.id);
      client.invalidateQueries({ queryKey: ["quant-experiments"] });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Research request failed");
    }
  }
  async function monitor() {
    try {
      if (!model.data?.result || !id)
        throw new Error("Select a retained evaluated model first");
      const plan = object(model.data.result.plan);
      const features = object(plan.features);
      const cutoff = Date.parse(String(object(plan.split).calibration_end));
      const timestamps = Array.isArray(features.timestamps)
        ? features.timestamps
        : [];
      const submitted = await submitJob({
        operation: "model_monitoring",
        model_id: selectedModel,
        dataset_id: id,
        features: model.data.result.out_of_sample
          ? features
          : {
              ...features,
              timestamps: timestamps.filter(
                (t) => typeof t === "string" && Date.parse(t) < cutoff,
              ),
            },
        maximum_standardized_mean_shift: 3,
        maximum_missing_fraction: 0.05,
        maximum_training_age_days: 30,
      });
      setJobId(submitted.id);
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Monitoring request failed");
    }
  }
  let plan: Draft = {};
  try {
    plan = object(object(JSON.parse(draft)).plan);
  } catch {
    /* Editable incomplete draft. */
  }
  const featureResult =
    job.data?.operation === "features" && job.data.result
      ? (job.data.result as unknown as FeatureResult)
      : undefined;
  const modelResult =
    job.data?.operation === "model_training" && job.data.result
      ? (job.data.result as unknown as ModelResult)
      : undefined;
  return (
    <>
      <Notice>
        Research outputs remain execution-ineligible. Daily equity/ETF inputs,
        delayed-close labels and European options estimates have explicit
        limits. Live and paper order submission stay disabled.
      </Notice>
      <Tabs tabs={tabs} selected={tab} onChange={changeTab} />
      {operations[tab] && (
        <Card
          title={
            tab === "Model laboratory"
              ? "Chronological model experiment"
              : tab + " configuration"
          }
        >
          {["Features", "Model laboratory", "Statistics"].includes(tab) && (
            <button onClick={defaults} disabled={!id}>
              Load daily research configuration
            </button>
          )}
          {tab === "Model laboratory" && draft && (
            <div className="grid-two">
              <Field label="Research hypothesis">
                <input
                  value={String(plan.hypothesis ?? "")}
                  onChange={(e) => updateModel("hypothesis", e.target.value)}
                />
              </Field>
              <Field label="Candidate family">
                <select
                  value={
                    Array.isArray(plan.candidates) &&
                    plan.candidates.length === 1
                      ? String(optionalObject(plan.candidates[0]).kind)
                      : "configured"
                  }
                  onChange={(e) =>
                    updateModel("candidates", [
                      { kind: e.target.value, alpha: 1 },
                    ])
                  }
                >
                  <option value="configured" disabled>
                    Configured candidate set
                  </option>
                  <option value="ridge">Ridge regression</option>
                  <option value="linear">Linear regression</option>
                  <option value="lasso">Lasso</option>
                  <option value="elastic_net">Elastic net</option>
                  <option value="logistic">Logistic direction model</option>
                </select>
              </Field>
              <Field label="Prediction target">
                <select
                  value={String(
                    optionalObject(plan.label).target ?? "net_return",
                  )}
                  onChange={(e) =>
                    updateModel("label", {
                      ...optionalObject(plan.label),
                      target: e.target.value,
                    })
                  }
                >
                  <option value="net_return">Delayed net return</option>
                  <option value="direction">Delayed net direction</option>
                  <option value="future_volatility">Future volatility</option>
                  <option value="maximum_drawdown">
                    Future maximum drawdown
                  </option>
                </select>
              </Field>
              <Field label="Final-test access">
                <select
                  value={String(plan.evaluate_test ?? false)}
                  onChange={(e) =>
                    updateModel("evaluate_test", e.target.value === "true")
                  }
                >
                  <option value="false">Keep final test untouched</option>
                  <option value="true">
                    Evaluate final test and record exposure
                  </option>
                </select>
              </Field>
            </div>
          )}
          {tab === "Strategy optimization" && (
            <p>
              Provide a typed strategy_discovery request: registered family,
              fixed replay policy, feature thresholds, holding steps and
              chronological windows. Search cannot alter the shared risk policy.
            </p>
          )}
          {tab === "Portfolio allocation" && (
            <p>
              Provide a typed portfolio_optimization request with aligned dated
              returns, sector/weight/liquidity/turnover constraints, explicit
              existing risk limits and licensed retention. Only long-only
              hypothetical allocations are supported.
            </p>
          )}
          <Field label="Quantitative research configuration JSON">
            <textarea
              rows={14}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="A validated configuration; no executable Python or model checkpoint paths"
            />
          </Field>
          <p className="caption">
            Inspect features, dates, purging, costs, slippage, annualization,
            seed and trial budget before running. Final testing defaults to off;
            repeated overlapping access requires an explicit acknowledgement and
            loses untouched status.
          </p>
          <button
            className="primary"
            disabled={!draft || !canWrite}
            onClick={run}
          >
            Run bounded research
          </button>
        </Card>
      )}
      {tab === "Registry & monitoring" && (
        <div className="grid-two">
          <Card title="Model registry">
            <Table
              rows={models.data ?? []}
              caption="Research model lifecycle"
              columns={[
                { accessorKey: "id", header: "Model ID" },
                { accessorKey: "state", header: "State" },
                { accessorKey: "created_at", header: "Created" },
              ]}
            />
            <Field label="Inspect model">
              <select
                value={selectedModel}
                onChange={(e) => setSelectedModel(e.target.value)}
              >
                <option value="">Select model</option>
                {models.data?.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.id.slice(0, 12)} · {m.state}
                  </option>
                ))}
              </select>
            </Field>
            {model.isError && (
              <Notice kind="error">{model.error.message}</Notice>
            )}
            {model.data && (
              <>
                <button onClick={monitor} disabled={!canWrite}>
                  Run retrospective drift diagnostics
                </button>
                <JsonView value={model.data.result} />
              </>
            )}
          </Card>
          <Card title="Review and limitations">
            <Notice>
              Independent strategy replay and risk review are absent. Model
              promotion into simulation or paper testing is blocked. Genuine
              forward-test evidence and AI-launched experiments remain
              unavailable pending earlier-phase qualification.
            </Notice>
            <p>
              Diagnostics compare current retained features with saved training
              means/scales. Missing-rate, mean-shift and age alerts do not prove
              concept drift. No automatic retraining occurs.
            </p>
            <Field label="Review state">
              <select
                value={review}
                onChange={(e) => setReview(e.target.value)}
              >
                <option value="evaluated">Evaluated</option>
                <option value="rejected">Rejected</option>
                <option value="archived">Archived</option>
              </select>
            </Field>
            <Field label="Review note">
              <textarea
                value={note}
                onChange={(e) => setNote(e.target.value)}
                rows={4}
              />
            </Field>
            <button
              disabled={
                !selectedModel || !note || context.session.role !== "admin"
              }
              onClick={async () => {
                try {
                  await api("/models/" + selectedModel + "/review", {
                    state: review,
                    note,
                  });
                  client.invalidateQueries({ queryKey: ["quant-models"] });
                  context.notify(
                    "Model review recorded; execution remains disabled.",
                  );
                } catch (e) {
                  setError(e instanceof Error ? e.message : "Review failed");
                }
              }}
            >
              Record model review
            </button>
          </Card>
        </div>
      )}
      {tab === "Experiments" && (
        <Card title="Preserved experiments and comparisons">
          <p>
            Select up to two experiments. Failed, canceled and rejected outcomes
            remain visible.
          </p>
          <div className="library-list">
            {experiments.data?.map((experiment) => (
              <label key={experiment.id}>
                <input
                  type="checkbox"
                  checked={compare.includes(experiment.id)}
                  disabled={
                    compare.length >= 2 && !compare.includes(experiment.id)
                  }
                  onChange={(e) =>
                    setCompare(
                      e.target.checked
                        ? [...compare, experiment.id]
                        : compare.filter((v) => v !== experiment.id),
                    )
                  }
                />{" "}
                {experiment.operation} · {experiment.status} ·{" "}
                {experiment.id.slice(0, 12)}
              </label>
            ))}
          </div>
          <div className="grid-two">
            {comparison.data?.map((value) => (
              <Card
                key={value.id}
                title={value.operation + " · " + value.status}
              >
                <JsonView value={value} />
              </Card>
            ))}
          </div>
        </Card>
      )}
      {error && <Notice kind="error">{error}</Notice>}
      {job.data && (
        <Card title="Research job result">
          <p className="caption">
            {context.summary?.environment === "synthetic_demo" &&
            job.data.request?.dataset_id === context.dataset?.id
              ? "Synthetic fixture result · Not market evidence or investment performance."
              : "Research result · Review source provenance and limitations."}
          </p>
          <p role="status">Research job: {job.data.status}</p>
          {["queued", "running"].includes(job.data.status) && (
            <button
              onClick={async () => {
                await api("/jobs/" + jobId + "/cancel", {});
                client.invalidateQueries({ queryKey: ["quant-job", jobId] });
              }}
            >
              Cancel research job
            </button>
          )}
          {job.data.error && <Notice kind="error">{job.data.error}</Notice>}
          {modelResult && (
            <>
              <div className="metric-grid">
                <Metric label="Model state" value={modelResult.state} />
                <Metric
                  label="Validation relative improvement"
                  value={num(
                    modelResult.validation_relative_improvement ?? null,
                    4,
                  )}
                  detail="Selection period; not financial return"
                />
                <Metric label="Execution eligibility" value="Disabled" />
              </div>
              <Table
                rows={modelResult.trials.map((t) => ({
                  ...t,
                  kind: t.configuration.kind,
                }))}
                caption="Preserved model trials"
                columns={[
                  { accessorKey: "kind", header: "Model" },
                  { accessorKey: "status", header: "Result" },
                  { accessorKey: "objective", header: "Validation loss" },
                  { accessorKey: "duration_seconds", header: "Seconds" },
                  { accessorKey: "rejection_reason", header: "Rejection" },
                ]}
              />
              {modelResult.robustness && (
                <Notice>{modelResult.robustness.reasons.join(". ")}</Notice>
              )}
            </>
          )}
          {featureResult && (
            <>
              <Table
                rows={featureResult.summary.columns}
                caption="Feature availability and distributions"
                columns={[
                  { accessorKey: "feature", header: "Feature" },
                  { accessorKey: "observations", header: "Rows" },
                  { accessorKey: "missing", header: "Missing" },
                  { accessorKey: "mean", header: "Mean" },
                  { accessorKey: "std", header: "Std" },
                ]}
              />
              <Chart
                title="Point-in-time feature history"
                data={[
                  {
                    type: "scatter",
                    mode: "lines",
                    name: featureResult.frame.config.features[0],
                    x: featureResult.frame.rows.map((r) => r.at),
                    y: featureResult.frame.rows.map((r) => r.values[0]),
                    connectgaps: false,
                  },
                ]}
              />
            </>
          )}
          {job.data.result && <JsonView value={job.data.result} />}
        </Card>
      )}
      {job.isError && <Notice kind="error">{job.error.message}</Notice>}
    </>
  );
}
