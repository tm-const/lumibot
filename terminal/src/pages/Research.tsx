import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  api,
  query,
  type Dataset,
  type System,
  type WorkspaceItem,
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
  num,
} from "../components";
export default function Research({
  context,
  route,
}: {
  context: TerminalContext;
  route: string;
}) {
  const system = useQuery({
    queryKey: ["system"],
    queryFn: () => api<System>("/system"),
    staleTime: 30000,
  });
  const providers = useQuery({
    queryKey: ["providers"],
    queryFn: () => api<Array<Record<string, unknown>>>("/system/providers"),
    enabled: route === "providers",
  });
  if (route === "library") return <Library context={context} />;
  if (route === "settings") return <Settings context={context} />;
  if (route === "ai")
    return (
      <>
        <Notice kind="warning">
          Research AI is not configured for this workspace.
        </Notice>
        <Card title="Existing framework, explicit qualification">
          <p>
            LumiBot's AI infrastructure is available upstream. This terminal
            does not yet have a qualified research-only tool policy, inference
            credentials, evidence normalization or cost authorization.
          </p>
          <p>
            No model or article content is fabricated. Full multi-agent
            orchestration is deferred to Phase 8.
          </p>
          <div className="metric-grid">
            <Metric label="Model" value="Not selected" />
            <Metric label="Inference calls" value="None" />
            <Metric label="Execution authority" value="Disabled" />
          </div>
        </Card>
        <Card title="Research evidence library">
          <p>
            Save human-reviewed notes, sources and experiment results in
            Research library while AI prerequisites are evaluated.
          </p>
        </Card>
      </>
    );
  if (route === "providers")
    return (
      <>
        <Card title="Provider capabilities and connection state">
          <Table
            rows={providers.data ?? []}
            caption="Data provider status"
            columns={[
              { accessorKey: "id", header: "Provider" },
              { accessorKey: "status", header: "Status" },
              { accessorKey: "stocks_feed", header: "Stock feed" },
              { accessorKey: "options_feed", header: "Options feed" },
              { accessorKey: "note", header: "Notes" },
            ]}
          />
        </Card>
        <Notice>
          Provider configuration is server-side. No API keys are exposed or
          edited here. IEX and indicative feeds remain explicit; no paid
          fallback is enabled.
        </Notice>
        <Card title="Current dataset coverage">
          <JsonView value={context.summary} />
        </Card>
      </>
    );
  if (system.isPending) return <Loading />;
  if (system.isError)
    return <Notice kind="error">{system.error.message}</Notice>;
  const s = system.data;
  return (
    <>
      <div className="metric-grid">
        <Metric
          label="Application"
          value={"v" + s.version}
          detail={"LumiBot " + s.lumibot}
        />
        <Metric label="Database" value={s.database} />
        <Metric label="Worker" value={s.worker} />
        <Metric
          label="Execution"
          value="Disabled"
          detail="Paper and live submission"
        />
      </div>
      <div className="grid-two">
        <Card title="API timing samples">
          <Chart
            title="Measured API handler latency"
            data={[
              {
                type: "scatter",
                mode: "lines",
                x: s.api_latency_ms.map((_, n) => n + 1),
                y: s.api_latency_ms,
                name: "Handler latency (ms)",
                line: { color: "#63b3ee" },
              },
            ]}
          />
          <p className="caption">
            Actual server handler timings, excluding browser/network transfer.
          </p>
        </Card>
        <Card title="Background queue">
          <JsonView value={s.queue} />
          <p>QuantStats Lumi {s.quantstats_lumi}</p>
          <p className="caption">
            Local bounded worker · no Redis/Celery service
          </p>
        </Card>
      </div>
      <Card title="Feature and dependency status">
        <Table
          rows={s.capabilities}
          caption="Feature status and prerequisites"
          columns={[
            { accessorKey: "id", header: "Capability" },
            { accessorKey: "status", header: "Status" },
            { accessorKey: "detail", header: "Details / prerequisites" },
          ]}
        />
      </Card>
    </>
  );
}
function Library({ context }: { context: TerminalContext }) {
  const client = useQueryClient();
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState("");
  const [title, setTitle] = useState("Research note");
  const [body, setBody] = useState("");
  const [error, setError] = useState("");
  const library = useQuery({
    queryKey: ["library", search],
    queryFn: () => api<WorkspaceItem[]>("/research?" + query({ q: search })),
  });
  const item = useQuery({
    queryKey: ["item", selected],
    queryFn: () => api<WorkspaceItem>("/research/" + selected),
    enabled: !!selected,
  });
  async function save() {
    try {
      await api("/research", {
        kind: "note",
        title,
        tags: ["research"],
        payload: { body },
      });
      client.invalidateQueries({ queryKey: ["library"] });
      setBody("");
      context.notify("Research note saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save");
    }
  }
  return (
    <>
      <div className="toolbar">
        <Field label="Search title or tags">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search research"
          />
        </Field>
      </div>
      <div className="grid-builder">
        <Card title="Saved research">
          <div className="library-list">
            {library.data?.map((i) => (
              <button
                key={i.id}
                onClick={() => setSelected(i.id)}
                className={i.id === selected ? "selected" : ""}
              >
                <strong>{i.title}</strong>
                <span className="pill">{i.kind}</span>
                <small>
                  {i.tags.join(" · ")}
                  {i.archived ? " · archived" : ""}
                </small>
              </button>
            ))}
          </div>
          {library.data?.length === 0 && (
            <Empty title="No matching saved research" />
          )}
        </Card>
        <Card title={item.data?.title ?? "Write a research note"}>
          {item.data ? (
            <>
              <div className="form-actions">
                <a
                  href={"/api/v1/research/" + selected + "/export"}
                  className="button"
                  download
                >
                  Export JSON
                </a>
                <a
                  href={"/api/v1/research/" + selected + "/export?format=csv"}
                  className="button"
                  download
                >
                  Export CSV
                </a>
                <button
                  onClick={async () => {
                    await api(
                      "/research/" +
                        selected +
                        "/archive?archived=" +
                        !item.data?.archived,
                      {},
                    );
                    client.invalidateQueries({ queryKey: ["library"] });
                    client.invalidateQueries({ queryKey: ["item", selected] });
                  }}
                >
                  {item.data.archived ? "Restore" : "Archive"}
                </button>
                <button
                  onClick={async () => {
                    await api("/research", {
                      kind: item.data?.kind,
                      title: item.data?.title + " — copy",
                      tags: item.data?.tags,
                      payload: item.data?.payload,
                    });
                    client.invalidateQueries({ queryKey: ["library"] });
                    context.notify("Research configuration duplicated.");
                  }}
                >
                  Duplicate
                </button>
                <button onClick={() => setSelected("")}>New note</button>
              </div>
              <JsonView value={item.data.payload} />
            </>
          ) : (
            <>
              <Field label="Note title">
                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                />
              </Field>
              <Field label="Research note">
                <textarea
                  rows={12}
                  value={body}
                  onChange={(e) => setBody(e.target.value)}
                  placeholder="Objective, sources, findings and limitations. External text is untrusted."
                />
              </Field>
              <button className="primary" onClick={save}>
                Save note
              </button>
            </>
          )}
          {error && <Notice kind="error">{error}</Notice>}
        </Card>
      </div>
    </>
  );
}
function Settings({ context }: { context: TerminalContext }) {
  const client = useQueryClient();
  const [poll, setPoll] = useState(String(context.pollingSeconds));
  useEffect(
    () => setPoll(String(context.pollingSeconds)),
    [context.pollingSeconds],
  );
  const [dataset, setDataset] = useState("");
  const [retention, setRetention] = useState("24");
  const [message, setMessage] = useState("");
  return (
    <>
      <div className="grid-two">
        <Card title="Research preferences">
          <Field label="Preferred polling interval (seconds)">
            <input
              type="number"
              min={1}
              max={60}
              value={poll}
              onChange={(e) => setPoll(e.target.value)}
            />
          </Field>
          <button
            onClick={async () => {
              const seconds = Number(poll);
              if (!Number.isFinite(seconds) || seconds < 1 || seconds > 60) {
                context.notify(
                  "Polling interval must be between 1 and 60 seconds.",
                );
                return;
              }
              await api("/research", {
                kind: "preferences",
                title: "Terminal preferences",
                tags: ["preferences"],
                payload: {
                  polling_seconds: Number(poll),
                  theme: context.theme,
                },
              });
              context.setPollingSeconds(seconds);
              client.invalidateQueries({ queryKey: ["library"] });
              context.notify(
                "Preferences saved to your workspace. Theme is also retained locally.",
              );
            }}
          >
            Save preferences
          </button>
          <p className="caption">
            Theme can be changed in the header. Broker credentials and execution
            limits are not editable from this terminal.
          </p>
        </Card>
        <Card title="Import licensed local history">
          <Notice>
            Administrator permission required. Retention must be permitted by
            your data license; this form does not grant redistribution rights.
          </Notice>
          <Field label="HistoricalDataset JSON">
            <textarea
              rows={8}
              value={dataset}
              onChange={(e) => setDataset(e.target.value)}
            />
          </Field>
          <Field label="Retention hours (1–168)">
            <input
              type="number"
              min={1}
              max={168}
              value={retention}
              onChange={(e) => setRetention(e.target.value)}
            />
          </Field>
          <button
            onClick={async () => {
              try {
                await api("/market/datasets", {
                  dataset: JSON.parse(dataset),
                  title: "Imported local history",
                  retention_hours: Number(retention),
                  shared: false,
                });
                client.invalidateQueries({ queryKey: ["datasets"] });
                setMessage(
                  "Dataset imported within the explicit retention window.",
                );
              } catch (err) {
                setMessage(
                  err instanceof Error ? err.message : "Invalid dataset",
                );
              }
            }}
          >
            Validate and import
          </button>
          {message && <Notice>{message}</Notice>}
        </Card>
      </div>
      <Card title="Safety and environment">
        <dl className="definition-list">
          <dt>Session role</dt>
          <dd>{context.session.role}</dd>
          <dt>Dataset environment</dt>
          <dd>{context.summary?.environment}</dd>
          <dt>Live and paper submission</dt>
          <dd>Disabled on the server</dd>
          <dt>Market-data export</dt>
          <dd>{context.summary?.data_export_policy}</dd>
        </dl>
      </Card>
    </>
  );
}
