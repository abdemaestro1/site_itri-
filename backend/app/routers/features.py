"""Feature-selection endpoints (step 4 of the wizard).

* ``GET  /api/dataset/{id}/feature-selection/meta``     column inventory + target preview
* ``POST /api/dataset/{id}/feature-selection/run``      run filter / wrapper / embedded
* ``POST /api/dataset/{id}/feature-selection/apply``    persist the keep-list
* ``GET  /api/dataset/{id}/feature-selection/download`` export the pruned table (CSV/XLSX)

Like the rest of the API this router is stateless: everything it needs lives
on the ``DatasetSession``, so a browser reload restores the last run and the
applied selection exactly (see ``DatasetStateResponse``).
"""

from __future__ import annotations

import io
import re
from datetime import datetime, timezone
from typing import Any, Literal

import pandas as pd
from fastapi import APIRouter, Query
from fastapi.responses import Response

from ..core.executor import _json_value
from ..core.feature_selection import resolve_task, run_feature_selection as _run_selection
from ..core.kinds import detect_kind, detect_kinds
from ..errors import DataError, PayloadError
from ..schemas import (
    ApplySelectionRequest,
    EmbeddedParams,
    FeatureSelectionRequest,
    FilterParams,
    WrapperParams,
)
from ..store import store

router = APIRouter(prefix="/api", tags=["feature-selection"])

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# Parameter block that belongs to each method — used to fill in server-side
# defaults when the request body omits it.
_PARAM_BLOCKS: dict[str, type[FilterParams] | type[WrapperParams] | type[EmbeddedParams]] = {
    "filter": FilterParams,
    "wrapper": WrapperParams,
    "embedded": EmbeddedParams,
}


def _safe_filename(filename: str, suffix: str, extension: str) -> str:
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    stem = re.sub(r"[^\w\-.]+", "_", stem).strip("_") or "dataset"
    return f"{stem}{suffix}.{extension}"


# --------------------------------------------------------------------------- #
# Meta — everything step 1 of the wizard needs to render
# --------------------------------------------------------------------------- #
@router.get("/dataset/{dataset_id}/feature-selection/meta")
def feature_selection_meta(
    dataset_id: str,
    target: str | None = Query(default=None, description="Target column to preview"),
) -> dict[str, Any]:
    """Column inventory (name + kind) and a rich preview of the chosen target.

    The preview drives the "suggested task" badge plus the class distribution
    (classification) or the numeric summary (regression) next to the dropdown,
    so the user can sanity-check Y *before* running a single model.
    """
    session = store.get(dataset_id)
    with session.lock:
        frame = session.df
        kinds = detect_kinds(frame)
        columns = [
            {"name": str(column), "kind": kinds[str(column)]} for column in frame.columns
        ]

        preview: dict[str, Any] | None = None
        if target:
            if target not in frame.columns:
                raise DataError(
                    f"Column `{target}` does not exist in this dataset.",
                    hint="Pick a column from the dropdown.",
                )
            series = frame[target]
            kind = kinds[target]
            suggested = resolve_task(series, kind)
            non_null = series.dropna()

            preview = {
                "target": target,
                "kind": kind,
                "rows": int(len(series)),
                "missing": int(series.isna().sum()),
                "nunique": int(series.nunique(dropna=True)),
                "suggested_task": suggested,
                "classes": None,
                "stats": None,
            }

            if suggested == "classification":
                counts = non_null.value_counts()
                total = int(counts.sum()) or 1
                preview["classes"] = [
                    {
                        "label": _json_value(label),
                        "count": int(count),
                        "pct": round(count / total * 100, 2),
                    }
                    # Top 10 classes are enough for a preview; the rest are
                    # summarised by the "nunique" figure above.
                    for label, count in counts.head(10).items()
                ]
            else:
                numeric = pd.to_numeric(non_null, errors="coerce").dropna()
                if not numeric.empty:
                    preview["stats"] = {
                        "min": _json_value(float(numeric.min())),
                        "max": _json_value(float(numeric.max())),
                        "mean": _json_value(float(numeric.mean())),
                        "median": _json_value(float(numeric.median())),
                        "std": _json_value(float(numeric.std(ddof=0))),
                    }

        return {
            "dataset_id": session.dataset_id,
            "columns": columns,
            "target": preview,
            # Pre-selects the wizard with whatever the Import step configured.
            "defaults": {"target": session.target, "task": session.task},
        }


# --------------------------------------------------------------------------- #
# Run — dispatch to filter / wrapper / embedded
# --------------------------------------------------------------------------- #
@router.post("/dataset/{dataset_id}/feature-selection/run")
def run_selection(dataset_id: str, body: FeatureSelectionRequest) -> dict[str, Any]:
    """Score every candidate feature against Y with the chosen method.

    The response is persisted on the session (``feature_selection``) so a
    reload restores step 3, and any previously applied keep-list is cleared —
    it no longer describes the data on screen.
    """
    session = store.get(dataset_id)

    if body.target not in session.df.columns:
        raise DataError(
            f"Column `{body.target}` does not exist in this dataset.",
            hint="Choose the target on step 1 of the wizard.",
        )

    # Resolve the task: "auto" applies the exact same rule as the Import page.
    task = body.task
    if task == "auto":
        target_series = session.df[body.target]
        task = resolve_task(target_series, detect_kind(target_series, body.target))

    # The method's parameter block — server-side defaults when omitted.
    request_block = {
        "filter": body.filter,
        "wrapper": body.wrapper,
        "embedded": body.embedded,
    }[body.method]
    params_model = request_block if request_block is not None else _PARAM_BLOCKS[body.method]()

    with session.lock:
        result = _run_selection(
            session.df,
            target=body.target,
            task=task,
            method=body.method,
            params=params_model.model_dump(),
        )
        result.update(
            {
                "dataset_id": session.dataset_id,
                "filename": session.filename,
                # Resolved task (never "auto") so the UI can label the charts.
                "task": task,
                "params": params_model.model_dump(),
                "ran_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        session.feature_selection = result
        session.selected_features = None
        return result


# --------------------------------------------------------------------------- #
# Apply — persist the keep-list produced by the last run
# --------------------------------------------------------------------------- #
@router.post("/dataset/{dataset_id}/feature-selection/apply")
def apply_selection(dataset_id: str, body: ApplySelectionRequest) -> dict[str, Any]:
    """Store the columns to keep; the download endpoint then prunes to them.

    The target is exported automatically and is rejected if listed explicitly.
    Column order follows the original dataframe, not the ranking.
    """
    session = store.get(dataset_id)
    selection = session.feature_selection
    if selection is None:
        raise PayloadError(
            "No feature-selection result to apply yet.",
            hint="Run a method on steps 2–3 of the wizard first.",
        )

    target = selection.get("target")
    requested = [name for name in body.features if name != target]
    unknown = [name for name in requested if name not in session.df.columns]
    if unknown:
        raise DataError(
            "Unknown column(s): " + ", ".join(unknown),
            hint="Re-run the selection — the dataset may have changed since.",
        )
    if not requested:
        raise PayloadError(
            "The selection keeps no feature column.",
            hint="Keep at least one feature besides the target (the target is exported automatically).",
        )

    with session.lock:
        keep = set(requested)
        ordered = [str(column) for column in session.df.columns if column in keep]
        dropped = [
            str(column)
            for column in session.df.columns
            if column not in keep and str(column) != target
        ]
        session.selected_features = ordered
        return {
            "dataset_id": session.dataset_id,
            "target": target,
            "selected_features": ordered,
            "dropped_features": dropped,
            "rows": int(session.df.shape[0]),
            "columns_out": len(ordered) + (1 if target in session.df.columns else 0),
            "applied_at": datetime.now(timezone.utc).isoformat(),
        }


# --------------------------------------------------------------------------- #
# Download — the pruned dataset as CSV / XLSX
# --------------------------------------------------------------------------- #
@router.get("/dataset/{dataset_id}/feature-selection/download")
def download_selected_dataset(
    dataset_id: str,
    format: Literal["csv", "xlsx"] = Query(default="csv"),
) -> Response:
    """Export the applied keep-list + target column (original row order)."""
    session = store.get(dataset_id)
    selection = session.feature_selection or {}
    if not session.selected_features:
        raise PayloadError(
            "No selection has been applied yet.",
            hint='Click "Apply selection" on the Export step of the wizard first.',
        )

    target = selection.get("target")
    keep = set(session.selected_features)
    columns = [
        str(column)
        for column in session.df.columns
        if str(column) in keep or str(column) == target
    ]
    frame = session.df[columns]

    if format == "xlsx":
        buffer = io.BytesIO()
        frame.to_excel(buffer, index=False, engine="openpyxl")
        content = buffer.getvalue()
        media_type = XLSX_MEDIA_TYPE
        filename = _safe_filename(session.filename, "_selected", "xlsx")
    else:
        # UTF-8 *with BOM* — same convention as the clean-dataset download, so
        # Excel opens accented characters correctly.
        content = frame.to_csv(index=False).encode("utf-8-sig")
        media_type = "text/csv; charset=utf-8"
        filename = _safe_filename(session.filename, "_selected", "csv")

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
