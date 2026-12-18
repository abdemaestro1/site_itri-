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


# --------------------------------------------------------------------------- #
# Feature selection (step 4 of the wizard)
# --------------------------------------------------------------------------- #
class FilterParams(_RequestModel):
    """Statistical filtering: metric + threshold / top-K keep-rule.

    ``threshold`` / ``top_k`` semantics depend on ``selection``:
    keep when ``score >= threshold`` (threshold) or keep the K best (topk).
    """

    metric: Literal["auto", "pearson", "chi2", "mutual_info"] = "auto"
    selection: Literal["threshold", "topk"] = "threshold"
    # int|float union + validator (the BalancingIn trick): strict mode would
    # reject a JSON `1` for a plain `float` field, and JavaScript serialises
    # the number 1.0 as `1`.
    threshold: int | float = 0.05
    top_k: int = Field(default=10, ge=1, le=1000, description="K for the top-K rule")

    @field_validator("threshold", mode="after")
    @classmethod
    def _unit_interval(cls, value: int | float) -> float:
        ratio = float(value)
        if not 0 <= ratio <= 1:
            raise ValueError("threshold must be between 0 and 1.")
        return ratio


class WrapperParams(_RequestModel):
    """Iterative subset search: strategy + evaluation metric + search budget.

    ``min_improvement`` is the plateau tolerance: the minimum validation-score
    gain required to *add* a feature (forward) / the maximum score loss
    tolerated when *removing* one (backward).
    """

    strategy: Literal["forward", "backward", "rfe"] = "forward"
    metric: Literal["accuracy", "f1", "f2", "r2", "rmse"] = "accuracy"
    estimator: Literal["random_forest", "linear"] = "random_forest"
    n_features: int = Field(
        default=10, ge=1, le=1000, description="Target K — stop / prune down to this many"
    )
    min_improvement: int | float = 0.001
    max_steps: int = Field(default=40, ge=1, le=200, description="Hard cap on search steps")

    @field_validator("min_improvement", mode="after")
    @classmethod
    def _non_negative(cls, value: int | float) -> float:
        tolerance = float(value)
        if tolerance < 0:
            raise ValueError("min_improvement must be >= 0.")
        return tolerance


class EmbeddedParams(_RequestModel):
    """Model-integrated ranking: one fit, keep by importance threshold / top-K."""

    estimator: Literal["random_forest", "lasso", "ridge"] = "random_forest"
    selection: Literal["threshold", "topk"] = "threshold"
    threshold: int | float = 0.02
    top_k: int = Field(default=10, ge=1, le=1000, description="K for the top-K rule")

    @field_validator("threshold", mode="after")
    @classmethod
    def _unit_interval(cls, value: int | float) -> float:
        ratio = float(value)
        if not 0 <= ratio <= 1:
            raise ValueError("threshold must be between 0 and 1.")
        return ratio


class FeatureSelectionRequest(_RequestModel):
    """Run one feature-selection method (step 2 → step 3 of the wizard).

    The parameter block that matches ``method`` is optional — when omitted the
    server-side defaults of that block are used, so a minimal body is just
    ``{"target": "y", "method": "filter"}``.
    """

    target: str = Field(min_length=1, description="Target variable Y")
    task: Literal["classification", "regression", "auto"] = "auto"
    method: Literal["filter", "wrapper", "embedded"]
    filter: FilterParams | None = None
    wrapper: WrapperParams | None = None
    embedded: EmbeddedParams | None = None

    @field_validator("target", mode="after")
    @classmethod
    def _strip_target(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("target is required.")
        return stripped


class ApplySelectionRequest(_RequestModel):
    """Persist the keep-list produced by the last run (step 4 of the wizard).

    The target column is exported automatically and must not be listed here.
    """

    features: list[str] = Field(min_length=1, description="Feature columns to keep")

    @field_validator("features", mode="after")
    @classmethod
    def _clean_features(cls, values: list[str]) -> list[str]:
        seen: set[str] = set()
        cleaned: list[str] = []
        for raw in values:
            name = raw.strip()
            if not name or name in seen:
                continue
            seen.add(name)
            cleaned.append(name)
        if not cleaned:
            raise ValueError("features must contain at least one column name.")
        return cleaned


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
    # Last feature-selection run + the applied keep-list (step 4) — restored
    # after a page reload exactly like `execution`.
    feature_selection: dict[str, Any] | None = None
    selected_features: list[str] | None = None


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str
    pandas: str
    sklearn: str
