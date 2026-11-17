"""Exploratory Data Analysis engine.

Builds the complete payload consumed by **Tab 1 — EDA**: feature summary grid,
statistical metrics, missing-value heatmap, correlation matrix and
distribution charts. Everything is computed from the raw frame exactly as it
was uploaded, so the "before" state is always honest.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..config import settings
from .kinds import (
    KIND_BOOLEAN,
    KIND_CATEGORICAL,
    KIND_DATETIME,
    KIND_IDENTIFIER,
    KIND_NUMERIC,
    KIND_TEXT,
    detect_kind,
)

PERCENTILES = (0.25, 0.5, 0.75)


def _memory_mb(frame: pd.DataFrame) -> float:
    return round(float(frame.memory_usage(deep=True).sum()) / (1024 * 1024), 3)


def _example_value(series: pd.Series) -> Any:
    for value in series.head(50):
        if pd.notna(value):
            if isinstance(value, (pd.Timestamp, np.datetime64)):
                return pd.Timestamp(value).isoformat()
            if isinstance(value, (np.generic,)):
                return value.item()
            return value
    return None


def _dtype_label(series: pd.Series) -> str:
    return str(series.dtype)


# --------------------------------------------------------------------------- #
# Feature summary grid
# --------------------------------------------------------------------------- #
def build_feature_summary(frame: pd.DataFrame, target: str | None) -> list[dict[str, Any]]:
    total = len(frame)
    features: list[dict[str, Any]] = []
    for column in frame.columns:
        series = frame[column]
        name = str(column)
        kind = detect_kind(series, name)
        missing = int(series.isna().sum())
        n_unique = int(series.nunique(dropna=True))
        features.append(
            {
                "name": name,
                "kind": kind,
                "dtype": _dtype_label(series),
                "role": "target" if name == target else "feature",
                "missing": missing,
                "missing_pct": round((missing / total) * 100, 3) if total else 0.0,
                "unique": n_unique,
                "unique_pct": round((n_unique / total) * 100, 3) if total else 0.0,
                "constant": n_unique <= 1,
                "example": _example_value(series),
                "memory_mb": round(float(series.memory_usage(deep=True)) / (1024 * 1024), 4),
            }
        )
    return features


# --------------------------------------------------------------------------- #
# Statistical metrics
# --------------------------------------------------------------------------- #
def _numeric_statistics(frame: pd.DataFrame, kinds: dict[str, str]) -> list[dict[str, Any]]:
    stats: list[dict[str, Any]] = []
    for column in frame.columns:
        name = str(column)
        if kinds[name] != KIND_NUMERIC:
            continue
        series = frame[column]
        clean = series.dropna().astype("float64")
        if clean.empty:
            stats.append(
                {
                    "name": name,
                    "count": 0,
                    "mean": None,
                    "std": None,
                    "min": None,
                    "p25": None,
                    "median": None,
                    "p75": None,
                    "max": None,
                    "skew": None,
                    "kurtosis": None,
                    "iqr": None,
                    "zeros": 0,
                    "negatives": 0,
                    "outliers_iqr": 0,
                    "outliers_pct": 0.0,
                }
            )
            continue

        mean = float(clean.mean())
        std = float(clean.std(ddof=1)) if len(clean) > 1 else 0.0
        minimum = float(clean.min())
        maximum = float(clean.max())
        p25, median, p75 = (float(clean.quantile(q)) for q in PERCENTILES)
        iqr = p75 - p25
        low_fence = p25 - 1.5 * iqr
        high_fence = p75 + 1.5 * iqr
        outliers = int(((clean < low_fence) | (clean > high_fence)).sum()) if iqr > 0 else 0

        stats.append(
            {
                "name": name,
                "count": int(clean.size),
                "mean": round(mean, 6),
                "std": round(std, 6),
                "min": round(minimum, 6),
                "p25": round(p25, 6),
                "median": round(median, 6),
                "p75": round(p75, 6),
                "max": round(maximum, 6),
                "skew": round(float(clean.skew()), 6) if clean.size > 2 else None,
                "kurtosis": round(float(clean.kurtosis()), 6) if clean.size > 3 else None,
                "iqr": round(iqr, 6),
                "zeros": int((clean == 0).sum()),
                "negatives": int((clean < 0).sum()),
                "outliers_iqr": outliers,
                "outliers_pct": round((outliers / clean.size) * 100, 3),
            }
        )
    return stats


def _categorical_statistics(frame: pd.DataFrame, kinds: dict[str, str]) -> list[dict[str, Any]]:
    stats: list[dict[str, Any]] = []
    for column in frame.columns:
        name = str(column)
        if kinds[name] not in (KIND_CATEGORICAL, KIND_BOOLEAN, KIND_IDENTIFIER, KIND_TEXT):
            continue
        series = frame[column]
        clean = series.dropna()
        if clean.empty:
            stats.append(
                {
                    "name": name,
                    "kind": kinds[name],
                    "count": 0,
                    "unique": 0,
                    "top": None,
                    "top_pct": 0.0,
                    "mode_pct": 0.0,
                    "rare_categories": 0,
                    "rare_pct": 0.0,
                    "imbalance_ratio": None,
                }
            )
            continue
        counts = clean.value_counts(dropna=True)
        top = counts.index[0]
        top_count = int(counts.iloc[0])
        total = int(clean.size)
        threshold = settings.rare_category_threshold * total
        rare = counts[counts < max(threshold, 1)]
        stats.append(
            {
                "name": name,
                "kind": kinds[name],
                "count": total,
                "unique": int(counts.size),
                "top": top if isinstance(top, (str, int, float, bool)) else str(top),
                "top_pct": round((top_count / total) * 100, 3),
                "mode_pct": round((top_count / total) * 100, 3),
                "rare_categories": int(rare.size),
                "rare_pct": round(float(rare.sum()) / total * 100, 3),
                "imbalance_ratio": round(float(rare.sum()) / total, 4) if rare.size else 0.0,
            }
        )
    return stats


# --------------------------------------------------------------------------- #
# Missing values
# --------------------------------------------------------------------------- #
def build_missing_analysis(frame: pd.DataFrame) -> dict[str, Any]:
    total_cells = int(frame.shape[0] * frame.shape[1])
    missing_per_column = frame.isna().sum()
    total_missing = int(missing_per_column.sum())
    rows_with_missing = frame.isna().any(axis=1)

    columns = [
        {
            "name": str(column),
            "missing": int(missing_per_column[column]),
            "pct": round(float(missing_per_column[column]) / len(frame) * 100, 3)
            if len(frame)
            else 0.0,
        }
        for column in frame.columns
    ]
    columns.sort(key=lambda item: item["missing"], reverse=True)

    # Evenly sampled rows keep the heatmap readable for large datasets.
    sample_size = min(settings.heatmap_sample_rows, len(frame))
    if sample_size == len(frame):
        positions = np.arange(len(frame))
    else:
        positions = np.unique(np.linspace(0, len(frame) - 1, sample_size).astype(int))
    sampled = frame.iloc[positions]
    matrix = (
        sampled.isna()
        .astype(float)
        .to_numpy()
        .round(3)
        .tolist()
    )

    return {
        "total_missing": total_missing,
        "total_pct": round(total_missing / total_cells * 100, 3) if total_cells else 0.0,
        "rows_with_missing": int(rows_with_missing.sum()),
        "rows_with_missing_pct": round(float(rows_with_missing.mean()) * 100, 3)
        if len(frame)
        else 0.0,
        "columns": columns,
        "heatmap": {
            "columns": [str(column) for column in frame.columns],
            "row_labels": [int(position) for position in positions],
            "matrix": matrix,
        },
    }


# --------------------------------------------------------------------------- #
# Correlations
# --------------------------------------------------------------------------- #
def build_correlations(frame: pd.DataFrame) -> dict[str, Any]:
    numeric = frame.select_dtypes(include=[np.number])
    numeric = numeric.loc[:, numeric.nunique(dropna=True) > 1]
    if numeric.shape[1] < 2:
        return {"columns": [], "matrix": [], "note": "Not enough numeric features to correlate."}

    # Keep the most informative columns (highest variance) then restore order.
    limit = settings.max_correlation_features
    if numeric.shape[1] > limit:
        variance = numeric.var(numeric_only=True).sort_values(ascending=False)
        chosen = set(variance.head(limit).index)
        numeric = numeric[[column for column in numeric.columns if column in chosen]]

    corr = numeric.corr(method="pearson")
    matrix: list[list[float | None]] = []
    for _, row in corr.iterrows():
        matrix.append([None if pd.isna(value) else round(float(value), 4) for value in row])

    return {
        "columns": [str(column) for column in corr.columns],
        "matrix": matrix,
        "note": None,
    }


# --------------------------------------------------------------------------- #
# Distributions
# --------------------------------------------------------------------------- #
def _histogram(series: pd.Series, bins: int) -> dict[str, Any]:
    clean = series.dropna().astype("float64")
    if clean.empty:
        return {"name": str(series.name), "chart": "histogram", "bins": [], "skew": None}
    if clean.nunique() == 1:
        value = float(clean.iloc[0])
        return {
            "name": str(series.name),
            "chart": "histogram",
            "skew": 0.0,
            "bins": [{"x0": value - 0.5, "x1": value + 0.5, "x": value, "count": int(clean.size)}],
        }
    n_bins = int(min(bins, max(8, int(np.sqrt(clean.size)))))
    counts, edges = np.histogram(clean.to_numpy(), bins=n_bins)
    centers = (edges[:-1] + edges[1:]) / 2
    return {
        "name": str(series.name),
        "chart": "histogram",
        "skew": round(float(clean.skew()), 4) if clean.size > 2 else None,
        "bins": [
            {
                "x0": round(float(edges[i]), 6),
                "x1": round(float(edges[i + 1]), 6),
                "x": round(float(centers[i]), 6),
                "count": int(counts[i]),
            }
            for i in range(len(counts))
        ],
    }


def _bar_chart(series: pd.Series, kind: str) -> dict[str, Any]:
    clean = series.dropna()
    if clean.empty:
        return {"name": str(series.name), "chart": "bar", "kind": kind, "bars": []}
    counts = clean.astype(str).value_counts()
    limit = settings.max_categories_in_chart
    if counts.size > limit:
        head = counts.head(limit - 1)
        remainder = int(counts.iloc[limit - 1 :].sum())
        labels = list(head.index) + ["(other)"]
        values = list(head.values) + [remainder]
    else:
        labels = list(counts.index)
        values = list(counts.values)
    total = int(clean.size)
    return {
        "name": str(series.name),
        "chart": "bar",
        "kind": kind,
        "bars": [
            {
                "label": label,
                "count": int(value),
                "pct": round(float(value) / total * 100, 3) if total else 0.0,
            }
            for label, value in zip(labels, values)
        ],
    }


def _datetime_chart(series: pd.Series) -> dict[str, Any]:
    clean = series.dropna()
    if clean.empty:
        return {"name": str(series.name), "chart": "bar", "kind": "datetime", "bars": []}
    periods = clean.dt.to_period("M").astype(str)
    counts = periods.value_counts().sort_index()
    limit = settings.max_categories_in_chart
    if counts.size > limit:
        counts = counts.tail(limit)
    return {
        "name": str(series.name),
        "chart": "bar",
        "kind": "datetime",
        "bars": [
            {"label": str(label), "count": int(value), "pct": None}
            for label, value in counts.items()
        ],
    }


def build_distributions(frame: pd.DataFrame, kinds: dict[str, str]) -> list[dict[str, Any]]:
    charts: list[dict[str, Any]] = []
    for column in frame.columns:
        name = str(column)
        kind = kinds[name]
        series = frame[column]
        if kind == KIND_NUMERIC:
            charts.append(_histogram(series, settings.histogram_bins))
        elif kind in (KIND_CATEGORICAL, KIND_BOOLEAN, KIND_IDENTIFIER):
            charts.append(_bar_chart(series, kind))
        elif kind == KIND_DATETIME:
            charts.append(_datetime_chart(series))
        # Text columns have no meaningful distribution chart.
    return charts


# --------------------------------------------------------------------------- #
# Target block
# --------------------------------------------------------------------------- #
def build_target_block(frame: pd.DataFrame, target: str | None, kinds: dict[str, str]) -> dict[str, Any] | None:
    if target is None or target not in frame.columns:
        return None
    series = frame[target]
    kind = kinds[target]
    missing = int(series.isna().sum())
    block: dict[str, Any] = {
        "name": target,
        "kind": kind,
        "missing": missing,
        "missing_pct": round(missing / len(frame) * 100, 3) if len(frame) else 0.0,
        "unique": int(series.nunique(dropna=True)),
    }
    clean = series.dropna()
    if kind in (KIND_NUMERIC,) and clean.nunique() > 20:
        block["task"] = "regression"
        block["distribution"] = _histogram(series, settings.histogram_bins)
    else:
        block["task"] = "classification"
        counts = clean.astype(str).value_counts()
        total = int(clean.size) or 1
        block["classes"] = [
            {
                "label": str(label),
                "count": int(value),
                "pct": round(float(value) / total * 100, 3),
            }
            for label, value in counts.head(30).items()
        ]
        block["n_classes"] = int(counts.size)
        block["imbalance_ratio"] = round(float(counts.min()) / total, 4) if counts.size else None
    return block


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def build_profile(
    frame: pd.DataFrame,
    *,
    target: str | None,
    learning_type: str | None,
) -> dict[str, Any]:
    """Compute the full EDA payload for a dataset."""
    kinds = {str(column): detect_kind(frame[column], str(column)) for column in frame.columns}
    total = int(frame.shape[0] * frame.shape[1])
    missing_cells = int(frame.isna().sum().sum())
    duplicate_rows = int(frame.duplicated().sum())
    kind_counts: dict[str, int] = {}
    for kind in kinds.values():
        kind_counts[kind] = kind_counts.get(kind, 0) + 1

    complete_rows = int((~frame.isna().any(axis=1)).sum())

    return {
        "overview": {
            "rows": int(frame.shape[0]),
            "columns": int(frame.shape[1]),
            "missing_cells": missing_cells,
            "missing_pct": round(missing_cells / total * 100, 3) if total else 0.0,
            "duplicate_rows": duplicate_rows,
            "complete_rows": complete_rows,
            "complete_rows_pct": round(complete_rows / len(frame) * 100, 3) if len(frame) else 0.0,
            "numeric_count": kind_counts.get(KIND_NUMERIC, 0),
            "categorical_count": kind_counts.get(KIND_CATEGORICAL, 0),
            "boolean_count": kind_counts.get(KIND_BOOLEAN, 0),
            "datetime_count": kind_counts.get(KIND_DATETIME, 0),
            "text_count": kind_counts.get(KIND_TEXT, 0),
            "identifier_count": kind_counts.get(KIND_IDENTIFIER, 0),
            "memory_mb": _memory_mb(frame),
            "learning_type": learning_type,
            "target": target,
            "kinds": kind_counts,
        },
        "features": build_feature_summary(frame, target),
        "statistics": _numeric_statistics(frame, kinds),
        "categorical_stats": _categorical_statistics(frame, kinds),
        "missing": build_missing_analysis(frame),
        "correlations": build_correlations(frame),
        "distributions": build_distributions(frame, kinds),
        "target_block": build_target_block(frame, target, kinds),
    }
