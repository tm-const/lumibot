"""Immutable research outputs on the existing DuckDB owner; sanitized typed reports."""

import csv
import io
import json
from datetime import datetime
from pathlib import Path

from quant_lab.backtests.replay import BacktestResult
from quant_lab.execution.domain import canonical, fingerprint

RESEARCH_KINDS = {"backtest", "regime", "ranking", "walk_forward", "monte_carlo", "comparison"}
FORBIDDEN = (
    "api_key",
    "api_secret",
    "password",
    "credential",
    "access_token",
    "authorization",
    "cookie",
)


def _check(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if any(word in str(key).lower() for word in FORBIDDEN):
                raise ValueError("Credential-like research field rejected")
            _check(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check(item)


class ResearchStore:
    def __init__(self, market_store):
        self.db = market_store.connection
        self.db.execute("""CREATE TABLE IF NOT EXISTS research_results
            (report_id VARCHAR PRIMARY KEY, kind VARCHAR, created_at TIMESTAMPTZ,
             dataset_ids VARCHAR, code_version VARCHAR, payload VARCHAR)""")

        self.db.execute(
            "ALTER TABLE research_results ADD COLUMN IF NOT EXISTS "
            "export_policy VARCHAR DEFAULT 'local_only'"
        )

    def put(
        self,
        kind,
        payload,
        *,
        dataset_ids: tuple[str, ...],
        code_version: str,
        now: datetime,
        export_policy: str = "local_only",
    ):
        if export_policy not in {"local_only", "synthetic_fixture", "licensed_derived"}:
            raise ValueError("Explicit supported export policy required")
        if kind not in RESEARCH_KINDS or not dataset_ids or not code_version or now.tzinfo is None:
            raise ValueError(
                "Research report requires typed kind, datasets, code identity and aware timestamp"
            )
        if kind == "backtest":
            payload = BacktestResult.model_validate(payload).model_dump(mode="json")
            if export_policy != "local_only" and export_policy != payload["data_export_policy"]:
                raise ValueError("Report export policy exceeds dataset permission")
        _check(payload)
        # Raw provider payloads are stored only through licensed HistoricalCache, not reports.
        if isinstance(payload, dict) and any(
            k in payload for k in ("events", "instruments", "credentials")
        ):
            raise ValueError("Raw history is not a research report")
        envelope = {
            "kind": kind,
            "dataset_ids": dataset_ids,
            "code_version": code_version,
            "payload": payload,
            "export_policy": export_policy,
        }
        report_id = fingerprint(envelope)
        self.db.execute(
            "INSERT INTO research_results VALUES (?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
            [
                report_id,
                kind,
                now,
                json.dumps(dataset_ids),
                code_version,
                canonical(payload),
                export_policy,
            ],
        )
        return report_id

    def get(self, report_id):
        row = self.db.execute(
            "SELECT kind,dataset_ids,code_version,payload,export_policy "
            "FROM research_results WHERE report_id=?",
            [report_id],
        ).fetchone()
        return (
            {
                "report_id": report_id,
                "kind": row[0],
                "dataset_ids": json.loads(row[1]),
                "code_version": row[2],
                "payload": json.loads(row[3]),
                "export_policy": row[4],
            }
            if row
            else None
        )

    def export(self, report_id, path: Path):
        report = self.get(report_id)
        if report is None:
            raise ValueError("Unknown research report")
        _check(report)
        if report["export_policy"] == "local_only":
            raise ValueError("Report export requires explicit dataset/license permission")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".json":
            path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
        elif path.suffix == ".csv":
            # One row per leaf path, preserving structure and nulls without inventing columns.
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(["report_id", "path", "value_json"])

            def write(value, segments):
                if isinstance(value, dict):
                    for k, v in sorted(value.items()):
                        write(v, (*segments, k))
                elif isinstance(value, list):
                    for i, v in enumerate(value):
                        write(v, (*segments, str(i)))
                else:
                    writer.writerow(
                        [report_id, "/".join(segments), json.dumps(value, allow_nan=False)]
                    )

            write(report["payload"], ())
            path.write_text(output.getvalue())
        else:
            raise ValueError("Use JSON or CSV research export")
