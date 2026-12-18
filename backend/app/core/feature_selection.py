"""Feature selection — the three foundational families (filter · wrapper · embedded).

This module scores every *candidate feature column* (all columns except the
target) against one target variable and returns a uniform payload that the API
serialises and the UI charts::

    {"features": [{feature, kind, score, kept, rank, detail, ...}, ...],
     "kept": [...], "dropped": [...], "summary": {...}, "warnings": [...]}

Design notes
------------
* **One float matrix column per original feature.** Categorical columns are
  ordinal-encoded and every column is imputed (median / mode) *before* any
  metric runs, so Pearson, χ², mutual information and the model-based methods
  all see exactly the same rows. That one-to-one column mapping is also what
  lets forward/backward/RFE speak in original feature names instead of
  one-hot fragment names.
* **Scores are comparable.** Filter and embedded scores are normalised to
  [0, 1] so a single threshold slider works for every metric (|r|,
  Cramér's V, normalised mutual information, relative importances).
* **Wrapper methods evaluate on a held-out split.** Features are ranked by
  *validation* score and any standardisation is fitted on the training rows
  only — the same leakage discipline as the rest of the application.
* **Everything is seeded** with ``settings.random_state`` so re-running a
  selection reproduces it exactly.

Public entry points
-------------------
``resolve_task(series, kind)``   suggest classification vs. regression
``run_feature_selection(...)``   dispatch to filter / wrapper / embedded
"""

from __future__ import annotations

import math
import time
from typing import Any, Callable

import numpy as np
import pandas as pd
import sklearn
from scipy import stats
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.feature_selection import mutual_info_classif, mutual_info_regression
from sklearn.linear_model import Lasso, LogisticRegression, Ridge
from sklearn.model_selection import train_test_split

from ..config import settings
from ..errors import DataError, PayloadError
from .kinds import (
    KIND_BOOLEAN,
    KIND_CATEGORICAL,
    KIND_DATETIME,
    KIND_IDENTIFIER,
    KIND_NUMERIC,
    KIND_TEXT,
    detect_kind,
    detect_kinds,
)


def _sklearn_at_least(major: int, minor: int) -> bool:
    """True for sklearn ≥ (major, minor); unknown/dev builds assume modern API.

    sklearn 1.8 deprecated ``penalty`` (removed in 1.10) in favour of
    ``l1_ratio``, so the L1 constructor below has to speak both dialects.
    """
    parts = sklearn.__version__.split(".")
    try:
        return (int(parts[0]), int(parts[1])) >= (major, minor)
    except (ValueError, IndexError):
        return True

# --------------------------------------------------------------------------- #
# Tuning constants.
#
# They live at module level on purpose: `Settings` holds cross-cutting app
# config, while these are algorithm-internal budgets that only this module
# reads.
# --------------------------------------------------------------------------- #
# Kinds whose values can be scored at all (datetime / text / id cannot).
SCORABLE_KINDS = frozenset({KIND_NUMERIC, KIND_CATEGORICAL, KIND_BOOLEAN})

# A selection needs a handful of rows per class for a holdout split to mean
# anything.
MIN_LABELLED_ROWS = 20

# Row budget when building the scoring matrix for a *filter* run — Pearson and
# χ² are vectorised and stay accurate on a large random sample, while the
# matrix itself would otherwise blow up memory on a 500-column wide table.
SCORING_MAX_ROWS = 100_000

# Mutual information uses a k-nearest-neighbour estimator whose cost grows
# quickly with n — score at most this many rows.
MI_MAX_ROWS = 10_000

# Wrapper/embedded fits are repeated dozens of times inside one request, so
# they get a smaller row budget than the filter methods.
MODEL_MAX_ROWS = 5_000

# Hard stop on model fits executed by one greedy search (forward/backward/RFE).
MAX_EVALUATIONS = 600

# Trees per forest. Deliberately small: the wrapper fits hundreds of forests
# per request, and 60 trees already rank features reliably.
FOREST_TREES = 60

# Human-readable reasons for columns that cannot be scored at all.
_EXCLUDED_REASONS = {
    KIND_DATETIME: "datetime columns are not directly scorable — derive numeric features first",
    KIND_TEXT: "free-text columns need NLP encoding before they can be scored",
    KIND_IDENTIFIER: "identifier columns are row keys — they carry no signal",
}


# --------------------------------------------------------------------------- #
# Small shared helpers
# --------------------------------------------------------------------------- #
def resolve_task(series: pd.Series, kind: str) -> str:
    """Suggest ``classification`` vs ``regression`` for a target column.

    Mirrors the Import-page rule (`configure_dataset`) so the wizard and the
    global configuration can never disagree: a numeric target with more than
    20 distinct values is treated as continuous, everything else as labels.
    """
    if kind == KIND_NUMERIC and int(series.nunique(dropna=True)) > 20:
        return "regression"
    return "classification"


def _entropy_nats(counts: np.ndarray) -> float:
    """Shannon entropy in nats (natural log — the unit sklearn's MI uses)."""
    counts = np.asarray(counts, dtype=float)
    counts = counts[counts > 0]
    if counts.size == 0:
        return 0.0
    return float(stats.entropy(counts))


def _standardised(matrix: pd.DataFrame) -> pd.DataFrame:
    """Zero-mean / unit-variance columns (constant columns stay at 0).

    Linear models (LogisticRegression, Lasso, Ridge) compare coefficients only
    fairly when the inputs share a scale — a raw ``|coef|`` ranking would otherwise
    be an inverse-scale ranking. Tree models do not need this.
    """
    mean = matrix.mean()
    std = matrix.std(ddof=0).replace(0.0, np.nan).fillna(1.0)
    return (matrix - mean) / std


def _logistic_l1(random_state: int) -> LogisticRegression:
    """L1-penalised logistic regression that speaks both sklearn dialects.

    * **≥ 1.8** — ``penalty`` is deprecated: use ``l1_ratio=1`` with ``saga``
      (the only solver that supports L1 *and* multiclass — ``liblinear``
      refuses ≥3 classes from 1.9 on).
    * **< 1.8** — ``l1_ratio`` is ignored unless ``penalty="elasticnet"``,
      so the classic ``penalty="l1"`` form is required there.
    """
    if _sklearn_at_least(1, 8):
        return LogisticRegression(l1_ratio=1, solver="saga", max_iter=3000, random_state=random_state)
    return LogisticRegression(penalty="l1", solver="saga", max_iter=3000, random_state=random_state)


def _make_estimator(estimator: str, task: str) -> Any:
    """Factory for the estimators used by the wrapper / embedded methods.

    ``n_jobs`` is left at its default (1) on purpose: these models are fitted
    hundreds of times per request inside a web worker, and a nested process
    pool per fit would thrash the server.
    """
    rs = settings.random_state
    if estimator == "random_forest":
        if task == "classification":
            return RandomForestClassifier(n_estimators=FOREST_TREES, random_state=rs)
        return RandomForestRegressor(n_estimators=FOREST_TREES, random_state=rs)
    if estimator == "linear":
        # Fast workhorse for the greedy searches (ms per fit). L2 is the
        # default penalty — never set `penalty` explicitly (deprecated in 1.8).
        if task == "classification":
            return LogisticRegression(max_iter=1000, random_state=rs)
        return Ridge(alpha=1.0)
    if estimator == "lasso":
        # L1 penalty: shrinks uninformative coefficients to exactly 0.
        if task == "classification":
            return _logistic_l1(rs)
        return Lasso(alpha=0.01, max_iter=10_000)
    if estimator == "ridge":
        # For classification "ridge" IS the default L2 logistic regression.
        if task == "classification":
            return LogisticRegression(max_iter=1000, random_state=rs)
        return Ridge(alpha=1.0)
    raise PayloadError(
        f"Unknown estimator `{estimator}`.",
        hint="Use one of: random_forest, linear, lasso, ridge.",
    )


def _make_scorer(metric: str, classes: np.ndarray | None) -> Callable[[np.ndarray, np.ndarray], float]:
    """Return ``scorer(y_true, y_pred) -> float`` with **higher = better**.

    RMSE is negated internally so the greedy loops can always *maximise*;
    the payload reports the metric-native value again via ``_native_value``.
    """
    from sklearn.metrics import (
        accuracy_score,
        f1_score,
        fbeta_score,
        mean_squared_error,
        r2_score,
    )

    if metric == "accuracy":
        return lambda true, pred: float(accuracy_score(true, pred))
    if metric == "f1":
        # `labels=classes` keeps the macro average comparable across subsets:
        # a class absent from one validation fold still counts (score 0).
        return lambda true, pred: float(
            f1_score(true, pred, average="macro", labels=classes, zero_division=0)
        )
    if metric == "f2":
        # F2 weights recall 4× higher than precision (β = 2).
        return lambda true, pred: float(
            fbeta_score(true, pred, beta=2, average="macro", labels=classes, zero_division=0)
        )
    if metric == "r2":
        return lambda true, pred: float(r2_score(true, pred))
    if metric == "rmse":
        # sqrt() instead of squared=False: that keyword was removed in 1.6.
        return lambda true, pred: float(-math.sqrt(mean_squared_error(true, pred)))
    raise PayloadError(
        f"Unknown evaluation metric `{metric}`.",
        hint="Use one of: accuracy, f1, f2, r2, rmse.",
    )


def _validate_metric_task(metric: str, task: str) -> None:
    """Classification metrics on a regression target (and vice versa) are a 422."""
    classification_only = {"accuracy", "f1", "f2"}
    regression_only = {"r2", "rmse"}
    if task == "classification" and metric in regression_only:
        raise PayloadError(
            f"`{metric}` is a regression metric but the target is treated as classification.",
            hint="Switch the metric to accuracy / F1 / F2, or re-run with task = regression.",
        )
    if task == "regression" and metric in classification_only:
        raise PayloadError(
            f"`{metric}` is a classification metric but the target is continuous.",
            hint="Switch the metric to R² / RMSE, or re-run with task = classification.",
        )


def _native_value(score: float, metric: str) -> float:
    """Convert an internal higher-is-better score back to the metric's own scale."""
    return -score if metric == "rmse" else score


# --------------------------------------------------------------------------- #
# Stage 1 — row/column preparation
# --------------------------------------------------------------------------- #
def _prepare(
    frame: pd.DataFrame, target: str, task: str
) -> tuple[pd.DataFrame, list[str], list[tuple[str, str]], dict[str, str], list[str]]:
    """Validate the request and split columns into scorable vs excluded.

    Returns ``(work, scorable, excluded, kinds, warnings)`` where ``work`` holds
    only rows with a usable target value.
    """
    if target not in frame.columns:
        raise DataError(
            f"Column `{target}` does not exist in this dataset.",
            hint="Pick the target on step 1 of the wizard.",
        )

    warnings: list[str] = []

    # Rows without a label can never be scored against Y.
    work = frame.loc[frame[target].notna()].copy()
    unlabelled = int(frame.shape[0] - work.shape[0])
    if unlabelled:
        warnings.append(
            f"{unlabelled} row(s) without a target value were ignored while scoring."
        )

    if task == "regression":
        # A "numeric-looking" object column (e.g. "12.5 €") must become numbers
        # or the regression metrics cannot run.
        kind = detect_kind(frame[target], target)
        if kind not in (KIND_NUMERIC, KIND_BOOLEAN):
            raise DataError(
                f"A regression target must be numeric — `{target}` looks {kind}.",
                hint="Choose task = classification, or pick a continuous numeric target.",
            )
        work[target] = pd.to_numeric(work[target], errors="coerce")
        coerced_away = int(work[target].isna().sum())
        if coerced_away:
            warnings.append(
                f"{coerced_away} row(s) with a non-numeric target value were ignored."
            )
            work = work.loc[work[target].notna()]

    if len(work) < MIN_LABELLED_ROWS:
        raise PayloadError(
            f"Only {len(work)} labelled row(s) are usable — at least {MIN_LABELLED_ROWS} are needed.",
            hint="Clean the target column (or upload more data) before running a selection.",
        )

    if task == "classification":
        n_classes = int(work[target].nunique(dropna=True))
        if n_classes < 2:
            raise DataError(
                "The target has a single class — there is nothing to discriminate.",
                hint="Pick a target with at least two classes, or use task = regression.",
            )
        if n_classes > 100:
            raise DataError(
                f"The target has {n_classes} distinct values — too many for classification.",
                hint="Use task = regression for a continuous target, or choose another column.",
            )

    candidates = [str(column) for column in work.columns if str(column) != target]
    if len(candidates) < 2:
        raise PayloadError(
            "Feature selection needs at least two candidate columns besides the target.",
            hint="Upload a wider dataset or pick a different target.",
        )

    kinds = detect_kinds(work)
    scorable = [name for name in candidates if kinds.get(name) in SCORABLE_KINDS]
    excluded = [
        (name, _EXCLUDED_REASONS.get(kinds.get(name), "this column kind cannot be scored"))
        for name in candidates
        if kinds.get(name) not in SCORABLE_KINDS
    ]

    if not scorable:
        raise PayloadError(
            "No scorable feature column remains besides the target.",
            hint="Only datetime / text / identifier columns were found — derive numeric features first.",
        )
    if excluded:
        warnings.append(
            f"{len(excluded)} column(s) ({', '.join(name for name, _ in excluded[:4])}"
            f"{'…' if len(excluded) > 4 else ''}) cannot be scored and are reported as excluded."
        )

    return work, scorable, excluded, kinds, warnings


def _build_matrix(
    work: pd.DataFrame, scorable: list[str], kinds: dict[str, str]
) -> tuple[pd.DataFrame, dict[str, bool]]:
    """Build the float scoring matrix: one column per original feature.

    * numeric / boolean → kept as numbers (booleans become 0/1)
    * categorical       → ordinal codes (NaN preserved so it is imputed next)
    * missing values    → median for continuous columns, mode for discrete ones

    Ordinal encoding (rather than one-hot) is a deliberate trade-off: tree
    ensembles are invariant to the coding, and it keeps exactly one matrix
    column per original feature — which forward/backward/RFE require to report
    results in the user's column names.
    """
    columns: dict[str, pd.Series] = {}
    discrete: dict[str, bool] = {}

    for name in scorable:
        kind = kinds.get(name, KIND_CATEGORICAL)
        series = work[name]
        if kind in (KIND_NUMERIC, KIND_BOOLEAN):
            columns[name] = pd.to_numeric(series, errors="coerce").astype("float64")
            # Booleans have two levels — they behave as discrete values.
            discrete[name] = kind == KIND_BOOLEAN
        else:
            codes = pd.Series(
                pd.Categorical(series).codes, index=series.index, dtype="float64"
            ).replace(-1, np.nan)
            columns[name] = codes
            discrete[name] = True

    matrix = pd.DataFrame(columns, index=work.index)

    # Impute (analysis-only: this matrix never leaves this module, the exported
    # dataset keeps the user's original values untouched).
    for name in matrix.columns:
        if discrete[name]:
            mode = matrix[name].mode()
            fill = float(mode.iloc[0]) if not mode.empty else 0.0
        else:
            median = matrix[name].median()
            fill = float(median) if pd.notna(median) else 0.0
        if matrix[name].isna().any():
            matrix[name] = matrix[name].fillna(fill)

    return matrix, discrete


def _cap_rows(work: pd.DataFrame, cap: int, warnings: list[str]) -> pd.DataFrame:
    """Deterministically sub-sample to ``cap`` rows (fixed seed → reproducible)."""
    if len(work) <= cap:
        return work
    rng = np.random.default_rng(settings.random_state)
    positions = np.sort(rng.choice(len(work), cap, replace=False))
    warnings.append(
        f"Scored on a {cap}-row random sample of {len(work)} rows (fixed seed) for speed."
    )
    return work.iloc[positions]
# --------------------------------------------------------------------------- #
# Stage 2a — FILTER method: statistical scores per feature
#
# Every score is normalised to [0, 1] so one threshold slider is meaningful
# across metrics:  |Pearson r|,  Cramér's V (from χ²),  MI / H(y).
# --------------------------------------------------------------------------- #
def _pick_metric(requested: str, kind: str, task: str) -> tuple[str, str | None]:
    """Resolve the metric actually used for one feature.

    ``auto`` follows the textbook pairing (numeric → Pearson, categorical →
    χ²) and falls back to mutual information for a regression target. A forced
    metric always produces *something* — χ² on a regression target is the one
    genuinely undefined combination, so it degrades to mutual information with
    a note the UI surfaces.
    """
    if requested == "auto":
        if kind in (KIND_NUMERIC, KIND_BOOLEAN):
            return "pearson", None
        # χ² needs class labels; a continuous Y has none.
        return ("chi2" if task == "classification" else "mutual_info"), None
    if requested == "chi2" and task == "regression":
        return "mutual_info", "χ² needs a classification target — mutual information was used instead"
    return requested, None


def _pearson_score(x: pd.Series, y: np.ndarray) -> tuple[float, float, float, str]:
    """|Pearson r| ∈ [0, 1] plus the signed r and the p-value."""
    if int(x.nunique(dropna=True)) <= 1:
        return 0.0, 0.0, 1.0, "constant feature — no linear association measurable"
    r_value, p_value = stats.pearsonr(x.to_numpy(dtype=float), y)
    if not np.isfinite(r_value):
        return 0.0, 0.0, 1.0, "correlation undefined (zero variance)"
    detail = f"Pearson r = {r_value:+.3f} (|r| scored), p = {p_value:.3e}"
    return float(abs(r_value)), float(r_value), float(p_value), detail


def _chi2_score(x: pd.Series, y: pd.Series) -> tuple[float, float, float, str]:
    """χ² test of independence → Cramér's V ∈ [0, 1], the χ² statistic and p.

    A contingency table needs *categories* on both sides, so a numeric feature
    is quantile-binned first (the standard trick — and exactly what makes the
    test sensitive to non-linear monotonic associations too).
    """
    unique = int(x.nunique(dropna=True))
    if unique > 12:
        binned = pd.qcut(x, q=5, labels=False, duplicates="drop")
        how = "5 quantile bins"
    else:
        # Ordinal codes / low-cardinality numerics are used as-is.
        binned = np.rint(x.to_numpy(dtype=float))
        how = "observed categories"

    table = pd.crosstab(pd.Series(binned, index=x.index), y)
    if table.shape[0] < 2 or table.shape[1] < 2:
        return 0.0, 0.0, 1.0, f"degenerate contingency table ({how}) — no association measurable"

    chi2, p_value, dof, _expected = stats.chi2_contingency(table)
    n = float(table.to_numpy().sum())
    denominator = n * (min(table.shape) - 1)
    cramers_v = math.sqrt(chi2 / denominator) if denominator > 0 else 0.0
    cramers_v = float(min(cramers_v, 1.0))  # guard float round-up only
    detail = (
        f"χ² = {chi2:.2f} (df={dof}), p = {p_value:.3e} · Cramér's V = {cramers_v:.3f} [{how}]"
    )
    return cramers_v, float(chi2), float(p_value), detail


def _mutual_information_score(
    x: pd.Series,
    y: pd.Series,
    task: str,
    discrete: bool,
    h_y: float,
) -> tuple[float, float, str]:
    """Mutual information (nats) normalised by the target's entropy → [0, 1].

    ``MI(x; y) ≤ H(y)``, so dividing by ``H(y)`` yields a bounded, comparable
    relevance score. The kNN estimator is expensive on huge tables, hence the
    deterministic sub-sample inside.
    """
    if int(x.nunique(dropna=True)) <= 1:
        return 0.0, 0.0, "constant feature — no dependence measurable"

    x_values, y_values = x, y
    sampled = False
    if len(x) > MI_MAX_ROWS:
        rng = np.random.default_rng(settings.random_state)
        positions = np.sort(rng.choice(len(x), MI_MAX_ROWS, replace=False))
        x_values = x.iloc[positions]
        y_values = y.iloc[positions]
        sampled = True

    # sklearn's discrete estimator ignores labels seen only once. If EVERY
    # value is unique (e.g. an ordinal-encoded high-cardinality column), all
    # points would be dropped and the KDTree would receive an empty array —
    # estimate such a feature with the continuous estimator instead.
    if discrete and int(x_values.nunique()) >= len(x_values):
        discrete = False

    kwargs: dict[str, Any] = {
        "discrete_features": np.array([discrete]),
        "random_state": settings.random_state,
    }
    if task == "classification":
        # sklearn's MI needs non-negative integer codes for a discrete target.
        y_values = pd.factorize(y_values, sort=True)[0]
        mi = float(
            mutual_info_classif(
                x_values.to_numpy(dtype=float).reshape(-1, 1), y_values, **kwargs
            )[0]
        )
    else:
        mi = float(
            mutual_info_regression(
                x_values.to_numpy(dtype=float).reshape(-1, 1),
                y_values.to_numpy(dtype=float),
                **kwargs,
            )[0]
        )

    normalised = float(np.clip(mi / h_y, 0.0, 1.0)) if h_y > 0 else 0.0
    detail = f"MI = {mi:.4f} nats · normalised {normalised:.3f} (H(y) = {h_y:.3f} nats)"
    if sampled:
        detail += f" · kNN estimate on {MI_MAX_ROWS} rows"
    return normalised, mi, detail


def _run_filter(
    matrix: pd.DataFrame,
    y: pd.Series,
    kinds: dict[str, str],
    discrete: dict[str, bool],
    task: str,
    params: dict[str, Any],
    warnings: list[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Score every scorable feature, then keep by threshold or top-K."""
    requested = str(params.get("metric", "auto"))
    selection = str(params.get("selection", "threshold"))
    threshold = float(params.get("threshold", 0.05))
    top_k = int(params.get("top_k", 10))

    # --- target encodings needed by the individual metrics ----------------- #
    if task == "classification":
        y_codes = pd.factorize(y, sort=True)[0]
        h_y = _entropy_nats(np.bincount(y_codes))
        y_numeric = y_codes.astype(float)  # Pearson on label-encoded classes
    else:
        y_numeric = y.to_numpy(dtype=float)
        # Regression has no class labels: bound MI by the entropy of Y
        # discretised into deciles (heuristic upper bound, keeps scores in [0,1]).
        deciles = pd.qcut(y, q=min(10, int(y.nunique())), labels=False, duplicates="drop")
        h_y = _entropy_nats(np.bincount(pd.Series(deciles).fillna(0).to_numpy(dtype=int)))

    records: list[dict[str, Any]] = []
    metrics_used: set[str] = set()

    for name in matrix.columns:
        kind = kinds.get(name, KIND_CATEGORICAL)
        used, fallback_note = _pick_metric(requested, kind, task)
        metrics_used.add(used)
        x = matrix[name]
        note = fallback_note

        if used == "pearson":
            score, raw, p_value, detail = _pearson_score(x, y_numeric)
            if kind == KIND_CATEGORICAL and requested == "pearson":
                note = note or "Pearson computed on ordinal-encoded categories"
        elif used == "chi2":
            score, raw, p_value, detail = _chi2_score(x, y)
            if kind in (KIND_NUMERIC, KIND_BOOLEAN):
                note = note or "χ² computed on quantile-binned values"
        else:  # mutual_info
            # Categorical / boolean columns enter the estimator as discrete
            # labels; numeric columns are estimated with the kNN (continuous)
            # estimator — passing the real flag from _build_matrix keeps the
            # estimator from dropping every sample of an all-unique column.
            score, raw, detail = _mutual_information_score(
                x, y, task, discrete=discrete.get(name, True), h_y=h_y
            )
            p_value = None

        if note:
            detail = f"{detail} · {note}"

        records.append(
            {
                "feature": name,
                "kind": kind,
                "eligible": True,
                "metric": used,
                "score": round(float(score), 6),
                "raw": round(float(raw), 6) if raw is not None else None,
                "p_value": float(p_value) if p_value is not None else None,
                "detail": detail,
                "kept": False,  # filled in by _apply_selection below
                "rank": None,
                "reason": None,
            }
        )

    _apply_selection(records, selection, threshold, top_k)

    extras: dict[str, Any] = {
        "metric": requested,
        "metrics_used": sorted(metrics_used),
        "selection": selection,
        "threshold": threshold if selection == "threshold" else None,
        "top_k": top_k if selection == "topk" else None,
        "score_semantics": (
            "Relevance score in [0, 1]: |Pearson r|, Cramér's V (χ²) or mutual information "
            "normalised by H(y) — higher means more relevant to the target."
        ),
    }
    return records, extras


def _apply_selection(
    records: list[dict[str, Any]], selection: str, threshold: float, top_k: int
) -> None:
    """Mark each eligible record as kept/dropped (threshold or top-K)."""
    if not records:
        return
    if selection == "topk":
        ranked = sorted(records, key=lambda r: (-r["score"], r["feature"]))
        keep = {record["feature"] for record in ranked[:top_k]}
    else:
        keep = {record["feature"] for record in records if record["score"] >= threshold}
    for record in records:
        record["kept"] = record["feature"] in keep
# --------------------------------------------------------------------------- #
# Stage 2b — EMBEDDED method: model-integrated importances (one fit)
# --------------------------------------------------------------------------- #
def _extract_importances(estimator: Any, columns: list[str]) -> dict[str, float]:
    """Pull per-feature weights out of a fitted model.

    * tree ensembles → ``feature_importances_`` (impurity-based, sums to 1)
    * linear models  → ``|coef_|`` (mean across classes for multi-class
      LogisticRegression), standardised inputs make them comparable
    """
    if hasattr(estimator, "feature_importances_"):
        values = np.asarray(estimator.feature_importances_, dtype=float)
    else:
        coef = np.abs(np.asarray(estimator.coef_, dtype=float))
        values = coef.mean(axis=0) if coef.ndim > 1 else coef
    return {name: float(value) for name, value in zip(columns, values)}


def _run_embedded(
    matrix: pd.DataFrame,
    y: pd.Series,
    task: str,
    params: dict[str, Any],
    warnings: list[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fit ONE model on the full feature set and rank by its internal weights."""
    estimator_name = str(params.get("estimator", "random_forest"))
    selection = str(params.get("selection", "threshold"))
    threshold = float(params.get("threshold", 0.02))
    top_k = int(params.get("top_k", 10))

    # Linear families need a shared scale for |coef| to be comparable; the
    # scale is computed on the same rows the model is fitted on (there is no
    # holdout evaluation here — this is a ranking, not a performance claim).
    # Rows were already capped to MODEL_MAX_ROWS by the dispatcher.
    use_scaled = estimator_name in ("lasso", "ridge")
    frame = _standardised(matrix) if use_scaled else matrix

    y_codes = (
        pd.factorize(y.loc[frame.index], sort=True)[0]
        if task == "classification"
        else y.loc[frame.index].to_numpy(dtype=float)
    )
    estimator = _make_estimator(estimator_name, task)
    estimator.fit(frame.to_numpy(dtype=float), y_codes)

    raw_importances = _extract_importances(estimator, list(frame.columns))
    total = float(sum(abs(value) for value in raw_importances.values()))
    # Normalise to a share of the total so `importance > 0.02` means the same
    # thing for a forest, Lasso and Ridge.
    relative = {
        name: (abs(value) / total if total > 0 else 0.0)
        for name, value in raw_importances.items()
    }

    records: list[dict[str, Any]] = []
    model_label = estimator.__class__.__name__
    weight_kind = "impurity importance" if hasattr(estimator, "feature_importances_") else "|coefficient|"

    for name in matrix.columns:
        raw_value = raw_importances.get(name, 0.0)
        rel_value = relative.get(name, 0.0)
        records.append(
            {
                "feature": name,
                "kind": None,          # filled by the assembler
                "eligible": True,
                "metric": estimator_name,
                "score": round(float(rel_value), 6),
                "raw": round(float(raw_value), 6),
                "p_value": None,
                "detail": (
                    f"{model_label} {weight_kind} = {raw_value:.5f} "
                    f"({rel_value:.3f} of the total)"
                ),
                "kept": False,
                "rank": None,
                "reason": None,
            }
        )

    if total == 0:
        warnings.append(
            "Every importance is 0 (the model shrank all weights away) — no feature can pass "
            "the threshold; switch to top-K or to the Random Forest estimator."
        )

    _apply_selection(records, selection, threshold, top_k)

    extras: dict[str, Any] = {
        "metric": "importance",
        "estimator": estimator_name,
        "model": model_label,
        "selection": selection,
        "threshold": threshold if selection == "threshold" else None,
        "top_k": top_k if selection == "topk" else None,
        "score_semantics": (
            "Relative model importance in [0, 1] (share of the total weight): Random-Forest "
            "impurity importance or |standardised coefficient| — higher means the model relies "
            "on the feature more."
        ),
    }
    return records, extras
# --------------------------------------------------------------------------- #
# Stage 2c — WRAPPER method: greedy / recursive search over feature subsets
#
# All three strategies share one protocol:
#   * an 80/20 holdout split (stratified when possible), seeded,
#   * standardisation fitted on the TRAIN rows only (leakage-safe),
#   * a scorer where higher = better, evaluated on the VALIDATION rows,
#   * a `history` of every accepted step so the UI can chart the trajectory.
# --------------------------------------------------------------------------- #
def _wrapper_factory(
    matrix: pd.DataFrame,
    y: pd.Series,
    task: str,
    metric: str,
    estimator_name: str,
    warnings: list[str],
) -> tuple[Callable[[list[str]], float], np.ndarray, np.ndarray, list[str], np.ndarray]:
    """Build ``fit_score(columns) -> validation score`` plus bookkeeping data.

    Returns ``(fit_score, y_train, y_valid, classes, history_baseline)`` where
    ``fit_score`` trains a fresh estimator on the given subset, predicts the
    held-out rows and returns the metric (higher = better).
    """
    if len(matrix) > MODEL_MAX_ROWS:
        matrix = _cap_rows(matrix, MODEL_MAX_ROWS, warnings)
        y = y.loc[matrix.index]

    if task == "classification":
        y_codes = pd.factorize(y, sort=True)[0]
        classes = np.unique(y_codes)
    else:
        y_codes = y.to_numpy(dtype=float)
        classes = np.array([], dtype=int)

    stratify = None
    if task == "classification":
        counts = np.bincount(y_codes)
        n_test = int(round(len(matrix) * settings.test_size))
        if counts.min() >= 2 and n_test >= len(counts):
            stratify = y_codes

    x_train, x_valid, y_train, y_valid = train_test_split(
        matrix,
        y_codes,
        test_size=settings.test_size,
        random_state=settings.random_state,
        stratify=stratify,
    )

    # Linear models read the scaled frames, forests read the raw ones — both
    # views are derived from the same split, and the scale comes from train.
    linear = estimator_name == "linear"
    if linear:
        mean = x_train.mean()
        std = x_train.std(ddof=0).replace(0.0, np.nan).fillna(1.0)
        train_view = (x_train - mean) / std
        valid_view = (x_valid - mean) / std
    else:
        train_view, valid_view = x_train, x_valid

    scorer = _make_scorer(metric, classes)

    def fit_score(columns: list[str]) -> float:
        estimator = _make_estimator(estimator_name, task)
        estimator.fit(train_view[columns].to_numpy(dtype=float), y_train)
        predictions = estimator.predict(valid_view[columns].to_numpy(dtype=float))
        return scorer(y_valid, predictions)

    return fit_score, y_train, y_valid, classes, np.array([])


def _constant_baseline(
    y_train: np.ndarray, y_valid: np.ndarray, task: str, metric: str, classes: np.ndarray
) -> float:
    """Score of the null model (predict the train-set majority / mean).

    Forward selection starts from 0 features, so this is the honest reference
    point: a feature must beat "no features at all".
    """
    scorer = _make_scorer(metric, classes if classes.size else None)
    if task == "classification":
        values, counts = np.unique(y_train, return_counts=True)
        constant = values[np.argmax(counts)]
    else:
        constant = float(np.mean(y_train))
    predictions = np.full_like(y_valid, constant)
    return scorer(y_valid, predictions)


def _run_wrapper(
    matrix: pd.DataFrame,
    y: pd.Series,
    task: str,
    params: dict[str, Any],
    warnings: list[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Forward / backward / RFE feature selection on a held-out split."""
    strategy = str(params.get("strategy", "forward"))
    metric = str(params.get("metric", "accuracy"))
    estimator_name = str(params.get("estimator", "random_forest"))
    target_k = int(params.get("n_features", 10))
    min_improvement = float(params.get("min_improvement", 0.001))
    max_steps = int(params.get("max_steps", 40))

    _validate_metric_task(metric, task)
    if strategy not in ("forward", "backward", "rfe"):
        raise PayloadError(
            f"Unknown wrapper strategy `{strategy}`.",
            hint="Use one of: forward, backward, rfe.",
        )

    all_columns = list(matrix.columns)
    target_k = max(1, min(target_k, len(all_columns)))

    fit_score, y_train, y_valid, classes, _ = _wrapper_factory(
        matrix, y, task, metric, estimator_name, warnings
    )
    baseline = _constant_baseline(y_train, y_valid, task, metric, classes)

    history: list[dict[str, Any]] = []
    evaluations = 0
    model_label = _make_estimator(estimator_name, task).__class__.__name__

    def _entry(step: int, n_features: int, score: float, action: str,
               feature: str | None, gain: float | None) -> dict[str, Any]:
        return {
            "step": step,
            "n_features": n_features,
            "score": round(float(score), 6),
            "value": round(float(_native_value(score, metric)), 6),
            "action": action,
            "feature": feature,
            "gain": round(float(gain), 6) if gain is not None else None,
        }

    # Per-feature "last observed effect" — used as the bar-chart score for
    # features that were evaluated but never accepted.
    last_effect: dict[str, float] = {}

    if strategy == "forward":
        # Start from the null model, greedily ADD the feature with the highest
        # validation gain until the gain plateaus or K features are reached.
        selected: list[str] = []
        current = baseline
        history.append(_entry(0, 0, current, "start", None, None))
        step = 0
        while len(selected) < target_k and step < max_steps and evaluations < MAX_EVALUATIONS:
            step += 1
            remaining = [name for name in all_columns if name not in selected]
            best_column, best_score, best_gain = None, -np.inf, None
            for name in remaining:
                score = fit_score([*selected, name])
                evaluations += 1
                gain = score - current
                last_effect[name] = gain
                if score > best_score:
                    best_column, best_score, best_gain = name, score, gain
            if best_column is None or best_gain is None:
                break
            if best_gain < min_improvement:
                break  # plateau: no candidate adds enough value any more
            selected.append(best_column)
            current = best_score
            history.append(_entry(step, len(selected), current, "add", best_column, best_gain))

        if not selected:
            warnings.append(
                "Forward selection stopped before adding any feature — no candidate beat the "
                "null model by `min improvement`. Lower the tolerance or re-run."
            )
        semantics = (
            f"Validation-score gain achieved when the feature was added (metric = {metric}, "
            "higher = more useful)."
        )
        rank_ascending = False  # biggest gain first

    elif strategy == "backward":
        # Start from ALL features, greedily DROP the feature whose removal
        # hurts the score least — stop when every removal hurts more than the
        # tolerated loss, when K features remain, or on the step/eval budget.
        selected = list(all_columns)
        current = fit_score(selected)
        evaluations += 1
        history.append(_entry(0, len(selected), current, "start", None, None))
        step = 0
        while len(selected) > target_k and step < max_steps and evaluations < MAX_EVALUATIONS:
            step += 1
            best_column, best_score = None, -np.inf
            for name in selected:
                remaining = [other for other in selected if other != name]
                score = fit_score(remaining)
                evaluations += 1
                last_effect[name] = score - current
                if score > best_score:
                    best_column, best_score = name, score
            if best_column is None:
                break
            delta = best_score - current
            if delta < -min_improvement:
                break  # every removal would cost more than the tolerated loss
            selected.remove(best_column)
            current = best_score
            history.append(_entry(step, len(selected), current, "remove", best_column, delta))

        if len(selected) == len(all_columns):
            warnings.append(
                "Backward selection kept every feature: removing any single column cost more "
                "performance than `min improvement` tolerates."
            )
        semantics = (
            f"Validation-score change observed when the feature was removed (metric = {metric}; "
            "negative = removal hurt, so the feature is useful)."
        )
        rank_ascending = True  # most negative (= most useful) first

    else:  # rfe — Recursive Feature Elimination
        # Train → read weights → prune the weakest → retrain, until K remain.
        selected = list(all_columns)
        current = fit_score(selected)
        evaluations += 1
        history.append(_entry(0, len(selected), current, "start", None, None))

        estimator = _make_estimator(estimator_name, task)
        estimator.fit(matrix[selected].to_numpy(dtype=float),
                      pd.factorize(y, sort=True)[0] if task == "classification"
                      else y.to_numpy(dtype=float))
        importances = _extract_importances(estimator, selected)
        step = 0
        while len(selected) > target_k and step < max_steps and evaluations < MAX_EVALUATIONS:
            step += 1
            # Deterministic tie-break on the name so re-runs are identical.
            weakest = min(selected, key=lambda name: (importances.get(name, 0.0), name))
            weakest_score = importances.get(weakest, 0.0)
            selected = [name for name in selected if name != weakest]
            current = fit_score(selected)
            evaluations += 1
            history.append(_entry(step, len(selected), current, "remove", weakest, None))
            # Record the weight from the last model that still contained it.
            last_effect[weakest] = weakest_score

            estimator = _make_estimator(estimator_name, task)
            estimator.fit(
                matrix[selected].to_numpy(dtype=float),
                pd.factorize(y, sort=True)[0] if task == "classification"
                else y.to_numpy(dtype=float),
            )
            importances = _extract_importances(estimator, selected)

        # Survivors are scored by their final-model importance.
        for name, value in importances.items():
            last_effect[name] = value

        semantics = (
            f"Importance of the feature in the last model that contained it "
            f"({model_label}, metric = {metric}; higher = more useful)."
        )
        rank_ascending = False

    if evaluations >= MAX_EVALUATIONS:
        warnings.append(
            f"The search stopped after {MAX_EVALUATIONS} model fits (evaluation budget) — "
            "results are a partial ranking. Re-run with fewer features or the linear estimator."
        )
    if metric == "rmse":
        warnings.append(
            "RMSE is reported as −RMSE internally (higher = better); the chart shows the raw RMSE."
        )

    # --- assemble per-feature records ------------------------------------- #
    kept_set = set(selected)
    records: list[dict[str, Any]] = []
    for name in all_columns:
        effect = float(last_effect.get(name, 0.0))
        if name in kept_set:
            detail = {
                "forward": f"added to the subset (validation gain {effect:+.4f})",
                "backward": f"survived every removal round (last removal delta {effect:+.4f})",
                "rfe": f"still present after {len(all_columns) - len(selected)} elimination round(s)",
            }[strategy]
        else:
            detail = {
                "forward": f"never accepted — best observed gain {effect:+.4f} < min improvement",
                "backward": f"removed (score change when dropped: {effect:+.4f})",
                "rfe": "eliminated by RFE (weakest weight at its elimination round)",
            }[strategy]
        records.append(
            {
                "feature": name,
                "kind": None,
                "eligible": True,
                "metric": metric,
                "score": round(effect, 6),
                "raw": round(effect, 6),
                "p_value": None,
                "detail": f"{detail} · metric = {metric}",
                "kept": name in kept_set,
                "rank": None,
                "reason": None,
            }
        )

    # Rank by usefulness: forward/RFE sort by score descending, backward by
    # score ascending (the most negative removal delta = the most useful).
    ordered = sorted(
        records,
        key=lambda record: (record["score"], record["feature"])
        if rank_ascending
        else (-record["score"], record["feature"]),
    )
    for index, record in enumerate(ordered, start=1):
        record["rank"] = index

    extras: dict[str, Any] = {
        "metric": metric,
        "strategy": strategy,
        "estimator": estimator_name,
        "model": model_label,
        "n_features_target": target_k,
        "min_improvement": min_improvement,
        "baseline_score": round(float(baseline), 6),
        "baseline_value": round(float(_native_value(baseline, metric)), 6),
        "final_score": round(float(current), 6),
        "final_value": round(float(_native_value(current, metric)), 6),
        "evaluations": evaluations,
        "history": history,
        "score_semantics": semantics,
        "selection": "wrapper",
        "threshold": None,
        "top_k": target_k,
    }
    return records, extras
# --------------------------------------------------------------------------- #
# Stage 3 — assemble the uniform response payload
# --------------------------------------------------------------------------- #
def _assemble(
    records: list[dict[str, Any]],
    excluded: list[tuple[str, str]],
    kinds: dict[str, str],
    *,
    target: str,
    task: str,
    method: str,
    params: dict[str, Any],
    extras: dict[str, Any],
    warnings: list[str],
    rows_labelled: int,
    rows_scored: int,
) -> dict[str, Any]:
    """Sort by rank, attach kinds, split kept/dropped/excluded, add the summary."""
    for record in records:
        record["kind"] = kinds.get(record["feature"])

    # Wrapper strategies arrive pre-ranked by *usefulness* (which may be
    # score-ascending for backward elimination); filter/embedded records are
    # ranked here by score, highest first.
    if any(record["rank"] is None for record in records):
        for index, record in enumerate(
            sorted(records, key=lambda item: (-item["score"], item["feature"])), start=1
        ):
            record["rank"] = index

    eligible = sorted(
        records, key=lambda record: (record["rank"] or 0, record["feature"])
    )
    excluded_records: list[dict[str, Any]] = []
    for name, reason in excluded:
        excluded_records.append(
            {
                "feature": name,
                "kind": kinds.get(name),
                "eligible": False,
                "metric": None,
                "score": None,
                "raw": None,
                "p_value": None,
                "detail": reason,
                "kept": False,
                "rank": None,
                "reason": reason,
            }
        )

    kept = [record["feature"] for record in eligible if record["kept"]]
    dropped = [record["feature"] for record in eligible if not record["kept"]]

    if not kept:
        warnings.append(
            "No feature passed the selection rule — the export would contain only the target. "
            "Lower the threshold (or raise top-K) and re-run."
        )
    elif not dropped:
        warnings.append("Every scorable feature passed the selection rule.")

    selection_mode = extras.get("selection")
    summary = {
        "features_total": len(records) + len(excluded_records),
        "features_scored": len(eligible),
        "features_kept": len(kept),
        "features_dropped": len(dropped),
        "features_excluded": len(excluded_records),
        "rows_labelled": rows_labelled,
        "rows_scored": rows_scored,
        "selection_mode": selection_mode,
        "threshold": extras.get("threshold"),
        "top_k": extras.get("top_k"),
    }

    payload: dict[str, Any] = {
        "target": target,
        "task": task,
        "method": method,
        "params": params,
        "features": eligible + excluded_records,
        "kept": kept,
        "dropped": dropped,
        "excluded": [
            {"feature": name, "reason": reason} for name, reason in excluded
        ],
        "summary": summary,
        "model": extras.get("model"),
        "metric": extras.get("metric"),
        "metrics_used": extras.get("metrics_used"),
        "strategy": extras.get("strategy"),
        "baseline_score": extras.get("baseline_score"),
        "baseline_value": extras.get("baseline_value"),
        "final_score": extras.get("final_score"),
        "final_value": extras.get("final_value"),
        "history": extras.get("history"),
        "score_semantics": extras.get("score_semantics"),
        "evaluations": extras.get("evaluations"),
        "warnings": warnings,
    }
    # Drop keys that do not apply to this method so the contract stays tight.
    return {key: value for key, value in payload.items() if value is not None}


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def run_feature_selection(
    frame: pd.DataFrame,
    *,
    target: str,
    task: str,
    method: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    """Score every candidate feature against ``target`` with one of the three
    families and return the chartable payload described in the module docstring.

    Parameters
    ----------
    frame   the uploaded dataset (never mutated)
    target  column to predict / explain (Y)
    task    ``classification`` | ``regression`` (already resolved by the router)
    method  ``filter`` | ``wrapper`` | ``embedded``
    params  the method-specific block from the request body
    """
    started = time.monotonic()
    if task not in ("classification", "regression"):
        raise PayloadError(f"Unknown task `{task}`.", hint="Use classification or regression.")
    if method not in ("filter", "wrapper", "embedded"):
        raise PayloadError(
            f"Unknown feature-selection method `{method}`.",
            hint="Use one of: filter, wrapper, embedded.",
        )

    warnings: list[str] = []

    # 1. Validate rows/columns and split scorable vs excluded.
    work, scorable, excluded, kinds, prep_warnings = _prepare(frame, target, task)
    warnings.extend(prep_warnings)
    rows_labelled = int(work.shape[0])

    # 2. Row budget: the matrix must fit in memory and stay fast to score.
    cap = MODEL_MAX_ROWS if method in ("wrapper", "embedded") else SCORING_MAX_ROWS
    work = _cap_rows(work, cap, warnings)
    rows_scored = int(work.shape[0])

    # 3. One float column per feature (imputed + ordinal-encoded).
    matrix, _discrete = _build_matrix(work, scorable, kinds)

    # 4. Dispatch to the chosen family.
    if method == "filter":
        records, extras = _run_filter(
            matrix, work[target], kinds, _discrete, task, params, warnings
        )
    elif method == "wrapper":
        records, extras = _run_wrapper(matrix, work[target], task, params, warnings)
    else:
        records, extras = _run_embedded(matrix, work[target], task, params, warnings)

    # 5. Sort, split kept/dropped/excluded, build the summary.
    payload = _assemble(
        records,
        excluded,
        kinds,
        target=target,
        task=task,
        method=method,
        params=params,
        extras=extras,
        warnings=warnings,
        rows_labelled=rows_labelled,
        rows_scored=rows_scored,
    )
    payload["elapsed_ms"] = int((time.monotonic() - started) * 1000)
    return payload
