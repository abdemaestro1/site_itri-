"""Class-imbalance detection and leakage-safe SMOTE over-sampling.

Two responsibilities:

* :func:`detect_imbalance` — decide whether the configured target is a
  supervised *classification* problem with a minority class worth balancing,
  and describe the class distribution so the UI can show it **before** any
  transformation runs.
* :func:`apply_smote` — generate synthetic samples for the **training split
  only**, append them to the clean dataset and report the before/after
  distribution.

Leakage contract
----------------
SMOTE interpolates between *k* neighbours of the minority class. Those
neighbours are drawn exclusively from the rows that also fitted the
transformers (the training split), so the held-out evaluation rows never
contribute to a single synthetic sample and the evaluation stays honest.

Conventions
-----------
* ``sampling_strategy`` is the desired **minority / majority ratio** after
  resampling (``1.0`` = fully balanced). It is converted into absolute
  per-class targets, which works for binary *and* multiclass targets.
* imbalanced-learn returns the original rows first and the synthetic rows at
  the tail (verified against imbalanced-learn 0.14.x) — checked defensively
  before any row is appended.
* Columns that remain non-numeric after the feature pipelines (bypassed
  categorical features) go through ``SMOTENC``, which interpolates the numeric
  part and copies a neighbour's category for the categorical part.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from imblearn.over_sampling import SMOTE, SMOTENC

from ..errors import DataError

# A dataset is offered SMOTE when the minority class holds less than this
# fraction of the majority class (overridable via IMBALANCE_RATIO_THRESHOLD).
DEFAULT_IMBALANCE_THRESHOLD = 0.5

# Guard rails — generous enough for real datasets, small enough to stay fast.
MAX_K_NEIGHBORS = 50


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _label(value: Any) -> Any:
    """Make a class label JSON-safe (numpy scalars → native Python)."""
    if hasattr(value, "item"):
        try:
            value = value.item()
        except (ValueError, AttributeError):  # pragma: no cover - exotic arrays
            value = str(value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def _distribution(y: pd.Series) -> list[dict[str, Any]]:
    """Class counts as ``[{label, count, pct}, …]`` sorted by descending count."""
    counts = y.value_counts(dropna=True)
    total = int(counts.sum())
    return [
        {
            "label": _label(label),
            "count": int(count),
            "pct": round(float(count) / total * 100, 2) if total else 0.0,
        }
        for label, count in counts.items()
    ]


def _ratio(classes: list[dict[str, Any]]) -> float | None:
    """Minority / majority ratio (1.0 = perfectly balanced)."""
    if len(classes) < 2:
        return None
    majority = classes[0]["count"]
    minority = classes[-1]["count"]
    if majority == 0:
        return None
    return round(float(minority) / float(majority), 4)


# --------------------------------------------------------------------------- #
# Detection
# --------------------------------------------------------------------------- #
def detect_imbalance(
    frame: pd.DataFrame,
    *,
    target: str | None,
    learning_type: str | None,
    task: str | None,
    threshold: float = DEFAULT_IMBALANCE_THRESHOLD,
) -> dict[str, Any]:
    """Describe the target's class distribution and SMOTE eligibility.

    The payload is intentionally explicit about *why* SMOTE is or is not
    applicable so the UI can explain itself without guessing.
    """
    report: dict[str, Any] = {
        "eligible": False,
        "imbalanced": False,
        "learning_type": learning_type,
        "task": task,
        "target": target,
        "n_classes": 0,
        "total_labelled": 0,
        "classes": [],
        "majority": None,
        "minority": None,
        "imbalance_ratio": None,
        "threshold": threshold,
        "reason": "",
        "max_k_neighbors": None,
        "default_k_neighbors": 5,
        "suggested_sampling_strategy": 1.0,
    }

    if learning_type != "supervised" or not target:
        report["reason"] = (
            "SMOTE applies to supervised learning — choose a target column on the Import page."
        )
        return report
    if target not in frame.columns:
        report["reason"] = f"The target column `{target}` is not part of this dataset."
        return report
    if task == "regression":
        report["reason"] = (
            "The target looks continuous (regression) — SMOTE only makes sense for discrete classes."
        )
        return report

    y = frame[target].dropna()
    classes = _distribution(y)
    if len(classes) < 2:
        report["reason"] = "The target holds a single class — there is no minority to balance."
        return report

    majority = classes[0]
    minority = classes[-1]
    ratio = _ratio(classes) or 0.0

    report.update(
        eligible=True,
        n_classes=len(classes),
        total_labelled=int(len(y)),
        classes=classes,
        majority=majority,
        minority=minority,
        imbalance_ratio=ratio,
        # SMOTE needs at least two samples per class to interpolate.
        max_k_neighbors=max(1, min(MAX_K_NEIGHBORS, minority["count"] - 1)),
    )
    report["default_k_neighbors"] = min(5, report["max_k_neighbors"])

    if ratio < threshold:
        report["imbalanced"] = True
        report["reason"] = (
            f"Minority class `{minority['label']}` holds {minority['count']} rows "
            f"({minority['pct']}%) against {majority['count']} for `{majority['label']}` — "
            f"a {ratio:.2f}:1 ratio, below the {threshold:.0%} balance threshold."
        )
    else:
        report["reason"] = (
            f"The minority class already reaches {ratio:.0%} of the majority "
            f"(threshold {threshold:.0%}) — balancing is optional."
        )
    return report


# --------------------------------------------------------------------------- #
# SMOTE
# --------------------------------------------------------------------------- #
def apply_smote(
    frame: pd.DataFrame,
    *,
    target: str,
    train_positions: np.ndarray,
    sampling_strategy: float | str = "auto",
    k_neighbors: int = 5,
    random_state: int = 42,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Append SMOTE synthetic rows built from ``train_positions`` only.

    Returns the extended frame (original rows untouched, in their original
    order; synthetic rows appended at the end) plus a JSON-safe report with
    the before/after class distribution.
    """
    notes: list[str] = []
    info: dict[str, Any] = {
        "enabled": True,
        "applied": False,
        "method": None,
        "scope": "training split only",
        "sampling_strategy": sampling_strategy,
        "k_neighbors_requested": int(k_neighbors),
        "k_neighbors_used": None,
        "train_rows_before": 0,
        "train_rows_after": 0,
        "synthetic_rows": 0,
        "classes_before": [],
        "classes_after": [],
        "dataset_before": _distribution(frame[target]) if target in frame.columns else [],
        "dataset_after": [],
        "marker_column": None,
        "notes": notes,
        "reason": None,
    }

    # ---------------------------------------------------------------- guards
    if target not in frame.columns:
        raise DataError(
            f"The target column `{target}` is missing from the prepared dataset.",
            hint="Re-run the pipeline without dropping the target column.",
        )

    train_positions = np.asarray(train_positions, dtype=int)
    if train_positions.size == 0:
        info["reason"] = "No training rows survived preparation, so SMOTE had no source rows."
        info["dataset_after"] = info["dataset_before"]
        return frame, info

    train = frame.iloc[train_positions]
    labelled = train[target].notna()
    if not labelled.all():
        dropped = int((~labelled).sum())
        notes.append(
            f"{dropped} unlabelled training row(s) were excluded from SMOTE — "
            "synthetic samples can only be interpolated between labelled rows."
        )
        train = train[labelled]

    y = train[target]
    X = train.drop(columns=[target])
    if X.shape[1] == 0:
        info["reason"] = "No feature columns are left to interpolate."
        info["dataset_after"] = info["dataset_before"]
        return frame, info

    info["train_rows_before"] = int(len(train))
    info["classes_before"] = _distribution(y)

    counts = y.value_counts()
    if counts.size < 2:
        info["reason"] = (
            "The training split contains a single class — SMOTE needs at least two."
        )
        info["classes_after"] = info["classes_before"]
        info["dataset_after"] = info["dataset_before"]
        return frame, info

    # ------------------------------------------------- per-class targets
    # `sampling_strategy` is a minority/majority ratio; convert it into the
    # absolute per-class totals imbalanced-learn expects (binary + multiclass).
    ratio = 1.0 if sampling_strategy in ("auto", None) else float(sampling_strategy)
    majority_count = int(counts.max())
    desired = ratio * majority_count

    targets: dict[Any, int] = {}
    skipped: list[Any] = []
    for label, count in counts.items():
        wanted = int(np.ceil(desired - 1e-9))
        if wanted <= int(count):
            continue  # already at (or above) the requested level
        if int(count) < 2:
            skipped.append(_label(label))  # a single row cannot be interpolated
            continue
        targets[label] = wanted

    if skipped:
        notes.append(
            f"Class(es) {', '.join(str(label) for label in skipped)} hold a single training "
            "row and cannot be interpolated — left untouched."
        )

    if not targets:
        info["reason"] = (
            "Every class already meets the requested ratio — nothing to synthesise."
        )
        info["classes_after"] = info["classes_before"]
        info["dataset_after"] = info["dataset_before"]
        return frame, info

    # ------------------------------------------------------------- k clamp
    min_source = min(int(counts[label]) for label in targets)
    k_used = max(1, min(int(k_neighbors), min_source - 1, MAX_K_NEIGHBORS))
    if k_used < int(k_neighbors):
        notes.append(
            f"k-neighbours reduced from {k_neighbors} to {k_used}: the smallest "
            f"resampled class holds only {min_source} training row(s)."
        )
    info["k_neighbors_used"] = k_used

    # ------------------------------------------------- SMOTE vs SMOTENC
    non_numeric = [
        column for column in X.columns if not pd.api.types.is_numeric_dtype(X[column])
    ]
    try:
        if non_numeric:
            categorical = [X.columns.get_loc(column) for column in non_numeric]
            sampler: SMOTE | SMOTENC = SMOTENC(
                categorical_features=categorical,
                sampling_strategy=targets,
                k_neighbors=k_used,
                random_state=random_state,
            )
            info["method"] = "SMOTENC"
            notes.append(
                f"{len(non_numeric)} categorical feature(s) kept their raw values: SMOTENC "
                "copies a neighbour's category instead of interpolating it."
            )
        else:
            sampler = SMOTE(
                sampling_strategy=targets,
                k_neighbors=k_used,
                random_state=random_state,
            )
            info["method"] = "SMOTE"
        X_res, y_res = sampler.fit_resample(X, y)
    except ValueError as exc:
        raise DataError(
            f"SMOTE could not be applied: {exc}",
            hint=(
                "Check that every class has at least two labelled training rows, or lower "
                "the target ratio / k-neighbours."
            ),
        ) from exc

    n_original = len(X)
    n_synthetic = len(X_res) - n_original
    if n_synthetic <= 0:
        info["reason"] = "The resampler produced no additional rows."
        info["classes_after"] = info["classes_before"]
        info["dataset_after"] = info["dataset_before"]
        return frame, info

    # imbalanced-learn returns the originals first and the synthetic rows at
    # the tail — verify before slicing so a library change can never duplicate
    # or drop a real row.
    if not np.array_equal(np.asarray(y_res)[:n_original], y.to_numpy()):
        raise DataError(
            "SMOTE returned the samples in an unexpected order.",
            hint="Re-run the execution; if it persists, pin imbalanced-learn to 0.14.x.",
        )

    synthetic = X_res.iloc[n_original:].copy()
    synthetic[target] = np.asarray(y_res)[n_original:]

    # Keep dtypes aligned with the natural rows (SMOTENC may promote object
    # columns to pandas' string dtype).
    for column in X.columns:
        if X[column].dtype == object and synthetic[column].dtype != object:
            synthetic[column] = synthetic[column].astype(object)

    # Marker column so the export stays auditable: consumers can drop the
    # generated rows before any downstream evaluation.
    marker = "is_synthetic"
    while marker in frame.columns:
        marker = f"_{marker}"
    synthetic[marker] = True

    extended = frame.copy()
    extended[marker] = False
    extended = pd.concat(
        [extended, synthetic.reindex(columns=extended.columns)], ignore_index=True
    )

    info.update(
        applied=True,
        k_neighbors_used=k_used,
        train_rows_after=int(info["train_rows_before"] + n_synthetic),
        synthetic_rows=int(n_synthetic),
        classes_after=_distribution(pd.Series(y_res)),
        dataset_after=_distribution(extended[target]),
        marker_column=marker,
    )
    info["notes"] = notes
    return extended, info
