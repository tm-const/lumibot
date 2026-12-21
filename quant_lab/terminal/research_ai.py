"""Research evidence/contract APIs. Inference requires separate native qualification."""

import json
from datetime import UTC, datetime
from typing import Literal

from fastapi import HTTPException, Query, Request, Response
from pydantic import AwareDatetime

from quant_lab.agents.research_budget import ResearchBudgetLedger
from quant_lab.agents.research_models import registry
from quant_lab.research.evidence import EvidenceInput, EvidenceStore, HypothesisInput
from quant_lab.terminal.security import authorize


def install_research(app, envelope):
    store = app.state.store
    evidence = EvidenceStore(store)
    app.state.evidence = evidence
    store.evidence_maintenance = evidence.purge
    budget = ResearchBudgetLedger(store)

    @app.get("/api/v1/ai-research/budget")
    def budget_snapshot(request: Request):
        user = authorize(request)
        return envelope(request, budget.snapshot(user["user_id"]))

    @app.get("/api/v1/ai-research/status")
    def status(request: Request):
        authorize(request)
        return envelope(
            request,
            {
                "native_runtime": "lumibot",
                "model_execution": "disabled_pending_qualification",
                "agent_definitions": [item.model_dump(mode="json") for item in registry()],
                "provider_models": [],
                "model_calls": 0,
                "reported_usage": None,
                "reported_cost": None,
                "evidence_registry": "available",
                "full_text_search": "sqlite_fts5",
                "hypotheses": "drafts; no self-validation",
                "blockers": [
                    "Connected approved model profile and real prompt evals required",
                    "Provider capabilities, privacy and budget controls need qualification",
                    "Phase 7 external paper pipeline is not qualified",
                ],
                "broker_submission": False,
            },
        )

    @app.get("/api/v1/evidence")
    def search(
        request: Request,
        as_of: AwareDatetime,
        mode: Literal["historical", "current"] = "historical",
        q: str = "",
        offset: int = Query(0, ge=0, le=10000),
        limit: int = Query(50, ge=1, le=100),
    ):
        return envelope(
            request,
            evidence.search(
                authorize(request), query=q, as_of=as_of, mode=mode, offset=offset, limit=limit
            ),
        )

    @app.post("/api/v1/evidence", status_code=201)
    def add(body: EvidenceInput, request: Request):
        user = authorize(request, write=True)
        if body.calculation_id:
            calculation = store.job(body.calculation_id, user)
            if calculation["status"] != "succeeded":
                raise HTTPException(
                    422, "Calculation reference must identify an owned completed job"
                )
        key = evidence.add(user, body)
        return envelope(
            request, {"id": key, "verification": "provided; not independently verified"}
        )

    @app.get("/api/v1/evidence/{evidence_id}")
    def get(
        evidence_id: str,
        request: Request,
        as_of: AwareDatetime,
        mode: Literal["historical", "current"] = "historical",
    ):
        return envelope(
            request, evidence.get(evidence_id, authorize(request), as_of=as_of, mode=mode)
        )

    @app.delete("/api/v1/evidence/{evidence_id}")
    def remove(evidence_id: str, request: Request):
        evidence.remove(evidence_id, authorize(request, write=True))
        return envelope(request, {"deleted": True})

    @app.get("/api/v1/evidence/{evidence_id}/export")
    def export(evidence_id: str, request: Request):
        item = evidence.get(
            evidence_id, authorize(request), as_of=datetime.now(UTC), mode="current"
        )
        if item["payload"]["export_policy"] != "licensed_summary":
            raise HTTPException(403, "Evidence export permission is absent")
        return Response(
            json.dumps(item, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": "attachment; filename=evidence-summary.json"},
        )

    @app.get("/api/v1/hypotheses")
    def hypotheses(request: Request):
        return envelope(request, evidence.hypotheses(authorize(request)))

    @app.post("/api/v1/hypotheses", status_code=201)
    def hypothesis(body: HypothesisInput, request: Request):
        return envelope(
            request,
            {
                "id": evidence.save_hypothesis(authorize(request, write=True), body),
                "execution_eligible": False,
            },
        )
