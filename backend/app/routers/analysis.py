"""Analysis, planning and before/after preview endpoints (Tab 2)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from ..core.anomalies import analyze_dataset
from ..core.balancing import detect_imbalance
from ..core.executor import build_preview
from ..core.planner import build_plan, default_decisions, plan_from_session
from ..config import settings
from ..errors import PayloadError
from ..schemas import DecisionIn, PlanRequest, PlanResponse
from ..store import store

router = APIRouter(prefix="/api", tags=["analysis"])


def _require_configured(session: Any) -> None:
    if not session.configured:
        raise PayloadError(
            "The learning configuration is missing.",
            hint="Choose Supervised/Unsupervised (and the target) on the Import page first.",
        )


def _ensure_analysis(session: Any) -> dict[str, Any]:
    if session.analysis is None:
        session.analysis = analyze_dataset(
            session.df,
            target=session.target,
            learning_type=session.learning_type,
            infinite_counts=session.infinite_counts,
        )
    return session.analysis


def _apply_decisions_to_analysis(analysis: dict[str, Any], session: Any) -> dict[str, Any]:
    """Stamp the current decision onto every feature so the UI can restore it."""
    defaults = default_decisions(analysis)
    for feature in analysis["features"]:
        name = feature["name"]
        if feature["role"] == "target":
            feature["decision"] = {"action": "none", "status": "target", "params": {}}
            continue
        decision = session.decisions.get(name) or defaults.get(
            name, {"action": "none", "params": {}, "status": "recommended"}
        )
        feature["decision"] = {
            "action": decision["action"],
            "params": dict(decision.get("params", {})),
            "status": decision.get("status", "recommended"),
        }
    return analysis


def _plan_request_from_session(session: Any) -> PlanRequest:
    return PlanRequest(
        decisions=[
            DecisionIn(feature=name, action=decision["action"], params=decision.get("params", {}))
            for name, decision in session.decisions.items()
        ],
        drop_duplicates=bool(session.options.get("drop_duplicates", True)),
        drop_missing_target=bool(session.options.get("drop_missing_target", True)),
        balancing=session.options.get("balancing") or None,
    )


@router.get("/dataset/{dataset_id}/analysis")
def get_analysis(dataset_id: str) -> dict[str, Any]:
    """Tab 2 payload: anomalies, justifications and recommended actions."""
    session = store.get(dataset_id)
    _require_configured(session)
    with session.lock:
        analysis = _ensure_analysis(session)
        return _apply_decisions_to_analysis(analysis, session)


@router.get("/dataset/{dataset_id}/imbalance")
def get_imbalance(dataset_id: str) -> dict[str, Any]:
    """Detect an imbalanced classification target and describe SMOTE eligibility.

    Returns the per-class distribution (counts + percentages), the
    minority/majority ratio and a human-readable reason, so the UI can offer
    balancing *before* anything is executed.
    """
    session = store.get(dataset_id)
    _require_configured(session)
    with session.lock:
        return detect_imbalance(
            session.df,
            target=session.target,
            learning_type=session.learning_type,
            task=session.task,
            threshold=settings.imbalance_ratio_threshold,
        )


@router.post("/dataset/{dataset_id}/plan", response_model=PlanResponse)
def create_plan(dataset_id: str, body: PlanRequest) -> PlanResponse:
    """Validate the user's decisions and return the compiled pipeline plan."""
    session = store.get(dataset_id)
    _require_configured(session)
    with session.lock:
        analysis = _ensure_analysis(session)

        if getattr(body, "reset", False):
            session.decisions = {}

        incoming = {
            decision.feature: {"action": decision.action, "params": dict(decision.params)}
            for decision in body.decisions
        }
        session.decisions.update(incoming)
        session.options = {
            "drop_duplicates": body.drop_duplicates,
            "drop_missing_target": body.drop_missing_target,
            # Persisted so a reload restores the SMOTE configuration too.
            "balancing": body.balancing.model_dump() if body.balancing else None,
        }

        plan = plan_from_session(session, body)
        return PlanResponse(**plan)


@router.get("/dataset/{dataset_id}/preview")
def get_preview(
    dataset_id: str,
    rows: int | None = Query(default=None, ge=1, le=50, description="Preview row count"),
) -> dict[str, Any]:
    """Live before/after table produced by fitting on the training split only."""
    session = store.get(dataset_id)
    _require_configured(session)
    with session.lock:
        analysis = _ensure_analysis(session)
        request = _plan_request_from_session(session)
        plan = build_plan(
            session.df,
            analysis,
            dataset_id=session.dataset_id,
            target=session.target,
            learning_type=session.learning_type,
            decisions={
                decision.feature: {"action": decision.action, "params": dict(decision.params)}
                for decision in request.decisions
            },
            options={
                "drop_duplicates": request.drop_duplicates,
                "drop_missing_target": request.drop_missing_target,
            },
        )
        if rows:
            return build_preview(
                session.df,
                plan,
                target=session.target,
                learning_type=session.learning_type,
                rows=rows,
            )
        return build_preview(
            session.df, plan, target=session.target, learning_type=session.learning_type
        )
