import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import type { TerminalContext } from "../context";
import { Card, JsonView, Metric, Notice, Table } from "../components";

interface Status {
  readiness: { ready: boolean };
  uptime_seconds: number;
  process: { rss_bytes: number; cpu_seconds: number };
  disk: {
    free_bytes: number;
    database_bytes: number;
    analytical_bytes: number;
  };
  database: { schema: number; integrity: string };
  worker: {
    state: string;
    heartbeat_at: string;
    active_job: string | null;
  } | null;
  queue: Record<string, number>;
  research_paused: boolean;
  backup_configured: boolean;
  backup_interval_hours: number;
  backups: Record<string, unknown>[];
  alerts: Record<string, unknown>[];
  gates: Record<string, unknown>[];
}

export default function Operations({ context }: { context: TerminalContext }) {
  const client = useQueryClient();
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const admin = context.session.role === "admin";
  const status = useQuery({
    queryKey: ["operations"],
    queryFn: () => api<Status>("/ops/status"),
    enabled: admin,
    refetchInterval: 10000,
  });
  const schedules = useQuery({
    queryKey: ["ops-schedules"],
    queryFn: () => api<Record<string, unknown>[]>("/ops/schedules"),
    enabled: admin,
    refetchInterval: 30000,
  });
  async function action(path: string, body: Record<string, unknown>) {
    setBusy(true);
    try {
      await api(path, body);
      setMessage(
        path.endsWith("/verify")
          ? "Isolated restore verified. Running state was preserved."
          : path.endsWith("backups")
            ? "Encrypted snapshot created. Verify restoration before relying on it."
            : "Research admission and scheduling pause updated.",
      );
      await client.invalidateQueries({ queryKey: ["operations"] });
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Operation failed");
    } finally {
      setBusy(false);
    }
  }
  if (!admin)
    return (
      <Notice>
        Operational administration requires an administrator session.
      </Notice>
    );
  if (status.isError)
    return <Notice kind="error">{status.error.message}</Notice>;
  if (!status.data) return <Notice>Loading operational status…</Notice>;
  const s = status.data;
  return (
    <>
      <Card title="Operational administration">
        <div className="metric-grid">
          <Metric
            label="Service readiness"
            value={s.readiness.ready ? "Ready" : "Degraded"}
            detail="Runtime checks; deployment gates below"
          />
          <Metric
            label="Process memory"
            value={(s.process.rss_bytes / 1024 ** 2).toFixed(1) + " MiB"}
          />
          <Metric
            label="Disk free"
            value={(s.disk.free_bytes / 1024 ** 3).toFixed(1) + " GiB"}
          />
          <Metric
            label="Research admission"
            value={s.research_paused ? "Paused" : "Open"}
          />
        </div>
        <p>
          Schema {s.database.schema} · Integrity {s.database.integrity} · Uptime{" "}
          {s.uptime_seconds.toFixed(0)} s
        </p>
        <div className="form-actions">
          <button
            disabled={busy}
            onClick={() =>
              action("/ops/research-pause", { paused: !s.research_paused })
            }
          >
            {s.research_paused
              ? "Resume research admission"
              : "Pause research admission"}
          </button>
          <button
            disabled={busy || !s.backup_configured}
            onClick={() => action("/ops/backups", {})}
          >
            Create encrypted backup
          </button>
        </div>
        <p className="caption">
          Pause prevents new studies and future scheduled admission. Cancel an
          active study from its job page. Backup keys are configured on the
          server; restoration is an operator command into new isolated state.
        </p>
        <p className="caption">
          Scheduled backup interval:{" "}
          {s.backup_interval_hours ? s.backup_interval_hours + " hours" : "off"}
          . Paper and live submission remain disabled.
        </p>
        {message && <Notice>{message}</Notice>}
      </Card>
      <div className="grid-two">
        <Card title="Worker heartbeat">
          <JsonView value={s.worker} />
          <JsonView value={s.queue} />
        </Card>
        <Card title="Local operational alerts">
          <Table
            rows={s.alerts}
            caption="Deduplicated local alerts"
            columns={[
              { accessorKey: "at", header: "Observed" },
              { accessorKey: "severity", header: "Severity" },
              { accessorKey: "code", header: "Action category" },
            ]}
          />
          <p className="caption">
            Alerts stay local. External notification delivery is not configured.
          </p>
        </Card>
      </div>
      <Card title="Deployment readiness gates">
        <Table
          rows={s.gates}
          caption="Evidence and blockers"
          columns={[
            { accessorKey: "gate", header: "Gate" },
            { accessorKey: "status", header: "Status" },
            { accessorKey: "reason", header: "Evidence / blocker" },
          ]}
        />
      </Card>
      <Card title="Encrypted backup inventory">
        <div className="form-actions">
          {s.backups
            .filter((b) => b.state !== "expired")
            .map((b) => (
              <button
                key={String(b.id)}
                disabled={busy || !s.backup_configured}
                onClick={() => action("/ops/backups/" + b.id + "/verify", {})}
              >
                Verify restore {String(b.id).slice(0, 8)}
              </button>
            ))}
        </div>
        <Table
          rows={s.backups}
          caption="Retained encrypted snapshots"
          columns={[
            { accessorKey: "id", header: "Snapshot" },
            { accessorKey: "state", header: "State" },
            { accessorKey: "created_at", header: "Created" },
            { accessorKey: "expires_at", header: "Expires" },
            { accessorKey: "bytes", header: "Bytes" },
            { accessorKey: "verified_at", header: "Restore receipt" },
          ]}
        />
      </Card>
      <Card title="Research schedules">
        <Table
          rows={schedules.data ?? []}
          caption="Administrator research schedules"
          columns={[
            { accessorKey: "title", header: "Schedule" },
            { accessorKey: "enabled", header: "Enabled" },
            { accessorKey: "timezone", header: "Time zone" },
            { accessorKey: "next_at", header: "Next slot" },
            { accessorKey: "expires_at", header: "Source expires" },
          ]}
        />
        <p className="caption">
          Typed API configuration only. Missed slots are recorded without
          catch-up; final holdout evaluation and execution cannot be scheduled.
        </p>
      </Card>
    </>
  );
}
