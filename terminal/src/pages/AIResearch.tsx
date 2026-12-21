import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, query } from "../api";
import {
  Card,
  Empty,
  Field,
  JsonView,
  Loading,
  Notice,
  Table,
} from "../components";
import type { TerminalContext } from "../context";
interface Evidence {
  id: string;
  owner: string;
  expires_at: string;
  verification: string;
  date_is_estimated: boolean;
  source_group: string;
  payload: {
    title: string;
    summary: string;
    source_id: string;
    document_id: string;
    version_id: string;
    published_at: string | null;
    available_at: string | null;
    estimate_reason: string | null;
    export_policy: string;
    kind: string;
  };
}
interface Status {
  model_execution: string;
  blockers: string[];
  agent_definitions: Array<{
    agent_id: string;
    enabled: false;
    qualification: string;
    allowed_tools: string[];
  }>;
}
export default function AIResearch({ context }: { context: TerminalContext }) {
  const client = useQueryClient();
  const [mode, setMode] = useState("historical");
  const [cutoff, setCutoff] = useState("");
  const [openedAt] = useState(() => new Date().toISOString());
  const asOf = cutoff || context.asOf || openedAt;
  const [search, setSearch] = useState("");
  const [searchTerm, setSearchTerm] = useState("");
  useEffect(() => {
    const timer = window.setTimeout(() => setSearchTerm(search), 200);
    return () => window.clearTimeout(timer);
  }, [search]);
  const [input, setInput] = useState("");
  const [hypothesis, setHypothesis] = useState("");
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<Evidence | null>(null);
  const canWrite = context.session.role !== "viewer";
  useEffect(() => setSelected(null), [asOf, mode, context.dataset?.id]);
  const status = useQuery({
    queryKey: ["ai-status"],
    queryFn: () => api<Status>("/ai-research/status"),
  });
  const budget = useQuery({
    queryKey: ["research-budget"],
    queryFn: () => api<Record<string, unknown>>("/ai-research/budget"),
  });
  const records = useQuery({
    queryKey: ["evidence", mode, asOf, searchTerm],
    queryFn: () =>
      api<{ items: Evidence[] }>(
        "/evidence?" + query({ mode, as_of: asOf, q: searchTerm }),
      ),
  });
  useEffect(() => {
    const expiries = (records.data?.items ?? []).map((item) =>
      Date.parse(item.expires_at),
    );
    if (selected) expiries.push(Date.parse(selected.expires_at));
    if (!expiries.length) return;
    const timer = window.setTimeout(
      () => {
        const now = Date.now();
        setSelected((item) =>
          item && Date.parse(item.expires_at) > now ? item : null,
        );
        client.removeQueries({ queryKey: ["evidence"], type: "inactive" });
        client.setQueriesData<{ items: Evidence[] }>(
          { queryKey: ["evidence"] },
          (data) =>
            data
              ? {
                  ...data,
                  items: data.items.filter(
                    (item) => Date.parse(item.expires_at) > now,
                  ),
                }
              : data,
        );
        client.invalidateQueries({ queryKey: ["hypotheses"] });
      },
      Math.max(0, Math.min(...expiries) - Date.now() + 5),
    );
    return () => window.clearTimeout(timer);
  }, [records.data, selected, client]);
  const hypotheses = useQuery({
    queryKey: ["hypotheses"],
    queryFn: () =>
      api<Array<{ id: string; payload: Record<string, unknown> }>>(
        "/hypotheses",
      ),
  });
  function example() {
    setInput(
      JSON.stringify(
        {
          source_id: "synthetic-demo",
          document_id: "demo-evidence",
          version_id: "v1",
          title: "Synthetic research evidence",
          summary:
            "Synthetic workflow fixture; no observed financial facts or model conclusions.",
          kind: "opinion",
          assets: [context.symbol],
          published_at: asOf,
          available_at: asOf,
          availability_basis: "declared",
          retrieved_at: new Date().toISOString(),
          license_label: "synthetic_fixture",
          retention_hours: 1,
          export_policy: "licensed_summary",
        },
        null,
        2,
      ),
    );
  }
  return (
    <>
      <Notice kind="warning">
        Model execution is disabled pending native provider and real-prompt
        qualification. Evidence and hypothesis records work offline. No
        AI-generated report or usage is fabricated.
      </Notice>
      <Card title="Native agent qualification">
        {status.isPending ? (
          <Loading />
        ) : status.isError ? (
          <Notice kind="error">{status.error.message}</Notice>
        ) : (
          <>
            <p>
              {status.data.model_execution.replaceAll("_", " ")} · No brokerage
              execution authority
            </p>
            <details>
              <summary>Planned specialist capability contracts</summary>
              <Table
                rows={status.data.agent_definitions}
                caption="Research agent qualification"
                columns={[
                  { accessorKey: "agent_id", header: "Role" },
                  { accessorKey: "qualification", header: "Qualification" },
                  {
                    accessorKey: "allowed_tools",
                    header: "Planned deterministic service scope",
                  },
                ]}
              />
              <JsonView value={status.data.blockers} />
            </details>
          </>
        )}
      </Card>
      <div className="toolbar wrap">
        <Field label="Research temporal mode">
          <select
            value={mode}
            onChange={(e) => {
              setMode(e.target.value);
              setSelected(null);
            }}
          >
            <option value="historical">
              Historical · public availability cutoff
            </option>
            <option value="current">
              Current documents · no backtest publication restriction
            </option>
          </select>
        </Field>
        <Field label="Evidence as-of UTC">
          <input
            value={cutoff || asOf}
            onChange={(e) => {
              setCutoff(e.target.value);
              setSelected(null);
            }}
          />
        </Field>
        <Field label="Search evidence text">
          <input value={search} onChange={(e) => setSearch(e.target.value)} />
        </Field>
      </div>
      <Notice>
        Provided source text is untrusted and not independently verified.
        Historical undated sources require a documented availability estimate.
        Syndicated copies do not establish independent confirmation.
      </Notice>
      <div className="grid-two">
        <Card title="Evidence and source versions">
          {records.isPending ? (
            <Loading />
          ) : records.isError ? (
            <Notice kind="error">{records.error.message}</Notice>
          ) : records.data.items.length ? (
            records.data.items.map((item) => (
              <button key={item.id} onClick={() => setSelected(item)}>
                {item.payload.title} · {item.payload.source_id} ·{" "}
                {item.date_is_estimated
                  ? "estimated availability"
                  : (item.payload.available_at ?? "availability unknown")}
              </button>
            ))
          ) : (
            <Empty title="No evidence available at this cutoff" />
          )}
          {selected && (
            <>
              <h3>{selected.payload.title}</h3>
              <p>{selected.payload.summary}</p>
              <p className="caption">
                {selected.verification} · Published{" "}
                {selected.payload.published_at ?? "unknown"} · Available{" "}
                {selected.payload.available_at ?? "unknown"} · Version{" "}
                {selected.payload.version_id}
              </p>
              {selected.date_is_estimated && (
                <Notice>{selected.payload.estimate_reason}</Notice>
              )}
              <details>
                <summary>Source, licensing and provenance</summary>
                <JsonView value={selected} />
              </details>
              {selected.payload.export_policy === "licensed_summary" && (
                <a
                  className="button"
                  href={"/api/v1/evidence/" + selected.id + "/export"}
                >
                  Export licensed summary
                </a>
              )}
              <button
                disabled={!canWrite}
                onClick={async () => {
                  try {
                    await api("/evidence/" + selected.id, undefined, "DELETE");
                    setSelected(null);
                    await client.invalidateQueries({ queryKey: ["evidence"] });
                    await client.invalidateQueries({
                      queryKey: ["hypotheses"],
                    });
                  } catch (err) {
                    setError(
                      err instanceof Error ? err.message : "Delete failed",
                    );
                  }
                }}
              >
                Remove evidence
              </button>
            </>
          )}
        </Card>
        <Card title="Register permitted evidence summary">
          {context.dataset?.environment === "demo" && (
            <button onClick={example}>Load synthetic evidence example</button>
          )}
          <Field label="Evidence provenance JSON">
            <textarea
              rows={12}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Source/version, summary, dates and date basis, license and explicit retention"
            />
          </Field>
          <button
            disabled={!canWrite || !input}
            onClick={async () => {
              try {
                setError("");
                const value = await api<{ id: string }>(
                  "/evidence",
                  JSON.parse(input),
                );
                context.notify("Unverified evidence saved: " + value.id);
                await client.invalidateQueries({ queryKey: ["evidence"] });
              } catch (err) {
                setError(
                  err instanceof Error ? err.message : "Invalid evidence",
                );
              }
            }}
          >
            Save evidence
          </button>
          <p className="caption">
            Only retain summaries permitted by your source license. Default
            export is disabled. Never paste credentials or private
            authentication URLs.
          </p>
        </Card>
      </div>
      <Card title="Hypotheses and revisions">
        <p className="caption">
          Evidence IDs must be accessible at the declared cutoff. A hypothesis
          cannot mark itself validated. Failed and contradicted revisions stay
          visible.
        </p>
        <Field label="Hypothesis definition JSON">
          <textarea
            rows={7}
            value={hypothesis}
            onChange={(e) => setHypothesis(e.target.value)}
            placeholder="Title, thesis, evidence references, invalidation conditions, evaluation_method, mode, as_of and optional revision_of"
          />
        </Field>
        <button
          disabled={!canWrite || !hypothesis}
          onClick={async () => {
            try {
              setError("");
              await api("/hypotheses", JSON.parse(hypothesis));
              await client.invalidateQueries({ queryKey: ["hypotheses"] });
              context.notify(
                "Research hypothesis saved; no execution authority.",
              );
            } catch (err) {
              setError(
                err instanceof Error ? err.message : "Invalid hypothesis",
              );
            }
          }}
        >
          Save hypothesis
        </button>
        {hypotheses.isError ? (
          <Notice kind="error">{hypotheses.error.message}</Notice>
        ) : hypotheses.isPending ? (
          <Loading />
        ) : hypotheses.data?.length ? (
          <JsonView value={hypotheses.data} />
        ) : (
          <Empty title="No saved hypotheses" />
        )}
      </Card>
      <Card title="Research call reservation ledger">
        <p className="caption">
          Reservations are not provider calls or charges. Unknown usage retains
          its possible envelope. Provider-native integration and actual model
          usage remain unqualified.
        </p>
        {budget.isError ? (
          <Notice kind="error">{budget.error.message}</Notice>
        ) : (
          <JsonView value={budget.data ?? { status: "loading" }} />
        )}
      </Card>
      {error && <Notice kind="error">{error}</Notice>}
    </>
  );
}
