import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type WorkspaceItem, type MetricReport } from "../api";
import {
  Card,
  Chart,
  Empty,
  Field,
  JsonView,
  Metric,
  Notice,
  pct,
} from "../components";
import type { TerminalContext } from "../context";
interface ReplaySession {
  id: string;
  title: string;
  environment: string;
  status: string;
  cursor: number;
  error: string | null;
  result: {
    performance: MetricReport;
    equity: Array<{ at: string; equity: number }>;
  } | null;
}
export default function Testing({ context }: { context: TerminalContext }) {
  const client = useQueryClient();
  const [selected, setSelected] = useState("");
  const [template, setTemplate] = useState("");
  const [mode, setMode] = useState("historical_replay");
  const [speed, setSpeed] = useState(1000);
  const [error, setError] = useState("");
  const sessions = useQuery({
    queryKey: ["replay-sessions"],
    queryFn: () => api<ReplaySession[]>("/replay"),
  });
  const source = useQuery({
    queryKey: ["item", template],
    queryFn: () => api<WorkspaceItem>("/research/" + template),
    enabled: !!template,
  });
  const session = useQuery({
    queryKey: ["replay", selected],
    queryFn: () => api<ReplaySession>("/replay/" + selected),
    enabled: !!selected,
  });
  async function control(action: string) {
    try {
      setError("");
      await api("/replay/" + selected + "/control", {
        action,
        expected_cursor: session.data?.cursor,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Control failed");
    }
    await client.invalidateQueries({ queryKey: ["replay", selected] });
    await client.invalidateQueries({ queryKey: ["replay-sessions"] });
  }
  useEffect(() => {
    if (session.data?.status !== "running") return;
    const timer = window.setTimeout(() => {
      void control("step");
    }, speed);
    return () => window.clearTimeout(timer);
  }, [session.data, speed]);
  const templates = context.library.filter(
    (i) => i.kind === "experiment" && i.title.endsWith("configuration"),
  );
  return (
    <>
      <Notice>
        Internal fills and replay results only. Alpaca paper submission remains
        disabled pending equity risk, lifecycle and account acceptance
        qualification.
      </Notice>
      <div className="grid-two">
        <Card title="Create isolated testing experiment">
          <Field label="Testing environment">
            <select value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="historical_replay">
                Historical market replay
              </option>
              <option value="internal_forward">
                Internal forward simulation · retained events
              </option>
            </select>
          </Field>
          <Field label="Testing experiment template">
            <select
              value={template}
              onChange={(e) => setTemplate(e.target.value)}
            >
              <option value="">Select a saved configuration</option>
              {templates.map((i) => (
                <option value={i.id} key={i.id}>
                  {i.title}
                </option>
              ))}
            </select>
          </Field>
          <button
            disabled={!source.data || context.session.role === "viewer"}
            onClick={async () => {
              try {
                const item = await api<ReplaySession>(
                  "/replay",
                  {
                    title: "Controlled " + mode.replaceAll("_", " "),
                    environment: mode,
                    dataset_id: source.data?.payload?.dataset_id,
                    experiment: source.data?.payload?.experiment,
                  },
                  "POST",
                  { "Idempotency-Key": crypto.randomUUID() },
                );
                setSelected(item.id);
                await client.invalidateQueries({
                  queryKey: ["replay-sessions"],
                });
              } catch (err) {
                setError(
                  err instanceof Error ? err.message : "Creation failed",
                );
              }
            }}
          >
            Create simulation
          </button>
          <p className="caption">
            Uses the same scheduled strategy, risk, costs and event clock as the
            saved backtest. Retained-data forward mode does not subscribe to a
            live feed.
          </p>
          <Field label="Playback delay">
            <select
              value={speed}
              onChange={(e) => setSpeed(Number(e.target.value))}
            >
              <option value={250}>250 ms per event</option>
              <option value={1000}>1 second per event</option>
              <option value={3000}>3 seconds per event</option>
            </select>
          </Field>
        </Card>
        <Card title="Saved testing sessions">
          {sessions.data?.length ? (
            sessions.data.map((i) => (
              <button key={i.id} onClick={() => setSelected(i.id)}>
                {i.title} · {i.status} · {i.cursor} events
              </button>
            ))
          ) : (
            <Empty title="No testing sessions yet" />
          )}
        </Card>
      </div>
      {error && <Notice kind="error">{error}</Notice>}
      {session.data && (
        <Card title="Replay state and accounting">
          <Notice>
            {session.data.environment} · {session.data.status} ·{" "}
            {session.data.cursor} completed events · broker submission disabled
          </Notice>
          <div className="form-actions">
            {[
              ["step", "Step event"],
              ["resume", "Play replay"],
              ["pause", "Pause replay"],
              ["stop", "Stop experiment"],
            ].map(([action, label]) => (
              <button
                key={action}
                onClick={() => void control(action)}
                disabled={
                  context.session.role === "viewer" ||
                  ["completed", "failed", "stopped"].includes(
                    session.data!.status,
                  )
                }
              >
                {label}
              </button>
            ))}
          </div>
          {session.data.error && (
            <Notice kind="error">{session.data.error}</Notice>
          )}
          {session.data.result && (
            <>
              <Metric
                label="Replay total return"
                value={pct(
                  session.data.result.performance.metrics.total_return,
                )}
              />
              <Chart
                title="Controlled replay equity"
                data={[
                  {
                    type: "scatter",
                    mode: "lines",
                    x: session.data.result.equity.map((e) => e.at),
                    y: session.data.result.equity.map((e) => e.equity),
                    name: "Internal replay equity",
                  },
                ]}
              />
              <details>
                <summary>Replay results and assumptions</summary>
                <JsonView value={session.data.result} />
              </details>
            </>
          )}
        </Card>
      )}
    </>
  );
}
