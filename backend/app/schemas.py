"""Pydantic request/response contracts for the REST API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

LearningType = Literal["supervised", "unsupervised"]
ColumnKind = Literal["numeric", "categorical", "boolean", "datetime", "text", "identifier"]
Severity = Literal["high", "medium", "low"]


class _RequestModel(BaseModel):
    """Base class for every *request* body.

    * ``extra="forbid"`` — unknown fields are rejected instead of silently
      dropped, which blocks mass-assignment style surprises.
    * ``strict=True``    — no implicit type coercion (``"true"`` is not a bool,
      ``"42"`` is not an int), so malformed payloads fail with a clear 422.
    """

    model_config = ConfigDict(extra="forbid", strict=True)


# --------------------------------------------------------------------------- #
# Import & configuration
# --------------------------------------------------------------------------- #
class UploadResponse(BaseModel):
    dataset_id: str
    filename: str
    size_bytes: int
    rows: int
    columns: int
    memory_mb: float
    column_names: list[str]
    column_kinds: dict[str, ColumnKind]
    duplicate_rows: int
    total_missing: int
    missing_pct: float
    warnings: list[str] = Field(default_factory=list)


class ConfigureRequest(_RequestModel):
    learning_type: LearningType
    target: str | None = None

    @field_validator("target")
    @classmethod
    def _strip_target(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class ConfigureResponse(BaseModel):
    dataset_id: str
    learning_type: LearningType
    target: str | None
    feature_columns: list[str]
    target_kind: ColumnKind | None = None
    task: str | None = None  # classification | regression | None


# --------------------------------------------------------------------------- #
# Decisions / plan
# --------------------------------------------------------------------------- #
class DecisionIn(_RequestModel):
    feature: str
    action: str
    params: dict[str, Any] = Field(default_factory=dict)


class BalancingIn(_RequestModel):
    """SMOTE configuration carried by the plan/execute payload.

    ``sampling_strategy`` is the desired **minority / majority ratio** after
    resampling: ``1.0`` (or ``"auto"``) fully balances the classes, ``0.5``
    brings the minority class to half the majority's size. The integer/float
    union keeps strict-mode validation compatible with JSON numbers, which
    serialise ``1.0`` as ``1``.
    """

    enabled: bool = False
    sampling_strategy: int | float | Literal["auto"] = "auto"
    k_neighbors: int = Field(default=5, ge=1, le=50)

    @field_validator("sampling_strategy", mode="after")
    @classmethod
    def _normalise_ratio(cls, value: int | float | str) -> float | str:
        if value == "auto":
            return value
        ratio = float(value)
        if not 0 < ratio <= 1:
            raise ValueError("sampling_strategy must be greater than 0 and at most 1.")
        return ratio


class PlanRequest(_RequestModel):
    decisions: list[DecisionIn] = Field(default_factory=list)
    drop_duplicates: bool = True
    drop_missing_target: bool = True
    reset: bool = Field(
        default=False,
        description="Clear every previously stored decision before applying this plan.",
    )
    balancing: BalancingIn | None = Field(
        default=None,
        description="Optional SMOTE balancing — applied to the training split at execution time.",
    )


class PlanColumn(BaseModel):
    feature: str
    kind: ColumnKind
    action: str
    label: str
    steps: list[dict[str, Any]]
    status: Literal["recommended", "custom", "bypassed", "dropped", "target", "auto"]
    rationale: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class PlanResponse(BaseModel):
    dataset_id: str
    columns: list[PlanColumn]
    row_operations: dict[str, Any]
    dropped_columns: list[str]
    transformed_columns: list[str]
    warnings: list[str] = Field(default_factory=list)
    estimated_output_columns: int


# --------------------------------------------------------------------------- #
# Execution
# --------------------------------------------------------------------------- #
class ConfusionClassOut(BaseModel):
    """Per-class precision / recall / F1 / support (strict: no stray keys)."""

    model_config = ConfigDict(extra="forbid")

    label: str | int | float | bool
    precision: float
    recall: float
    f1: float
    support: int


class ConfusionBinaryOut(BaseModel):
    """tp / fp / fn / tn with the positive class stated explicitly."""

    model_config = ConfigDict(extra="forbid")

    positive_label: str | int | float | bool
    negative_label: str | int | float | bool
    tp: int
    fp: int
    fn: int
    tn: int


class ConfusionMatrixOut(BaseModel):
    """Confusion matrix payload (classification only — ``None`` elsewhere).

    ``matrix`` / ``normalized`` are square (rows = actual, columns =
    predicted) and always cover every known class, including classes absent
    from the evaluated split (their row/column is all zeros).
    """

    model_config = ConfigDict(extra="forbid")

    labels: list[str | int | float | bool]
    matrix: list[list[int]]
    normalized: list[list[float]]
    per_class: list[ConfusionClassOut]
    accuracy: float
    macro_f1: float
    weighted_f1: float
    total: int
    binary: ConfusionBinaryOut | None = None
    model: str
    scope: str
    train_rows: int
    synthetic_rows_in_eval: int


class ExecuteResponse(BaseModel):
    dataset_id: str
    status: Literal["completed"]
    rows_in: int
    rows_out: int
    columns_in: int
    columns_out: int
    metrics: dict[str, Any]
    split: dict[str, Any]
    applied: list[dict[str, Any]]
    columns_out_names: list[str]
    warnings: list[str] = Field(default_factory=list)
    elapsed_ms: int
    # SMOTE report (before/after class distribution) — None when not requested.
    smote: dict[str, Any] | None = None
    # Confusion matrix — None for regression / unsupervised / ineligible runs.
    confusion: ConfusionMatrixOut | None = None


class DatasetStateResponse(BaseModel):
    dataset_id: str
    filename: str
    rows: int
    columns: int
    memory_mb: float
    column_names: list[str]
    column_kinds: dict[str, ColumnKind]
    learning_type: LearningType | None = None
    target: str | None = None
    task: str | None = None
    configured: bool = False
    decisions: dict[str, dict[str, Any]] = Field(default_factory=dict)
    options: dict[str, Any] = Field(default_factory=dict)
    executed: bool = False
    execution: dict[str, Any] | None = None


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str
    pandas: str
    sklearn: str
