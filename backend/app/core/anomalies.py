"""Feature-level anomaly detection with statistical justification.

For every column the engine returns:

* ``stats``         — the raw numbers behind the diagnosis,
* ``anomalies``     — each finding with a severity, a metric and a
                      *justification* that explains the statistics involved,
* ``recommendation``— the default cleaning action + parameters + rationale,
* ``available_actions`` — every action that is valid for that column kind,
                      already shaped so the frontend can render the dynamic
                      parameter form without knowing any rule.

All thresholds live in ``app.config.Settings`` so the whole engine can be
tuned from the environment.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

from ..config import settings
from . import actions as action_catalog
from .kinds import (
    KIND_BOOLEAN,
    KIND_CATEGORICAL,
    KIND_DATETIME,
    KIND_IDENTIFIER,
    KIND_NUMERIC,
    KIND_TEXT,
    detect_kinds,
)

SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1}


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def _severity_for_missing(pct: float) -> str:
    if pct >= settings.missing_high_threshold * 100:
        return "high"
    if pct >= settings.missing_medium_threshold * 100:
        return "medium"
    if pct >= settings.missing_low_threshold * 100:
        return "low"
    return "low"


def _severity_for_outliers(pct: float) -> str:
    if pct >= settings.outlier_high_threshold * 100:
        return "high"
    if pct >= settings.outlier_medium_threshold * 100:
        return "medium"
    return "low"


def _round(value: float | None, digits: int = 4) -> float | None:
    if value is None or (isinstance(value, float) and (math.isnan(value) or math.isinf(value))):
        return None
    return round(float(value), digits)


def _fmt(value: float | None, digits: int = 3) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    if abs(value) >= 1000 or (value != 0 and abs(value) < 0.001):
        return f"{value:.4g}"
    return f"{value:.{digits}g}"


def _anomaly(kind: str, severity: str, metric: str, detail: str, justification: str) -> dict[str, str]:
    return {
        "type": kind,
        "severity": severity,
        "metric": metric,
        "detail": detail,
        "justification": justification,
    }


# --------------------------------------------------------------------------- #
# Per-kind statistics
# --------------------------------------------------------------------------- #
def _numeric_stats(series: pd.Series, infinite: int = 0) -> dict[str, Any]:
    clean = series.dropna().astype("float64")
    total = len(series)
    missing = int(series.isna().sum())
    if clean.empty:
        return {
            "count": 0,
            "missing": missing,
            "missing_pct": round(missing / total * 100, 3) if total else 0.0,
            "unique": int(series.nunique(dropna=True)),
            "mean": None,
            "std": None,
            "min": None,
            "max": None,
            "median": None,
            "q1": None,
            "q3": None,
            "iqr": None,
            "skew": None,
            "zeros": 0,
            "negatives": 0,
            "outliers": 0,
            "outliers_pct": 0.0,
            "low_fence": None,
            "high_fence": None,
            "infinite": infinite,
        }

    q1 = float(clean.quantile(0.25))
    q3 = float(clean.quantile(0.75))
    iqr = q3 - q1
    low_fence = q1 - settings.outlier_iqr_factor * iqr if iqr > 0 else q1
    high_fence = q3 + settings.outlier_iqr_factor * iqr if iqr > 0 else q3
    outliers = int(((clean < low_fence) | (clean > high_fence)).sum()) if iqr > 0 else 0

    return {
        "count": int(clean.size),
        "missing": missing,
        "missing_pct": round(missing / total * 100, 3) if total else 0.0,
        "unique": int(series.nunique(dropna=True)),
        "mean": _round(float(clean.mean())),
        "std": _round(float(clean.std(ddof=1)) if clean.size > 1 else 0.0),
        "min": _round(float(clean.min())),
        "max": _round(float(clean.max())),
        "median": _round(float(clean.median())),
        "q1": _round(q1),
        "q3": _round(q3),
        "iqr": _round(iqr),
        "skew": _round(float(clean.skew())) if clean.size > 2 else None,
        "zeros": int((clean == 0).sum()),
        "negatives": int((clean < 0).sum()),
        "outliers": outliers,
        "outliers_pct": round(outliers / clean.size * 100, 3),
        "low_fence": _round(low_fence),
        "high_fence": _round(high_fence),
        "infinite": infinite,
    }


def _categorical_stats(series: pd.Series) -> dict[str, Any]:
    total = len(series)
    clean = series.dropna()
    missing = int(series.isna().sum())
    if clean.empty:
        return {
            "count": 0,
            "missing": missing,
            "missing_pct": round(missing / total * 100, 3) if total else 0.0,
            "unique": 0,
            "top": None,
            "top_pct": 0.0,
            "rare_categories": 0,
            "rare_pct": 0.0,
            "avg_length": 0.0,
            "max_length": 0,
        }
    counts = clean.astype(str).value_counts()
    threshold = settings.rare_category_threshold * clean.size
    rare = counts[counts < max(threshold, 1)]
    lengths = clean.astype(str).str.len()
    return {
        "count": int(clean.size),
        "missing": missing,
        "missing_pct": round(missing / total * 100, 3) if total else 0.0,
        "unique": int(counts.size),
        "top": str(counts.index[0]),
        "top_pct": round(float(counts.iloc[0]) / clean.size * 100, 3),
        "rare_categories": int(rare.size),
        "rare_pct": round(float(rare.sum()) / clean.size * 100, 3),
        "avg_length": round(float(lengths.mean()), 2),
        "max_length": int(lengths.max()),
    }


def _datetime_stats(series: pd.Series) -> dict[str, Any]:
    total = len(series)
    clean = series.dropna()
    missing = int(series.isna().sum())
    if clean.empty:
        return {"count": 0, "missing": missing,
                "missing_pct": round(missing / total * 100, 3) if total else 0.0,
                "unique": 0, "min": None, "max": None, "span_days": None}
    minimum, maximum = clean.min(), clean.max()
    span = (maximum - minimum).days if isinstance(maximum - minimum, pd.Timedelta) else None
    return {
        "count": int(clean.size),
        "missing": missing,
        "missing_pct": round(missing / total * 100, 3) if total else 0.0,
        "unique": int(clean.nunique()),
        "min": pd.Timestamp(minimum).isoformat(),
        "max": pd.Timestamp(maximum).isoformat(),
        "span_days": int(span) if span is not None else None,
    }


# --------------------------------------------------------------------------- #
# Recommendation choosers
# --------------------------------------------------------------------------- #
def _recommend_numeric(stats: dict[str, Any], kind: str) -> tuple[str, dict[str, Any], str]:
    missing_pct = stats["missing_pct"]
    outliers_pct = stats["outliers_pct"]
    skew = stats.get("skew") or 0.0
    unique = stats["unique"]

    if kind == KIND_IDENTIFIER:
        return (
            "drop",
            {},
            "This column behaves like an identifier (essentially unique values): it carries no "
            "predictive signal and would only let a model memorise individual rows.",
        )

    if unique <= 1:
        return (
            "drop",
            {},
            f"Every non-null value is identical (n_unique = {unique}), so the variance is 0 and the "
            "feature cannot separate anything.",
        )

    if missing_pct >= settings.missing_high_threshold * 100:
        return (
            "drop",
            {},
            f"{missing_pct:.1f}% of the cells are empty — above the "
            f"{settings.missing_high_threshold * 100:.0f}% sparsity limit where an imputed value "
            "would be mostly guesswork rather than information.",
        )

    if outliers_pct >= settings.outlier_medium_threshold * 100 and abs(skew) > settings.skew_threshold:
        if missing_pct > 0:
            return (
                "impute_clip_scale",
                {"strategy": "median", "factor": "1.5", "method": "robust"},
                f"{outliers_pct:.1f}% of values sit outside the 1.5×IQR fences "
                f"[{_fmt(stats['low_fence'])}, {_fmt(stats['high_fence'])}] and skew = {skew:+.2f}. "
                "Median imputation is resistant to those extremes, clipping winsorises them at the "
                "fences, and RobustScaler uses quartiles so the remaining spread cannot distort "
                "the scale.",
            )
        return (
            "impute_clip_scale",
            {"strategy": "median", "factor": "1.5", "method": "robust"},
            f"{outliers_pct:.1f}% of values fall outside the fences "
            f"[{_fmt(stats['low_fence'])}, {_fmt(stats['high_fence'])}] with skew = {skew:+.2f}; "
            "clipping caps them at the fences and RobustScaler (median/IQR) keeps the scale "
            "independent from the tails.",
        )

    if abs(skew) > settings.skew_threshold and missing_pct > 0:
        return (
            "impute_log_scale",
            {"strategy": "median", "method": "standard"},
            f"The distribution is strongly skewed (skew = {skew:+.2f}, threshold ±"
            f"{settings.skew_threshold}) with {missing_pct:.1f}% missing. A log1p compression pulls "
            "the long tail back towards the centre before standard scaling; median imputation is "
            "used because the mean would be dragged by that same tail.",
        )

    if abs(skew) > settings.skew_threshold:
        return (
            "impute_log_scale",
            {"strategy": "median", "method": "standard"},
            f"skew = {skew:+.2f} exceeds ±{settings.skew_threshold}: the mean ("
            f"{_fmt(stats['mean'])}) is far from the median ({_fmt(stats['median'])}), so a log1p "
            "transform followed by standard scaling gives the model a far more symmetric feature.",
        )

    if outliers_pct >= settings.outlier_medium_threshold * 100:
        if missing_pct > 0:
            return (
                "impute_clip",
                {"strategy": "median", "factor": "1.5"},
                f"{outliers_pct:.1f}% of the observations lie beyond 1.5×IQR "
                f"[{_fmt(stats['low_fence'])}, {_fmt(stats['high_fence'])}] while only "
                f"{missing_pct:.1f}% are missing — impute with the median, then winsorise at the "
                "fences instead of deleting whole rows.",
            )
        return (
            "impute_clip",
            {"strategy": "median", "factor": "1.5"},
            f"{outliers_pct:.1f}% of the observations lie beyond 1.5×IQR "
            f"[{_fmt(stats['low_fence'])}, {_fmt(stats['high_fence'])}]; winsorising them preserves "
            "every row while removing their leverage on downstream models.",
        )

    if missing_pct > 0:
        strategy = "median"
        rationale = (
            f"{stats['missing']} empty cells ({missing_pct:.2f}%). "
            f"The median ({_fmt(stats['median'])}) is used because it is unaffected by the tails "
            f"(skew = {skew:+.2f})."
        )
        if abs(skew) < 0.5 and stats["outliers"] == 0:
            strategy = "mean"
            rationale = (
                f"{stats['missing']} empty cells ({missing_pct:.2f}%). The distribution is "
                f"approximately symmetric (skew = {skew:+.2f}, 0 outliers), so the mean "
                f"({_fmt(stats['mean'])}) is the unbiased estimate to fill with."
            )
        return ("impute_scale", {"strategy": strategy, "method": "standard"}, rationale)

    if unique <= 3:
        return (
            "drop",
            {},
            f"Only {unique} distinct value(s) across {stats['count']} rows — near-zero variance "
            "gives models no room to split on this feature.",
        )

    return (
        "none",
        {},
        f"Well-behaved feature: no missing values, {outliers_pct:.1f}% outliers inside the "
        f"1.5×IQR fences and skew = {skew:+.2f} (threshold ±{settings.skew_threshold}). "
        "No transformation is justified.",
    )


def _recommend_categorical(stats: dict[str, Any], kind: str) -> tuple[str, dict[str, Any], str]:
    missing_pct = stats["missing_pct"]
    unique = stats["unique"]
    top_pct = stats["top_pct"]
    total = stats["count"] or 1

    if kind == KIND_TEXT:
        return (
            "drop",
            {},
            f"Free-text column (average length {stats['avg_length']:.0f} characters, up to "
            f"{stats['max_length']}). Text needs NLP vectorisation, which is out of scope for "
            "tabular cleaning — dropping it avoids feeding noise into the pipeline.",
        )

    if kind == KIND_IDENTIFIER:
        return (
            "drop",
            {},
            f"Identifier-like column: {unique} distinct values over {total} rows "
            f"({unique / total * 100:.0f}% unique). It identifies rows instead of describing them, "
            "so it must not reach a model.",
        )

    if unique <= 1:
        return (
            "drop",
            {},
            "Every row carries the same category (n_unique = 1) — a constant column has zero "
            "informational value.",
        )

    if missing_pct >= settings.missing_high_threshold * 100:
        return (
            "drop",
            {},
            f"{missing_pct:.1f}% of the cells are empty — above the "
            f"{settings.missing_high_threshold * 100:.0f}% sparsity limit.",
        )

    if unique > settings.high_cardinality_absolute or unique / total > settings.high_cardinality_ratio:
        return (
            "frequency_encode",
            {"strategy": "most_frequent"},
            f"{unique} distinct categories over {total} rows would explode into "
            f"{unique} one-hot columns (high-cardinality limit: "
            f"{settings.high_cardinality_absolute}). Frequency encoding keeps a single column and "
            "the rarest categories naturally map close to 0.",
        )

    parts: list[str] = []
    if missing_pct > 0:
        parts.append(f"{stats['missing']} cells are empty ({missing_pct:.2f}%)")
    if stats["rare_categories"] > 0:
        parts.append(
            f"{stats['rare_categories']} categories appear in less than "
            f"{settings.rare_category_threshold * 100:.0f}% of rows "
            f"({stats['rare_pct']:.2f}% of all values combined)"
        )
    if not parts:
        parts.append(
            f"the column is clean ({unique} categories, top one “{stats['top']}” covers "
            f"{top_pct:.1f}%) but remains categorical"
        )
    return (
        "encode",
        {"strategy": "most_frequent", "min_frequency": "0.01"},
        "; ".join(parts).capitalize()
        + ". One-hot encoding gives linear and distance-based models a neutral, unordered "
        "representation, with rare levels merged into “Other” so they cannot overfit.",
    )


def _recommend_boolean(stats: dict[str, Any]) -> tuple[str, dict[str, Any], str]:
    if stats["missing"] > 0:
        return (
            "impute",
            {"strategy": "most_frequent", "fill_value": "Missing"},
            f"{stats['missing']} empty cells ({stats['missing_pct']:.2f}%). The mode "
            f"(“{stats['top']}”, {stats['top_pct']:.1f}% of rows) is the only estimate that keeps "
            "the column binary.",
        )
    return (
        "none",
        {},
        f"Binary column already usable as 0/1 with no missing values "
        f"({stats['top']} covers {stats['top_pct']:.1f}% of rows).",
    )


def _recommend_datetime(stats: dict[str, Any]) -> tuple[str, dict[str, Any], str]:
    if stats["unique"] <= 1:
        return (
            "drop",
            {},
            "All rows share the same timestamp (n_unique = 1), so the column is constant.",
        )
    missing = (
        f"{stats['missing']} timestamps are missing ({stats['missing_pct']:.2f}%) and will be "
        "filled with the mode before decomposition. "
        if stats["missing"] > 0
        else ""
    )
    span = (
        f"The series covers {stats['span_days']} days ({stats['min'][:10]} → {stats['max'][:10]}). "
        if stats["span_days"] is not None
        else ""
    )
    return (
        "datetime_expand",
        {"strategy": "most_frequent", "components": ["year", "month", "day", "dayofweek"]},
        missing
        + span
        + "A raw timestamp is not numerically meaningful for a model; splitting it into year / "
        "month / day / day-of-week exposes seasonality while keeping the original column out of "
        "the output.",
    )


# --------------------------------------------------------------------------- #
# Correlation (multi-column) pass
# --------------------------------------------------------------------------- #
def _correlation_map(frame: pd.DataFrame) -> dict[str, list[tuple[str, float]]]:
    numeric = frame.select_dtypes(include=[np.number])
    if numeric.shape[1] < 2:
        return {}
    corr = numeric.corr(method="pearson")
    result: dict[str, list[tuple[str, float]]] = {}
    columns = list(corr.columns)
    for i, left in enumerate(columns):
        partners: list[tuple[str, float]] = []
        for j, right in enumerate(columns):
            if i == j:
                continue
            value = corr.iloc[i, j]
            if pd.notna(value) and abs(float(value)) >= settings.correlation_threshold:
                partners.append((str(right), round(float(value), 4)))
        if partners:
            result[str(left)] = partners
    return result


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def analyze_dataset(
    frame: pd.DataFrame,
    *,
    target: str | None,
    learning_type: str | None,
    infinite_counts: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Produce the full anomaly breakdown + recommendations for a dataset."""
    infinite_counts = infinite_counts or {}
    kinds = detect_kinds(frame)
    correlations = _correlation_map(frame)
    total = len(frame)

    features: list[dict[str, Any]] = []
    severity_counter = {"high": 0, "medium": 0, "low": 0}
    flagged = 0

    for column in frame.columns:
        name = str(column)
        kind = kinds[name]
        series = frame[column]
        is_target = name == target
        anomalies: list[dict[str, Any]] = []

        if kind == KIND_NUMERIC:
            stats = _numeric_stats(series, infinite=infinite_counts.get(name, 0))
        elif kind == KIND_DATETIME:
            stats = _datetime_stats(series)
        else:
            stats = _categorical_stats(series)

        # ---------------- shared checks ------------------------------------ #
        if stats.get("missing", 0) > 0 and not is_target:
            severity = _severity_for_missing(stats["missing_pct"])
            anomalies.append(
                _anomaly(
                    "missing_values",
                    severity,
                    f"{stats['missing']} cells · {stats['missing_pct']:.2f}%",
                    "Empty cells block every scikit-learn estimator.",
                    f"{stats['missing']} of {total} rows ({stats['missing_pct']:.2f}%) have no value "
                    f"for `{name}`. Estimators like `StandardScaler`/`LogisticRegression` raise on "
                    "NaN, so the gap must be filled — the strategy is chosen from the shape of the "
                    "observed values (mean vs median vs mode).",
                )
            )

        if stats.get("infinite", 0) > 0:
            anomalies.append(
                _anomaly(
                    "infinite_values",
                    "high",
                    f"{stats['infinite']} ±∞ values",
                    "Infinity was converted to missing at import time.",
                    f"{stats['infinite']} cells contained ±∞ (typically a 0-division). They were "
                    "replaced by missing values during import because infinities break scaling and "
                    "correlation computations.",
                )
            )

        # ---------------- kind-specific checks ------------------------------ #
        if kind in (KIND_NUMERIC,):
            stats_block = stats
            if stats["count"] > 0 and stats["unique"] <= 1:
                anomalies.append(
                    _anomaly(
                        "constant_feature",
                        "high",
                        "n_unique = 1",
                        "Zero variance — the feature never changes.",
                        f"Only one distinct value exists across {stats['count']} observations, so "
                        "variance = 0: no split, distance or coefficient can ever be driven by it.",
                    )
                )
            if stats["outliers"] > 0:
                severity = _severity_for_outliers(stats["outliers_pct"])
                anomalies.append(
                    _anomaly(
                        "outliers",
                        severity,
                        f"{stats['outliers']} values · {stats['outliers_pct']:.2f}%",
                        f"Beyond the fences [{_fmt(stats['low_fence'])}, {_fmt(stats['high_fence'])}].",
                        f"Tukey fences: Q1 = {_fmt(stats['q1'])}, Q3 = {_fmt(stats['q3'])}, "
                        f"IQR = {_fmt(stats['iqr'])} → fences at Q1 − 1.5·IQR = "
                        f"{_fmt(stats['low_fence'])} and Q3 + 1.5·IQR = {_fmt(stats['high_fence'])}. "
                        f"{stats['outliers']} values ({stats['outliers_pct']:.2f}%) fall outside and "
                        "would pull the mean and any distance metric towards them.",
                    )
                )
            skew = stats.get("skew")
            if skew is not None and abs(skew) > settings.skew_threshold:
                direction = "right" if skew > 0 else "left"
                severity = "medium" if abs(skew) > 2 * settings.skew_threshold else "low"
                anomalies.append(
                    _anomaly(
                        "skewness",
                        severity,
                        f"skew = {skew:+.2f}",
                        f"Strongly {direction}-skewed distribution.",
                        f"Fisher skewness = {skew:+.2f} (threshold ±{settings.skew_threshold}) with "
                        f"mean {_fmt(stats['mean'])} vs median {_fmt(stats['median'])}. Skewed "
                        "features violate the homoscedasticity assumption of linear models and "
                        "distort gradient descent — a log1p or a robust scaler corrects it.",
                    )
                )
            if stats["count"] > 0 and stats["unique"] <= 3 and stats["unique"] > 1:
                anomalies.append(
                    _anomaly(
                        "near_zero_variance",
                        "medium",
                        f"n_unique = {stats['unique']}",
                        "Almost constant feature.",
                        f"Only {stats['unique']} distinct values over {stats['count']} rows: the "
                        "information content is close to zero and the feature mostly adds noise.",
                    )
                )
            zeros_pct = (stats["zeros"] / stats["count"] * 100) if stats["count"] else 0.0
            if zeros_pct >= 60:
                anomalies.append(
                    _anomaly(
                        "zero_inflation",
                        "low",
                        f"{zeros_pct:.1f}% zeros",
                        "Most rows are zero.",
                        f"{stats['zeros']} of {stats['count']} values are exactly 0 "
                        f"({zeros_pct:.1f}%). Zero-inflated features behave like a two-part "
                        "distribution and often deserve a separate “is zero” indicator.",
                    )
                )
            if name in correlations:
                partner, coefficient = max(correlations[name], key=lambda item: abs(item[1]))
                anomalies.append(
                    _anomaly(
                        "multicollinearity",
                        "medium" if abs(coefficient) < 0.99 else "high",
                        f"r = {coefficient:+.3f} with `{partner}`",
                        "Near-duplicate linear relationship.",
                        f"Pearson r({name}, {partner}) = {coefficient:+.3f} exceeds the "
                        f"±{settings.correlation_threshold} threshold: the two columns carry "
                        "almost identical information, which inflates variance inflation factors "
                        "and makes model coefficients unstable.",
                    )
                )

        elif kind in (KIND_CATEGORICAL, KIND_IDENTIFIER, KIND_TEXT):
            stats_block = stats
            if stats["count"] > 0 and stats["unique"] <= 1:
                anomalies.append(
                    _anomaly(
                        "constant_feature",
                        "high",
                        "n_unique = 1",
                        "Single category everywhere.",
                        f"All {stats['count']} rows hold the value “{stats['top']}”: the column "
                        "cannot discriminate anything.",
                    )
                )
            elif stats["count"] > 0:
                if (
                    stats["unique"] > settings.high_cardinality_absolute
                    or stats["unique"] / stats["count"] > settings.high_cardinality_ratio
                ):
                    severity = "high" if stats["unique"] > 100 else "medium"
                    anomalies.append(
                        _anomaly(
                            "high_cardinality",
                            severity,
                            f"{stats['unique']} levels",
                            "Too many categories for one-hot encoding.",
                            f"{stats['unique']} distinct values over {stats['count']} rows "
                            f"({stats['unique'] / stats['count'] * 100:.0f}%) breaches the "
                            f"cardinality budget ({settings.high_cardinality_absolute} levels / "
                            f"{settings.high_cardinality_ratio * 100:.0f}% of rows): one-hot "
                            "encoding would create that many columns and overfit on rare levels.",
                        )
                    )
                if stats["rare_categories"] > 0:
                    severity = "medium" if stats["rare_pct"] >= 1 else "low"
                    anomalies.append(
                        _anomaly(
                            "rare_categories",
                            severity,
                            f"{stats['rare_categories']} rare levels",
                            f"{stats['rare_pct']:.2f}% of rows in total.",
                            f"{stats['rare_categories']} categories occur in fewer than "
                            f"{settings.rare_category_threshold * 100:.0f}% of rows each "
                            f"({stats['rare_pct']:.2f}% of all values). Rare levels split on noise "
                            "and let trees memorise individual rows.",
                        )
                    )
                if stats["top_pct"] >= 95:
                    anomalies.append(
                        _anomaly(
                            "class_imbalance",
                            "low",
                            f"“{stats['top']}” = {stats['top_pct']:.1f}%",
                            "One category dominates the column.",
                            f"The mode “{stats['top']}” covers {stats['top_pct']:.1f}% of rows, "
                            "leaving very little variance for the remaining categories.",
                        )
                    )
                if kind == KIND_TEXT:
                    anomalies.append(
                        _anomaly(
                            "free_text",
                            "high",
                            f"avg {stats['avg_length']:.0f} chars",
                            "Unstructured text column.",
                            f"Average length {stats['avg_length']:.0f} characters (max "
                            f"{stats['max_length']}) with {stats['unique']} unique strings: this is "
                            "free text, which requires NLP vectorisation rather than tabular "
                            "encoding.",
                        )
                    )
                if kind == KIND_IDENTIFIER:
                    anomalies.append(
                        _anomaly(
                            "identifier",
                            "high",
                            f"{stats['unique'] / stats['count'] * 100:.0f}% unique",
                            "Row identifier, not a feature.",
                            f"{stats['unique']} of {stats['count']} values are distinct "
                            f"({stats['unique'] / stats['count'] * 100:.0f}%), so the column "
                            "identifies rows instead of describing them.",
                        )
                    )

        elif kind == KIND_BOOLEAN:
            stats_block = stats
            if stats["top_pct"] >= 95 and stats["count"] > 0:
                anomalies.append(
                    _anomaly(
                        "class_imbalance",
                        "low",
                        f"“{stats['top']}” = {stats['top_pct']:.1f}%",
                        "Heavily skewed flag.",
                        f"One value covers {stats['top_pct']:.1f}% of rows, so the flag is almost "
                        "constant.",
                    )
                )

        elif kind == KIND_DATETIME:
            stats_block = stats
            if stats.get("unique", 0) <= 1 and stats.get("count", 0) > 0:
                anomalies.append(
                    _anomaly(
                        "constant_feature",
                        "high",
                        "n_unique = 1",
                        "Same timestamp everywhere.",
                        "Every row holds the same date, so decomposing it yields constant parts.",
                    )
                )

        else:  # pragma: no cover - defensive
            stats_block = stats

        # ---------------- recommendation ------------------------------------ #
        if is_target:
            recommendation = {
                "action": "none",
                "label": "Target — never transformed",
                "params": {},
                "rationale": (
                    f"`{name}` is the target: it is excluded from every fitted transformer so the "
                    "label can never leak into the features. Rows with an empty target are removed "
                    "before the train/test split instead."
                ),
            }
        elif kind == KIND_NUMERIC:
            action, params, rationale = _recommend_numeric(stats, kind)
            recommendation = {
                "action": action,
                "label": action_catalog.action_label(action),
                "params": params,
                "rationale": rationale,
            }
        elif kind in (KIND_CATEGORICAL, KIND_IDENTIFIER, KIND_TEXT):
            action, params, rationale = _recommend_categorical(stats, kind)
            recommendation = {
                "action": action,
                "label": action_catalog.action_label(action),
                "params": params,
                "rationale": rationale,
            }
        elif kind == KIND_BOOLEAN:
            action, params, rationale = _recommend_boolean(stats)
            recommendation = {
                "action": action,
                "label": action_catalog.action_label(action),
                "params": params,
                "rationale": rationale,
            }
        else:
            action, params, rationale = _recommend_datetime(stats)
            recommendation = {
                "action": action,
                "label": action_catalog.action_label(action),
                "params": params,
                "rationale": rationale,
            }

        # ---------------- health score -------------------------------------- #
        penalties = {"high": 28, "medium": 14, "low": 5}
        health = 100 - sum(penalties[item["severity"]] for item in anomalies)
        health = int(max(5, min(100, health)))

        for item in anomalies:
            severity_counter[item["severity"]] += 1
        if anomalies:
            flagged += 1

        features.append(
            {
                "name": name,
                "kind": kind,
                "role": "target" if is_target else "feature",
                "health_score": health,
                "stats": stats_block,
                "anomalies": anomalies,
                "recommendation": recommendation,
                "available_actions": [] if is_target else action_catalog.available_actions(kind),
                "decision": {
                    "action": recommendation["action"],
                    "params": dict(recommendation.get("params", {})),
                    "status": "target" if is_target else "recommended",
                },
            }
        )

    # ------------------------- dataset-level findings ------------------------ #
    dataset_findings: list[dict[str, Any]] = []
    duplicate_rows = int(frame.duplicated().sum())
    if duplicate_rows > 0:
        dataset_findings.append(
            _anomaly(
                "duplicate_rows",
                "medium",
                f"{duplicate_rows} rows · {duplicate_rows / total * 100:.2f}%",
                "Exact duplicate observations.",
                f"{duplicate_rows} of {total} rows ({duplicate_rows / total * 100:.2f}%) are "
                "byte-for-byte copies of another row. Duplicates leak across a random train/test "
                "split (the copy lands in both sides) and bias metrics upwards, so they are "
                "removed before splitting.",
            )
        )

    complete = int((~frame.isna().any(axis=1)).sum())
    if total and complete / total < 0.5:
        dataset_findings.append(
            _anomaly(
                "sparse_rows",
                "medium",
                f"{complete / total * 100:.1f}% complete rows",
                "Most rows contain at least one missing value.",
                f"Only {complete} of {total} rows ({complete / total * 100:.1f}%) are complete; "
                "row-wise deletion would therefore throw away more than half the dataset, which is "
                "why column-wise imputation is preferred.",
            )
        )

    if learning_type == "supervised" and target and target in frame.columns:
        target_missing = int(frame[target].isna().sum())
        if target_missing > 0:
            dataset_findings.append(
                _anomaly(
                    "missing_target",
                    "high",
                    f"{target_missing} rows",
                    "Observations without a label.",
                    f"{target_missing} rows ({target_missing / total * 100:.2f}%) have no value for "
                    f"the target `{target}`. Those rows cannot be used for supervised learning and "
                    "are dropped **before** the train/test split so the split stays stratified.",
                )
            )

    summary = {
        "features_total": len(features),
        "features_flagged": flagged,
        "features_clean": len(features) - flagged,
        "high": severity_counter["high"],
        "medium": severity_counter["medium"],
        "low": severity_counter["low"],
        "dataset_findings": len(dataset_findings),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }

    return {
        "summary": summary,
        "dataset_findings": dataset_findings,
        "features": features,
        "thresholds": {
            "missing_high_pct": settings.missing_high_threshold * 100,
            "missing_medium_pct": settings.missing_medium_threshold * 100,
            "outlier_high_pct": settings.outlier_high_threshold * 100,
            "outlier_medium_pct": settings.outlier_medium_threshold * 100,
            "skew": settings.skew_threshold,
            "correlation": settings.correlation_threshold,
            "rare_category_pct": settings.rare_category_threshold * 100,
            "high_cardinality": settings.high_cardinality_absolute,
        },
    }
