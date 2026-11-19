"""Leakage-safe pipeline execution.

Design
------
1. **Row preparation** — rows without a target value and exact duplicates are
   removed *before* anything else, so they can never straddle the split.
2. **Split** — an 80/20 (stratified when possible) split is drawn once. Every
   transformer is fitted **on the training rows only**; the test rows only ever
   see `transform()`.
3. **Fit / transform** — each feature owns an independent scikit-learn
   `Pipeline`. The outputs are re-assembled column-by-column with pandas so
   dtypes stay correct (a plain `numpy.hstack` would upcast every column to
   `object` as soon as one branch holds strings).
4. **Row-level rules** (outlier removal) use fences computed from the training
   split as well.
5. **Balancing (optional)** — when SMOTE is enabled, synthetic minority rows
   are interpolated **from the training split only** and appended at the end of
   the export, flagged by an ``is_synthetic`` column so consumers can audit (or
   drop) them before any downstream evaluation.
6. **Confusion matrix (classification only)** — a default classifier is fitted
   on the training rows (plus the SMOTE synthetic tail) and scored **only** on
   the held-out test rows. The evaluation frame is captured *before* SMOTE, so
   a synthetic row can never enter the matrix.

The final dataset is re-ordered by its original row position, so the exported
file keeps the user's row order while every statistic came from the train fit.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from datetime import datetime, date
from typing import Any

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import MinMaxScaler, OneHotEncoder, RobustScaler, StandardScaler

from ..config import Settings, settings as default_settings
from ..errors import ProcessingError
from .balancing import apply_smote
from .confusion import detect_confusion_eligibility, fit_and_evaluate
from .kinds import KIND_NUMERIC


# --------------------------------------------------------------------------- #
# Low-level helpers
# --------------------------------------------------------------------------- #
def _series(X: Any) -> pd.Series:
    """Accept a DataFrame, Series or ndarray and return a single Series."""
    if isinstance(X, pd.Series):
        return X
    if isinstance(X, pd.DataFrame):
        return X.iloc[:, 0]
    array = np.asarray(X)
    if array.ndim == 2:
        return pd.Series(array[:, 0])
    return pd.Series(array)


def _feature_name(X: Any, fallback: str) -> str:
    if isinstance(X, pd.DataFrame) and len(X.columns):
        return str(X.columns[0])
    if isinstance(X, pd.Series) and X.name is not None:
        return str(X.name)
    return fallback


def _json_value(value: Any) -> Any:
    """Convert any pandas/numpy scalar into a JSON-safe Python value."""
    if value is None:
        return None
    if isinstance(value, (float, np.floating)):
        value = float(value)
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    try:
        if pd.isna(value):  # NaN / NaT / NA
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (pd.Timestamp, datetime, date, np.datetime64)):
        return pd.Timestamp(value).isoformat()
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.ndarray):
        return [_json_value(item) for item in value.tolist()]
    if isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, (np.floating,)):
        return float(value)
    return str(value)


def _iqr_fences(values: pd.Series, factor: float) -> tuple[float | None, float | None]:
    clean = pd.to_numeric(values, errors="coerce").dropna()
    if clean.size < 4:
        return None, None
    q1 = float(clean.quantile(0.25))
    q3 = float(clean.quantile(0.75))
    iqr = q3 - q1
    if iqr <= 0:
        return None, None
    return q1 - factor * iqr, q3 + factor * iqr


def _count_outliers(frame: pd.DataFrame) -> int:
    """Count values outside 1.5×IQR fences across every numeric column."""
    total = 0
    numeric = frame.select_dtypes(include=[np.number])
    for column in numeric.columns:
        series = numeric[column].dropna().astype("float64")
        if series.size < 4:
            continue
        q1 = float(series.quantile(0.25))
        q3 = float(series.quantile(0.75))
        iqr = q3 - q1
        if iqr <= 0:
            continue
        total += int(((series < q1 - 1.5 * iqr) | (series > q3 + 1.5 * iqr)).sum())
    return total


# --------------------------------------------------------------------------- #
# Custom transformers (all fitted on the training split only)
# --------------------------------------------------------------------------- #
class MissingFiller(BaseEstimator, TransformerMixin):
    """NaN imputation that works on numeric, string and datetime columns."""

    def __init__(self, strategy: str = "median", fill_value: Any = None) -> None:
        self.strategy = strategy
        self.fill_value = fill_value

    def fit(self, X: Any, y: Any = None) -> "MissingFiller":
        series = _series(X)
        self.name_ = _feature_name(X, "value")
        non_null = series.dropna()

        if self.strategy == "constant":
            value = self.fill_value
        elif self.strategy == "mean":
            value = float(non_null.mean()) if not non_null.empty else 0.0
            if value is None or (isinstance(value, float) and math.isnan(value)):
                value = 0.0
        elif self.strategy == "median":
            value = float(non_null.median()) if not non_null.empty else 0.0
            if value is None or (isinstance(value, float) and math.isnan(value)):
                value = 0.0
        else:  # most_frequent
            modes = non_null.mode()
            value = modes.iloc[0] if not modes.empty else self.fill_value
            if value is None:
                value = 0 if pd.api.types.is_numeric_dtype(series) else "Missing"

        self.n_missing_ = int(series.isna().sum())
        self.n_fit_ = int(series.size)
        # Numeric columns always emit float64 so downstream scaling is safe.
        if pd.api.types.is_bool_dtype(series):
            self.output_dtype_ = "bool"
            if isinstance(value, (bool, np.bool_)):
                self.fill_value_ = bool(value)
            else:
                modes = non_null.mode()
                self.fill_value_ = bool(modes.iloc[0]) if not modes.empty else False
            return self

        self.output_dtype_ = (
            "float"
            if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)
            else "object"
        )
        if self.output_dtype_ == "float":
            try:
                self.fill_value_ = float(value) if value is not None and not pd.isna(value) else 0.0
            except (TypeError, ValueError):
                # A non-numeric constant on a numeric column: fall back to the median.
                median = non_null.median() if not non_null.empty else 0.0
                self.fill_value_ = float(median) if pd.notna(median) else 0.0
        else:
            self.fill_value_ = value
        return self

    def transform(self, X: Any) -> np.ndarray:
        series = _series(X)
        filled = series.fillna(self.fill_value_)
        if self.output_dtype_ == "float":
            values = pd.to_numeric(filled, errors="coerce").to_numpy(dtype="float64")
        elif self.output_dtype_ == "bool":
            try:
                values = filled.to_numpy(dtype=bool)
            except (TypeError, ValueError):
                values = filled.astype(object).to_numpy()
        else:
            values = filled.astype(object).to_numpy()
        return values.reshape(-1, 1)

    def get_feature_names_out(self, input_features: Any = None) -> np.ndarray:
        if input_features is not None and len(list(input_features)):
            return np.asarray([str(list(input_features)[0])], dtype=object)
        return np.asarray([self.name_], dtype=object)


class RareGrouper(BaseEstimator, TransformerMixin):
    """Merge categories whose training frequency is below ``min_frequency``."""

    def __init__(self, min_frequency: float = 0.01, other_label: str = "Other") -> None:
        self.min_frequency = min_frequency
        self.other_label = other_label

    def fit(self, X: Any, y: Any = None) -> "RareGrouper":
        series = _series(X)
        self.name_ = _feature_name(X, "value")
        observed = series.dropna()
        if observed.empty:
            self.rare_categories_: list[Any] = []
        else:
            frequencies = observed.astype(str).value_counts(normalize=True)
            rare_keys = set(frequencies[frequencies < self.min_frequency].index)
            self.rare_categories_ = [
                value for value in observed.unique() if str(value) in rare_keys
            ]
        self.n_merged_ = len(self.rare_categories_)
        return self

    def transform(self, X: Any) -> np.ndarray:
        series = _series(X).copy()
        if self.rare_categories_:
            series = series.where(~series.isin(self.rare_categories_), self.other_label)
        return series.astype(object).to_numpy().reshape(-1, 1)

    def get_feature_names_out(self, input_features: Any = None) -> np.ndarray:
        if input_features is not None and len(list(input_features)):
            return np.asarray([str(list(input_features)[0])], dtype=object)
        return np.asarray([self.name_], dtype=object)


class FrequencyEncoder(BaseEstimator, TransformerMixin):
    """Replace each category by its training-set relative frequency."""

    def __init__(self) -> None:
        pass

    def fit(self, X: Any, y: Any = None) -> "FrequencyEncoder":
        series = _series(X)
        self.name_ = _feature_name(X, "value")
        observed = series.dropna()
        if observed.empty:
            self.mapping_: dict[Any, float] = {}
            self.fallback_ = 0.0
        else:
            self.mapping_ = observed.astype(str).value_counts(normalize=True).to_dict()
            self.fallback_ = 0.0
        return self

    def transform(self, X: Any) -> np.ndarray:
        series = _series(X)
        mapped = series.astype(str).map(self.mapping_).fillna(self.fallback_)
        return pd.to_numeric(mapped, errors="coerce").to_numpy(dtype="float64").reshape(-1, 1)

    def get_feature_names_out(self, input_features: Any = None) -> np.ndarray:
        if input_features is not None and len(list(input_features)):
            return np.asarray([str(list(input_features)[0])], dtype=object)
        return np.asarray([self.name_], dtype=object)


class OrdinalEncoderStep(BaseEstimator, TransformerMixin):
    """Map categories to integer codes ordered by training frequency."""

    def __init__(self) -> None:
        pass

    def fit(self, X: Any, y: Any = None) -> "OrdinalEncoderStep":
        series = _series(X)
        self.name_ = _feature_name(X, "value")
        observed = series.dropna()
        counts = observed.astype(str).value_counts()
        self.mapping_ = {str(value): index for index, value in enumerate(counts.index)}
        self.unknown_code_ = -1.0
        return self

    def transform(self, X: Any) -> np.ndarray:
        series = _series(X)
        mapped = series.astype(str).map(self.mapping_).fillna(self.unknown_code_)
        return pd.to_numeric(mapped, errors="coerce").to_numpy(dtype="float64").reshape(-1, 1)

    def get_feature_names_out(self, input_features: Any = None) -> np.ndarray:
        if input_features is not None and len(list(input_features)):
            return np.asarray([str(list(input_features)[0])], dtype=object)
        return np.asarray([self.name_], dtype=object)


class OutlierClipper(BaseEstimator, TransformerMixin):
    """Winsorise numeric values at ``factor × IQR`` fences fitted on train."""

    def __init__(self, factor: float = 1.5) -> None:
        self.factor = factor

    def fit(self, X: Any, y: Any = None) -> "OutlierClipper":
        series = _series(X)
        self.name_ = _feature_name(X, "value")
        clean = pd.to_numeric(series, errors="coerce").dropna()
        if clean.size >= 4:
            q1 = float(clean.quantile(0.25))
            q3 = float(clean.quantile(0.75))
            iqr = q3 - q1
            if iqr > 0:
                self.low_ = q1 - float(self.factor) * iqr
                self.high_ = q3 + float(self.factor) * iqr
            else:
                self.low_ = self.high_ = None
        else:
            self.low_ = self.high_ = None
        self.n_clipped_ = 0
        return self

    def transform(self, X: Any) -> np.ndarray:
        series = pd.to_numeric(_series(X), errors="coerce")
        if self.low_ is not None and self.high_ is not None:
            clipped = series.clip(lower=self.low_, upper=self.high_)
            self.n_clipped_ = int((series.notna() & (clipped != series)).sum())
            values = clipped.to_numpy(dtype="float64")
        else:
            values = series.to_numpy(dtype="float64")
        return values.reshape(-1, 1)

    def get_feature_names_out(self, input_features: Any = None) -> np.ndarray:
        if input_features is not None and len(list(input_features)):
            return np.asarray([str(list(input_features)[0])], dtype=object)
        return np.asarray([self.name_], dtype=object)


class Log1pTransformer(BaseEstimator, TransformerMixin):
    """``log1p(x + offset)`` where the offset keeps every value ≥ 0."""

    def __init__(self, offset: Any = "auto") -> None:
        self.offset = offset

    def fit(self, X: Any, y: Any = None) -> "Log1pTransformer":
        series = _series(X)
        self.name_ = _feature_name(X, "value")
        clean = pd.to_numeric(series, errors="coerce").dropna()
        if self.offset == "auto" and not clean.empty:
            minimum = float(clean.min())
            self.offset_ = max(0.0, -minimum) if minimum < 0 else 0.0
        else:
            try:
                self.offset_ = float(self.offset)
            except (TypeError, ValueError):
                self.offset_ = 0.0
        return self

    def transform(self, X: Any) -> np.ndarray:
        series = pd.to_numeric(_series(X), errors="coerce")
        shifted = series.to_numpy(dtype="float64") + self.offset_
        values = np.log1p(np.clip(shifted, 0.0, None))
        return values.reshape(-1, 1)

    def get_feature_names_out(self, input_features: Any = None) -> np.ndarray:
        if input_features is not None and len(list(input_features)):
            return np.asarray([str(list(input_features)[0])], dtype=object)
        return np.asarray([self.name_], dtype=object)


class QuantileBinner(BaseEstimator, TransformerMixin):
    """Bucket a numeric feature into quantile (or uniform) bins."""

    def __init__(self, n_bins: int = 5, strategy: str = "quantile") -> None:
        self.n_bins = n_bins
        self.strategy = strategy

    def fit(self, X: Any, y: Any = None) -> "QuantileBinner":
        series = _series(X)
        self.name_ = _feature_name(X, "value")
        clean = pd.to_numeric(series, errors="coerce").dropna()
        n_bins = max(2, int(self.n_bins))
        if clean.empty:
            self.edges_ = np.asarray([0.0, 1.0])
        elif self.strategy == "uniform":
            minimum, maximum = float(clean.min()), float(clean.max())
            if minimum == maximum:
                self.edges_ = np.asarray([minimum - 0.5, maximum + 0.5])
            else:
                self.edges_ = np.linspace(minimum, maximum, n_bins + 1)
        else:
            quantiles = np.linspace(0, 1, n_bins + 1)
            edges = np.unique(np.quantile(clean.to_numpy(dtype="float64"), quantiles))
            if edges.size < 2:
                value = float(clean.iloc[0])
                edges = np.asarray([value - 0.5, value + 0.5])
            self.edges_ = edges
        self.n_bins_actual_ = int(self.edges_.size - 1)
        self.output_names_ = [f"{self.name_}_bin"]
        return self

    def transform(self, X: Any) -> np.ndarray:
        series = pd.to_numeric(_series(X), errors="coerce").to_numpy(dtype="float64")
        inner = self.edges_[1:-1]
        if inner.size == 0:
            indices = np.zeros(series.shape[0], dtype="float64")
        else:
            indices = np.searchsorted(inner, series, side="right").astype("float64")
        indices = np.clip(indices, 0, self.n_bins_actual_)
        indices[np.isnan(series)] = np.nan
        return indices.reshape(-1, 1)

    def get_feature_names_out(self, input_features: Any = None) -> np.ndarray:
        return np.asarray(self.output_names_, dtype=object)


class DateTimeExpander(BaseEstimator, TransformerMixin):
    """Decompose a timestamp into strictly numeric components."""

    COMPONENTS = (
        "year",
        "month",
        "day",
        "dayofweek",
        "hour",
        "quarter",
        "is_weekend",
        "day_of_year",
    )

    def __init__(self, components: Any = None) -> None:
        self.components = components

    def fit(self, X: Any, y: Any = None) -> "DateTimeExpander":
        series = _series(X)
        self.name_ = _feature_name(X, "value")
        requested = list(self.components or ["year", "month", "day", "dayofweek"])
        self.components_ = [part for part in requested if part in self.COMPONENTS] or [
            "year",
            "month",
            "day",
            "dayofweek",
        ]
        self.output_names_ = [f"{self.name_}_{part}" for part in self.components_]
        return self

    def transform(self, X: Any) -> np.ndarray:
        series = pd.to_datetime(_series(X), errors="coerce")
        columns: list[np.ndarray] = []
        for part in self.components_:
            if part == "year":
                values = series.dt.year
            elif part == "month":
                values = series.dt.month
            elif part == "day":
                values = series.dt.day
            elif part == "dayofweek":
                values = series.dt.dayofweek
            elif part == "hour":
                values = series.dt.hour
            elif part == "quarter":
                values = series.dt.quarter
            elif part == "is_weekend":
                values = (series.dt.dayofweek >= 5).astype("float64")
            else:  # day_of_year
                values = series.dt.dayofyear
            columns.append(pd.to_numeric(values, errors="coerce").to_numpy(dtype="float64"))
        if not columns:
            return np.empty((series.shape[0], 0), dtype="float64")
        return np.column_stack(columns).astype("float64")

    def get_feature_names_out(self, input_features: Any = None) -> np.ndarray:
        if input_features is not None and len(list(input_features)):
            base = str(list(input_features)[0])
            return np.asarray([f"{base}_{part}" for part in self.components_], dtype=object)
        return np.asarray(self.output_names_, dtype=object)


# --------------------------------------------------------------------------- #
# Pipeline assembly
# --------------------------------------------------------------------------- #
def _make_transformer(step: dict[str, Any], feature: str) -> Any:
    name = step["step"]
    params = dict(step.get("params") or {})

    if name == "impute":
        return MissingFiller(
            strategy=str(params.get("strategy", "median")),
            fill_value=params.get("fill_value"),
        )
    if name == "rare_group":
        try:
            threshold = float(params.get("min_frequency", 0.01))
        except (TypeError, ValueError):
            threshold = 0.01
        return RareGrouper(min_frequency=threshold)
    if name == "onehot":
        return OneHotEncoder(
            sparse_output=False,
            handle_unknown="ignore",
            dtype="float64",
        )
    if name == "ordinal":
        return OrdinalEncoderStep()
    if name == "frequency":
        return FrequencyEncoder()
    if name == "outlier_clip":
        try:
            factor = float(params.get("factor", 1.5))
        except (TypeError, ValueError):
            factor = 1.5
        return OutlierClipper(factor=factor)
    if name == "log":
        return Log1pTransformer(offset=params.get("offset", "auto"))
    if name == "bin":
        try:
            n_bins = int(params.get("n_bins", 5))
        except (TypeError, ValueError):
            n_bins = 5
        return QuantileBinner(n_bins=n_bins, strategy=str(params.get("strategy", "quantile")))
    if name == "scale":
        method = str(params.get("method", "standard"))
        if method == "minmax":
            return MinMaxScaler()
        if method == "robust":
            return RobustScaler()
        return StandardScaler()
    if name == "datetime_expand":
        components = params.get("components") or ["year", "month", "day", "dayofweek"]
        if isinstance(components, str):
            components = [part for part in components.split(",") if part]
        return DateTimeExpander(components=list(components))

    raise ProcessingError(
        f"Unknown pipeline step `{name}` for feature `{feature}`.",
        hint="Reload the analysis and build the plan again.",
    )


def _build_pipeline(steps: list[dict[str, Any]], feature: str) -> Pipeline:
    pipeline = Pipeline(
        [(f"{index}_{step['step']}", _make_transformer(step, feature)) for index, step in enumerate(steps)]
    )
    return pipeline


def _resolve_names(pipeline: Pipeline, feature: str) -> list[str]:
    """Compute output column names without relying on sklearn internals."""
    names = [feature]
    for _, step in pipeline.steps:
        if isinstance(step, OneHotEncoder):
            names = [str(name) for name in step.get_feature_names_out(names)]
        elif hasattr(step, "output_names_"):
            names = [str(name) for name in step.output_names_]
        elif hasattr(step, "get_feature_names_out"):
            try:
                names = [str(name) for name in step.get_feature_names_out(names)]
            except (TypeError, AttributeError, ValueError):  # pragma: no cover
                continue
    return names


# --------------------------------------------------------------------------- #
# Result containers
# --------------------------------------------------------------------------- #
@dataclass
class ExecutionResult:
    clean_df: pd.DataFrame
    metrics: dict[str, Any]
    split: dict[str, Any]
    applied: list[dict[str, Any]]
    warnings: list[str] = field(default_factory=list)
    rows_in: int = 0
    rows_out: int = 0
    elapsed_ms: int = 0
    # SMOTE report (None when balancing was not requested).
    smote: dict[str, Any] | None = None
    # Confusion matrix (None for regression / unsupervised / no held-out split).
    confusion: dict[str, Any] | None = None


# --------------------------------------------------------------------------- #
# Preparation & splitting
# --------------------------------------------------------------------------- #
def _prepare_rows(
    frame: pd.DataFrame,
    *,
    target: str | None,
    row_operations: dict[str, Any],
) -> tuple[pd.DataFrame, dict[str, int], list[str]]:
    work = frame.copy()
    stats = {"dropped_missing_target": 0, "dropped_duplicates": 0}
    notes: list[str] = []

    if row_operations.get("drop_missing_target") and target and target in work.columns:
        keep = work[target].notna()
        removed = int((~keep).sum())
        if removed:
            work = work[keep]
            stats["dropped_missing_target"] = removed
            notes.append(f"{removed} row(s) without a target value were excluded before splitting.")

    if row_operations.get("drop_duplicates"):
        duplicated = work.duplicated(keep="first")
        removed = int(duplicated.sum())
        if removed:
            work = work[~duplicated]
            stats["dropped_duplicates"] = removed
            notes.append(f"{removed} duplicate row(s) were removed before splitting.")

    return work.reset_index(drop=True), stats, notes


def _split_indices(
    work: pd.DataFrame,
    *,
    target: str | None,
    learning_type: str | None,
    test_size: float,
    random_state: int,
) -> tuple[np.ndarray, np.ndarray, str, list[str]]:
    """Return (train_idx, test_idx, strategy, warnings)."""
    n_rows = len(work)
    warnings: list[str] = []

    if n_rows < 10:
        warnings.append(
            f"Only {n_rows} rows — too few for a meaningful split, so all rows were used to fit "
            "the transformers (no statistics were borrowed from held-out data)."
        )
        return np.arange(n_rows), np.arange(0), "no_split", warnings

    stratify: pd.Series | None = None
    strategy = "random"
    if learning_type == "supervised" and target and target in work.columns:
        series = work[target]
        n_classes = int(series.nunique(dropna=True))
        if series.notna().all() and 1 < n_classes <= 20:
            counts = series.value_counts()
            if counts.min() >= 2:
                stratify = series
                strategy = "stratified"

    try:
        train_idx, test_idx = train_test_split(
            np.arange(n_rows),
            test_size=test_size,
            random_state=random_state,
            stratify=stratify,
        )
    except ValueError:
        train_idx, test_idx = train_test_split(
            np.arange(n_rows),
            test_size=test_size,
            random_state=random_state,
            stratify=None,
        )
        strategy = "random"
        warnings.append(
            "Stratified splitting was not possible (a class holds a single row) — "
            "fell back to a random 80/20 split."
        )

    return np.sort(train_idx), np.sort(test_idx), strategy, warnings


def _subsample(indices: np.ndarray, cap: int, random_state: int) -> np.ndarray:
    if indices.size <= cap:
        return indices
    rng = np.random.default_rng(random_state)
    chosen = rng.choice(indices, size=cap, replace=False)
    return np.sort(chosen)


def _fit_pipelines(
    work: pd.DataFrame,
    plan: dict[str, Any],
    fit_indices: np.ndarray,
) -> tuple[dict[str, Pipeline], dict[str, tuple[float | None, float | None]], list[str]]:
    """Fit every feature pipeline (and every outlier fence) on ``fit_indices``."""
    pipelines: dict[str, Pipeline] = {}
    fences: dict[str, tuple[float | None, float | None]] = {}
    warnings: list[str] = []
    fit_frame = work.iloc[fit_indices]

    for column in plan["columns"]:
        feature = column["feature"]
        steps = column["steps"]
        if not steps:
            continue
        try:
            pipeline = _build_pipeline(steps, feature)
            pipeline.fit(fit_frame[[feature]])
            pipelines[feature] = pipeline
        except Exception as exc:  # noqa: BLE001 - converted to an API error
            raise ProcessingError(
                f"Could not fit the pipeline on `{feature}`: {type(exc).__name__}: {exc}",
                hint="Try a simpler action for this feature (for example “Impute + scale”).",
            ) from exc

    for operation in plan["row_operations"].get("outlier_remove", []):
        feature = operation["feature"]
        factor = float(operation.get("factor", 1.5))
        low, high = _iqr_fences(fit_frame[feature], factor)
        if low is None:
            warnings.append(
                f"`{feature}`: the IQR is zero, so the outlier-removal rule has no effect "
                "(the column behaves as a constant)."
            )
        fences[feature] = (low, high)

    return pipelines, fences, warnings


def _transform_all(
    work: pd.DataFrame,
    plan: dict[str, Any],
    pipelines: dict[str, Pipeline],
) -> pd.DataFrame:
    """Transform every kept column and re-assemble with dtypes preserved."""
    parts: list[pd.DataFrame] = []
    for column in plan["columns"]:
        feature = column["feature"]
        pipeline = pipelines.get(feature)
        if pipeline is None:
            if column["action"] == "drop":
                continue
            # Bypassed column: keep the raw values and dtype untouched.
            parts.append(work[[feature]].copy())
            continue
        transformed = pipeline.transform(work[[feature]])
        names = _resolve_names(pipeline, feature)
        if transformed.shape[1] != len(names):  # pragma: no cover - defensive
            names = [f"{feature}_{index}" for index in range(transformed.shape[1])]
        parts.append(pd.DataFrame(transformed, columns=names, index=work.index))

    if not parts:
        return pd.DataFrame(index=work.index)
    return pd.concat(parts, axis=1)


def _outlier_row_mask(
    work: pd.DataFrame,
    fences: dict[str, tuple[float | None, float | None]],
) -> tuple[np.ndarray, int]:
    mask = np.ones(len(work), dtype=bool)
    removed_by: dict[str, int] = {}
    for feature, (low, high) in fences.items():
        if low is None or high is None or feature not in work.columns:
            continue
        values = pd.to_numeric(work[feature], errors="coerce")
        inside = (values >= low) & (values <= high)
        keep = (values.isna() | inside).to_numpy()
        removed_by[feature] = int((~keep).sum())
        mask &= keep
    return mask, sum(removed_by.values())


# --------------------------------------------------------------------------- #
# Metrics
# --------------------------------------------------------------------------- #
def _quality_metrics(
    original: pd.DataFrame,
    cleaned: pd.DataFrame,
    row_stats: dict[str, int],
) -> dict[str, Any]:
    original_cells = int(original.shape[0] * original.shape[1])
    cleaned_cells = int(cleaned.shape[0] * cleaned.shape[1])
    missing_before = int(original.isna().sum().sum())
    missing_after = int(cleaned.isna().sum().sum())

    return {
        "rows_before": int(original.shape[0]),
        "rows_after": int(cleaned.shape[0]),
        "columns_before": int(original.shape[1]),
        "columns_after": int(cleaned.shape[1]),
        "cells_before": original_cells,
        "cells_after": cleaned_cells,
        "missing_before": missing_before,
        "missing_after": missing_after,
        "missing_pct_before": round(missing_before / original_cells * 100, 3)
        if original_cells
        else 0.0,
        "missing_pct_after": round(missing_after / cleaned_cells * 100, 3) if cleaned_cells else 0.0,
        "duplicates_before": int(original.duplicated().sum()),
        "duplicates_after": int(cleaned.duplicated().sum()),
        "outliers_before": _count_outliers(original),
        "outliers_after": _count_outliers(cleaned),
        "dropped_missing_target": int(row_stats.get("dropped_missing_target", 0)),
        "dropped_duplicates": int(row_stats.get("dropped_duplicates", 0)),
        "dropped_outlier_rows": int(row_stats.get("dropped_outlier_rows", 0)),
        "memory_mb_before": round(float(original.memory_usage(deep=True).sum()) / 1048576, 3),
        "memory_mb_after": round(float(cleaned.memory_usage(deep=True).sum()) / 1048576, 3),
        "completeness_before": round(
            100 - (missing_before / original_cells * 100), 3
        )
        if original_cells
        else 100.0,
        "completeness_after": round(100 - (missing_after / cleaned_cells * 100), 3)
        if cleaned_cells
        else 100.0,
    }


def _applied_list(plan: dict[str, Any]) -> list[dict[str, Any]]:
    applied: list[dict[str, Any]] = []
    for column in plan["columns"]:
        applied.append(
            {
                "feature": column["feature"],
                "kind": column["kind"],
                "action": column["action"],
                "label": column["label"],
                "steps": column["steps"],
                "step_labels": column["step_labels"],
                "status": column["status"],
                "params": column.get("params", {}),
                "rationale": column.get("rationale"),
            }
        )
    return applied


def _confusion_report(
    *,
    frame: pd.DataFrame,
    cleaned: pd.DataFrame,
    transformed: pd.DataFrame,
    target: str | None,
    learning_type: str | None,
    task: str | None,
    train_idx: np.ndarray,
    test_idx: np.ndarray,
    kept_positions: np.ndarray,
    marker_column: str | None,
    random_state: int,
) -> tuple[dict[str, Any] | None, str | None]:
    """Fit the default classifier and score the held-out split (or explain why not).

    Returns ``(payload, None)`` on success and ``(None, reason)`` otherwise.
    The reason is human-readable so the API/UI can show an honest
    "not applicable" state — exactly like the SMOTE eligibility report.

    Leakage contract: ``X_train`` is built from the training rows that
    survived preparation **plus** the SMOTE synthetic tail (both derive from
    ``train_idx``), while ``X_test`` comes from ``transformed`` — captured
    before SMOTE — so an ``is_synthetic`` row can never be evaluated.
    """
    eligibility = detect_confusion_eligibility(
        frame, target=target, learning_type=learning_type, task=task
    )
    if not eligibility["eligible"]:
        return None, str(eligibility["reason"])
    if not target or target not in transformed.columns or target not in cleaned.columns:
        return None, f"The target column `{target}` survived no transformation."
    if test_idx.size == 0:
        return None, (
            "No held-out test split exists (tiny dataset) — computing the matrix on "
            "the training rows would leak, so it was skipped."
        )

    # Training frame: natural rows kept by the outlier mask + the synthetic tail.
    natural = int(len(kept_positions))
    train_natural = np.flatnonzero(np.isin(kept_positions, train_idx))
    synthetic_tail = np.arange(natural, len(cleaned))
    train_frame = cleaned.iloc[np.concatenate([train_natural, synthetic_tail])]
    # Evaluation frame: the pre-SMOTE transform of the held-out indices only.
    test_frame = transformed.iloc[test_idx]

    drop = [column for column in (target, marker_column) if column]
    train_X = train_frame.drop(columns=[column for column in drop if column in train_frame.columns])
    test_X = test_frame.drop(columns=[column for column in drop if column in test_frame.columns])

    payload, reason = fit_and_evaluate(
        train_X,
        train_frame[target],
        test_X,
        test_frame[target],
        labels=eligibility["labels"],
        marker_column=marker_column,
        random_state=random_state,
    )
    if payload is None:
        return None, reason
    return payload, None


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def execute(
    frame: pd.DataFrame,
    plan: dict[str, Any],
    *,
    target: str | None,
    learning_type: str | None,
    task: str | None = None,
    balancing: dict[str, Any] | None = None,
    cfg: Settings = default_settings,
) -> ExecutionResult:
    """Run the full pipeline and return the clean dataset + quality metrics."""
    started = time.perf_counter()
    warnings: list[str] = list(plan.get("warnings", []))

    kept = [column for column in plan["columns"] if column["action"] != "drop"]
    if not kept:
        raise ProcessingError(
            "Every column was dropped — there is nothing left to export.",
            hint="Keep at least the target (or one feature) before executing.",
        )

    work, row_stats, prep_notes = _prepare_rows(
        frame, target=target, row_operations=plan["row_operations"]
    )
    warnings.extend(prep_notes)
    if len(work) == 0:
        raise ProcessingError(
            "All rows were removed during row preparation.",
            hint="Disable “drop duplicates” or “drop rows without target” and retry.",
        )

    train_idx, test_idx, strategy, split_warnings = _split_indices(
        work,
        target=target,
        learning_type=learning_type,
        test_size=cfg.test_size,
        random_state=cfg.random_state,
    )
    warnings.extend(split_warnings)

    fit_indices = train_idx if train_idx.size else np.arange(len(work))
    fit_indices = _subsample(fit_indices, cfg.preview_fit_cap, cfg.random_state)

    pipelines, fences, fit_warnings = _fit_pipelines(work, plan, fit_indices)
    warnings.extend(fit_warnings)

    transformed = _transform_all(work, plan, pipelines)

    mask, outlier_removed = _outlier_row_mask(work, fences)
    if outlier_removed:
        row_stats["dropped_outlier_rows"] = outlier_removed
        warnings.append(
            f"{outlier_removed} row(s) fell outside the fitted IQR fences and were removed "
            "(fences computed on the training split only)."
        )

    cleaned = transformed[mask]
    if cleaned.shape[1] == 0:
        raise ProcessingError(
            "The pipeline produced zero output columns.",
            hint="Keep at least one feature with a transformation other than “Drop”.",
        )

    # Restore the user's original row order (fit never shuffled the frame).
    cleaned = cleaned.sort_index()
    cleaned = cleaned.reset_index(drop=True)

    # Positions (in `work`) of every row that survived into `cleaned` — row i of
    # `cleaned` corresponds to `kept_positions[i]`, which is how the train/test
    # membership survives the reset above.
    kept_positions = np.flatnonzero(mask)

    # ---- optional SMOTE (training split only) ------------------------------
    smote_info: dict[str, Any] | None = None
    if balancing and balancing.get("enabled") and target:
        # `mask` marks the rows that survived preparation — map the training
        # indices through it so SMOTE only ever draws neighbours from rows that
        # also fitted the transformers. Held-out rows never contribute.
        train_kept = np.flatnonzero(np.isin(kept_positions, train_idx))
        cleaned, smote_info = apply_smote(
            cleaned,
            target=target,
            train_positions=train_kept,
            sampling_strategy=balancing.get("sampling_strategy", "auto"),
            k_neighbors=int(balancing.get("k_neighbors", 5) or 5),
            random_state=cfg.random_state,
        )
        if smote_info.get("applied"):
            warnings.append(
                f"SMOTE ({smote_info['method']}) added {smote_info['synthetic_rows']} synthetic "
                "row(s) to the training split — the held-out rows never contributed a neighbour."
            )
            if strategy == "no_split":
                warnings.append(
                    "No held-out split existed (tiny dataset), so SMOTE drew its neighbours "
                    "from every prepared row."
                )

    metrics = _quality_metrics(frame, cleaned, row_stats)
    metrics["synthetic_rows"] = (
        int(smote_info["synthetic_rows"]) if smote_info and smote_info.get("applied") else 0
    )

    # ---- confusion matrix (supervised classification only) ---------------- #
    # Leakage contract (see app/core/confusion.py):
    #   * the classifier is fitted on the training rows — natural rows kept by
    #     `mask` plus the SMOTE synthetic tail (both originate from `train_idx`);
    #   * it is scored **only** on `test_idx`, taken from `transformed`, which
    #     was captured *before* SMOTE — so an `is_synthetic` row can never enter
    #     the evaluation set.
    confusion, confusion_reason = _confusion_report(
        frame=frame,
        cleaned=cleaned,
        transformed=transformed,
        target=target,
        learning_type=learning_type,
        task=task,
        train_idx=train_idx,
        test_idx=test_idx,
        kept_positions=kept_positions,
        marker_column=(smote_info or {}).get("marker_column") if smote_info else None,
        random_state=int(cfg.random_state),
    )
    if confusion is not None:
        for key in ("accuracy", "macro_f1", "weighted_f1"):
            metrics[key] = round(float(confusion[key]), 4)
        metrics["confusion_model"] = confusion.get("model", "")
    elif confusion_reason:
        metrics["confusion_reason"] = confusion_reason

    elapsed_ms = int((time.perf_counter() - started) * 1000)

    split_info = {
        "strategy": strategy,
        "train_rows": int(train_idx.size),
        "test_rows": int(test_idx.size),
        "fit_rows": int(fit_indices.size),
        "test_size": cfg.test_size,
        "fitted_on": "training split only",
        "target": target,
        "learning_type": learning_type,
        "note": (
            "Imputers, scalers, encoders and outlier fences were fitted on the training split "
            "and then applied to every row — the held-out rows never contributed a single "
            "statistic, which is what keeps the evaluation leakage-free."
        ),
    }

    return ExecutionResult(
        clean_df=cleaned,
        metrics=metrics,
        split=split_info,
        applied=_applied_list(plan),
        warnings=warnings,
        rows_in=int(frame.shape[0]),
        rows_out=int(cleaned.shape[0]),
        elapsed_ms=elapsed_ms,
        smote=smote_info,
        confusion=confusion,
    )


def _table(frame: pd.DataFrame, limit: int | None = None) -> dict[str, Any]:
    view = frame if limit is None else frame.head(limit)
    columns = [str(column) for column in view.columns]
    rows: list[list[Any]] = []
    for row in view.itertuples(index=False, name=None):
        rows.append([_json_value(value) for value in row])
    dtypes = {str(column): str(view[column].dtype) for column in view.columns}
    return {
        "columns": columns,
        "dtypes": dtypes,
        "rows": rows,
        "index": [int(value) if isinstance(value, (int, np.integer)) else str(value) for value in view.index],
    }


def build_preview(
    frame: pd.DataFrame,
    plan: dict[str, Any],
    *,
    target: str | None,
    learning_type: str | None,
    cfg: Settings = default_settings,
    rows: int | None = None,
) -> dict[str, Any]:
    """Fit on a capped training split and show a raw vs transformed sample."""
    sample_size = rows if rows else cfg.preview_rows
    work, _, prep_notes = _prepare_rows(
        frame, target=target, row_operations=plan["row_operations"]
    )
    train_idx, _, strategy, _ = _split_indices(
        work,
        target=target,
        learning_type=learning_type,
        test_size=cfg.test_size,
        random_state=cfg.random_state,
    )
    fit_indices = train_idx if train_idx.size else np.arange(len(work))
    fit_indices = _subsample(fit_indices, cfg.preview_fit_cap, cfg.random_state)

    pipelines, fences, _ = _fit_pipelines(work, plan, fit_indices)

    sample_positions = np.arange(min(sample_size, len(frame)))
    sample = frame.iloc[sample_positions]
    transformed = _transform_all(sample, plan, pipelines)

    notes: list[str] = list(prep_notes)
    removed_rows: list[int] = []
    if fences:
        mask, removed = _outlier_row_mask(sample, fences)
        if removed:
            removed_rows = [int(index) for index in sample.index[~mask]]
            transformed = transformed[mask]
            notes.append(
                f"{removed} of the {len(sample)} previewed row(s) fall outside the fitted IQR "
                "fences and would be removed by the outlier rule."
            )

    notes.append(
        f"Transformers were fitted on {len(fit_indices)} training row(s) "
        f"({strategy} split); the previewed rows are shown with those parameters applied."
    )

    return {
        "before": _table(sample),
        "after": _table(transformed),
        "removed_rows": removed_rows,
        "fit_rows": int(len(fit_indices)),
        "split_strategy": strategy,
        "sample_rows": int(len(sample)),
        "notes": notes,
        "estimated_output_columns": plan.get("estimated_output_columns"),
    }
