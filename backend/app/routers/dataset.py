"""Import, configuration and EDA endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, UploadFile

from ..config import settings
from ..core.kinds import detect_kinds, maybe_parse_datetimes
from ..core.loading import read_table
from ..core.profiling import build_profile
from ..errors import DataError, PayloadError
from ..schemas import (
    ConfigureRequest,
    ConfigureResponse,
    DatasetStateResponse,
    UploadResponse,
)
from ..store import store

router = APIRouter(prefix="/api", tags=["dataset"])


def _session_state(session: Any) -> DatasetStateResponse:
    execution = session.execution
    return DatasetStateResponse(
        dataset_id=session.dataset_id,
        filename=session.filename,
        rows=int(session.df.shape[0]),
        columns=int(session.df.shape[1]),
        memory_mb=round(float(session.df.memory_usage(deep=True).sum()) / 1048576, 3),
        column_names=[str(column) for column in session.df.columns],
        column_kinds=detect_kinds(session.df),
        learning_type=session.learning_type,
        target=session.target,
        task=session.task,
        configured=session.configured,
        decisions=session.decisions,
        options=session.options,
        executed=session.clean_df is not None,
        execution=execution,
        # Feature selection (step 4) — restored after a reload like `execution`.
        feature_selection=session.feature_selection,
        selected_features=session.selected_features,
    )


@router.post("/dataset/upload", response_model=UploadResponse, status_code=201)
async def upload_dataset(file: UploadFile = File(...)) -> UploadResponse:
    """Accept a CSV/Excel file, validate it and open a dataset session."""
    if file is None or not file.filename:
        raise PayloadError(
            "No file was uploaded.",
            hint="Drag a `.csv` or `.xlsx` file onto the dropzone.",
        )

    payload = await file.read()
    if len(payload) > settings.max_upload_bytes:
        raise PayloadError(
            f"The file exceeds the {settings.max_upload_mb} MB upload limit.",
            hint="Split the dataset before uploading.",
            status_code=413,
            code="file_too_large",
        )

    frame, warnings = read_table(payload, file.filename)
    infinite_counts = dict(frame.attrs.get("infinite_counts", {}))

    frame, datetime_warnings = maybe_parse_datetimes(frame)
    warnings.extend(datetime_warnings)

    session = store.create(
        filename=file.filename,
        df=frame,
        size_bytes=len(payload),
        warnings=warnings,
    )
    session.infinite_counts = infinite_counts

    kinds = detect_kinds(frame)
    total_cells = int(frame.shape[0] * frame.shape[1])
    missing_cells = int(frame.isna().sum().sum())

    return UploadResponse(
        dataset_id=session.dataset_id,
        filename=session.filename,
        size_bytes=len(payload),
        rows=int(frame.shape[0]),
        columns=int(frame.shape[1]),
        memory_mb=round(float(frame.memory_usage(deep=True).sum()) / 1048576, 3),
        column_names=[str(column) for column in frame.columns],
        column_kinds=kinds,
        duplicate_rows=int(frame.duplicated().sum()),
        total_missing=missing_cells,
        missing_pct=round(missing_cells / total_cells * 100, 3) if total_cells else 0.0,
        warnings=warnings,
    )


@router.post("/dataset/{dataset_id}/configure", response_model=ConfigureResponse)
def configure_dataset(dataset_id: str, body: ConfigureRequest) -> ConfigureResponse:
    """Set the learning type and (for supervised learning) the target column."""
    session = store.get(dataset_id)

    if body.learning_type == "supervised":
        if not body.target:
            raise PayloadError(
                "A target variable is required for supervised learning.",
                hint="Pick the column the model should predict.",
            )
        if body.target not in session.df.columns:
            raise DataError(
                f"Column `{body.target}` does not exist in this dataset.",
                hint="Available columns: "
                + ", ".join(str(column) for column in session.df.columns[:12])
                + ("…" if session.df.shape[1] > 12 else ""),
            )
        target = body.target
    else:
        target = None

    with session.lock:
        target_changed = target != session.target
        session.learning_type = body.learning_type
        session.target = target
        session.task = None

        if target:
            target_series = session.df[target]
            kinds = detect_kinds(session.df)
            target_kind = kinds.get(str(target))
            n_unique = int(target_series.nunique(dropna=True))
            if target_kind == "numeric" and n_unique > 20:
                session.task = "regression"
            else:
                session.task = "classification"

        if target_changed:
            # Everything derived from the configuration must be recomputed.
            session.profile = None
            session.analysis = None
            session.decisions = {}
            session.clean_df = None
            session.execution = None
            # Feature selection scores features against the target — a new
            # target invalidates both the last run and the applied keep-list.
            session.feature_selection = None
            session.selected_features = None

    return ConfigureResponse(
        dataset_id=session.dataset_id,
        learning_type=session.learning_type,
        target=session.target,
        feature_columns=session.feature_columns,
        target_kind=detect_kinds(session.df).get(str(session.target)) if session.target else None,
        task=session.task,
    )


@router.get("/dataset/{dataset_id}", response_model=DatasetStateResponse)
def get_dataset_state(dataset_id: str) -> DatasetStateResponse:
    """Full session state — used to restore the UI after a page reload."""
    return _session_state(store.get(dataset_id))


@router.get("/dataset/{dataset_id}/profile")
def get_profile(dataset_id: str) -> dict[str, Any]:
    """Tab 1 payload: feature grid, statistics, heatmap, correlations, charts."""
    session = store.get(dataset_id)
    with session.lock:
        if session.profile is None:
            session.profile = build_profile(
                session.df,
                target=session.target,
                learning_type=session.learning_type,
            )
        return session.profile
