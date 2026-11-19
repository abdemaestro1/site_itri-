"""Execution, download and report endpoints (Tab 3)."""

from __future__ import annotations

import io
import re
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Query
from fastapi.responses import Response

from ..core.balancing import detect_imbalance
from ..core.confusion import detect_confusion_eligibility
from ..core.executor import _applied_list, execute
from ..core.planner import plan_from_session
from ..core.reporting import build_report
from ..config import settings
from ..errors import NotFoundError, PayloadError
from ..schemas import ExecuteResponse, PlanRequest
from ..store import store

router = APIRouter(prefix="/api", tags=["execution"])

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _safe_filename(filename: str, suffix: str, extension: str) -> str:
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    stem = re.sub(r"[^\w\-.]+", "_", stem).strip("_") or "dataset"
    return f"{stem}{suffix}.{extension}"


def _plan_request_from_session(session: Any) -> PlanRequest:
    return PlanRequest(
        decisions=[
            {
                "feature": name,
                "action": decision["action"],
                "params": decision.get("params", {}),
            }
            for name, decision in session.decisions.items()
        ],
        drop_duplicates=bool(session.options.get("drop_duplicates", True)),
        drop_missing_target=bool(session.options.get("drop_missing_target", True)),
        balancing=session.options.get("balancing") or None,
    )


def _ensure_analysis(session: Any) -> dict[str, Any]:
    if session.analysis is None:
        from ..core.anomalies import analyze_dataset

        session.analysis = analyze_dataset(
            session.df,
            target=session.target,
            learning_type=session.learning_type,
            infinite_counts=session.infinite_counts,
        )
    return session.analysis


@router.post("/dataset/{dataset_id}/execute", response_model=ExecuteResponse)
def execute_pipeline(dataset_id: str, body: PlanRequest | None = None) -> ExecuteResponse:
    """Fit the pipeline on the training split only and materialise the clean data."""
    session = store.get(dataset_id)
    if not session.configured:
        raise PayloadError(
            "The learning configuration is missing.",
            hint="Choose Supervised/Unsupervised (and the target) on the Import page first.",
        )

    request = body or _plan_request_from_session(session)

    with session.lock:
        analysis = _ensure_analysis(session)
        if request.decisions:
            session.decisions.update(
                {
                    decision.feature: {
                        "action": decision.action,
                        "params": dict(decision.params),
                    }
                    for decision in request.decisions
                }
            )
        session.options = {
            "drop_duplicates": request.drop_duplicates,
            "drop_missing_target": request.drop_missing_target,
            # Persisted so a reload restores the SMOTE configuration too.
            "balancing": request.balancing.model_dump() if request.balancing else None,
        }

        balancing = request.balancing.model_dump() if request.balancing else None
        if balancing and balancing.get("enabled"):
            # Refuse early (422) when SMOTE cannot apply — e.g. regression
            # target, unsupervised setup or a single-class target.
            eligibility = detect_imbalance(
                session.df,
                target=session.target,
                learning_type=session.learning_type,
                task=session.task,
                threshold=settings.imbalance_ratio_threshold,
            )
            if not eligibility["eligible"]:
                raise PayloadError(
                    "SMOTE cannot be applied to this dataset.",
                    hint=eligibility["reason"],
                )

        plan = plan_from_session(session, request)
        result = execute(
            session.df,
            plan,
            target=session.target,
            learning_type=session.learning_type,
            task=session.task,
            balancing=balancing,
        )

        session.clean_df = result.clean_df
        session.execution = {
            "metrics": result.metrics,
            "split": result.split,
            "applied": result.applied,
            "warnings": result.warnings,
            "rows_in": result.rows_in,
            "rows_out": result.rows_out,
            "elapsed_ms": result.elapsed_ms,
            "columns_out": [str(column) for column in result.clean_df.columns],
            "executed_at": datetime.now(timezone.utc).isoformat(),
            "smote": result.smote,
            # Persisted so a reload restores the matrix (like `smote`).
            "confusion": result.confusion,
        }

        return ExecuteResponse(
            dataset_id=session.dataset_id,
            status="completed",
            rows_in=result.rows_in,
            rows_out=result.rows_out,
            columns_in=int(session.df.shape[1]),
            columns_out=int(result.clean_df.shape[1]),
            metrics=result.metrics,
            split=result.split,
            applied=result.applied,
            columns_out_names=[str(column) for column in result.clean_df.columns],
            warnings=result.warnings,
            elapsed_ms=result.elapsed_ms,
            smote=result.smote,
            confusion=result.confusion,
        )


@router.get("/dataset/{dataset_id}/confusion")
def get_confusion_matrix(dataset_id: str) -> dict[str, Any]:
    """Return the stored confusion matrix, or explain why there is none.

    * **422** — the setup cannot produce one (regression / unsupervised /
      a single class); ``hint`` carries the human-readable reason.
    * **404** — the setup is eligible but the pipeline has not been executed
      (or the last run could not evaluate the held-out split).
    """
    session = store.get(dataset_id)
    eligibility = detect_confusion_eligibility(
        session.df,
        target=session.target,
        learning_type=session.learning_type,
        task=session.task,
    )
    if not eligibility["eligible"]:
        raise PayloadError(
            "A confusion matrix is not available for this dataset.",
            hint=eligibility["reason"],
            details={"eligibility": eligibility},
        )

    execution = session.execution or {}
    confusion = execution.get("confusion")
    if confusion is None:
        reason = execution.get("metrics", {}).get("confusion_reason")
        raise NotFoundError(
            "The confusion matrix has not been computed yet.",
            hint=reason or "Run the pipeline on the Execution page, then retry.",
            details={"eligibility": eligibility},
        )

    return {
        "dataset_id": session.dataset_id,
        "eligibility": eligibility,
        "confusion": confusion,
    }


@router.get("/dataset/{dataset_id}/download")
def download_clean_dataset(
    dataset_id: str,
    format: Literal["csv", "xlsx"] = Query(default="csv"),
) -> Response:
    """Download the cleaned dataset (original row order preserved)."""
    session = store.get(dataset_id)
    if session.clean_df is None:
        raise PayloadError(
            "The pipeline has not been executed yet.",
            hint="Run the pipeline on the Execution page before downloading.",
        )

    frame = session.clean_df
    if format == "xlsx":
        buffer = io.BytesIO()
        frame.to_excel(buffer, index=False, engine="openpyxl")
        content = buffer.getvalue()
        media_type = XLSX_MEDIA_TYPE
        filename = _safe_filename(session.filename, "_clean", "xlsx")
    else:
        content = frame.to_csv(index=False).encode("utf-8-sig")
        media_type = "text/csv; charset=utf-8"
        filename = _safe_filename(session.filename, "_clean", "csv")

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/dataset/{dataset_id}/report")
def download_report(dataset_id: str) -> Response:
    """Generate the multi-sheet Excel report (stats + anomalies + transforms)."""
    session = store.get(dataset_id)
    if not session.configured:
        raise PayloadError(
            "The learning configuration is missing.",
            hint="Configure the dataset before generating a report.",
        )

    with session.lock:
        analysis = _ensure_analysis(session)
        if session.profile is None:
            from ..core.profiling import build_profile

            session.profile = build_profile(
                session.df,
                target=session.target,
                learning_type=session.learning_type,
            )

        if session.execution is not None:
            applied = session.execution["applied"]
            execution = {
                "metrics": session.execution["metrics"],
                "split": session.execution["split"],
                "smote": session.execution.get("smote"),
                "confusion": session.execution.get("confusion"),
                "confusion_reason": session.execution.get("metrics", {}).get("confusion_reason"),
            }
        else:
            # Still useful before execution: the report then documents the plan.
            plan = plan_from_session(session, _plan_request_from_session(session))
            applied = _applied_list(plan)
            execution = None

        content = build_report(
            filename=session.filename,
            profile=session.profile,
            analysis=analysis,
            applied=applied,
            execution=execution,
            clean_df=session.clean_df,
            learning_type=session.learning_type,
            target=session.target,
            task=session.task,
        )

    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={
            "Content-Disposition": (
                f'attachment; filename="{_safe_filename(session.filename, "_report", "xlsx")}"'
            )
        },
    )


@router.delete("/dataset/{dataset_id}")
def delete_dataset(dataset_id: str) -> dict[str, Any]:
    """Release the session and its data from server memory."""
    deleted = store.delete(dataset_id)
    if not deleted:
        raise PayloadError(
            "This dataset session no longer exists.",
            hint="It may have expired — upload the file again.",
            status_code=404,
            code="not_found",
        )
    return {"deleted": True, "dataset_id": dataset_id}
