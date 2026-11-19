"""Confusion matrix (error matrix) for supervised classification targets.

Three responsibilities:

* :func:`detect_confusion_eligibility` — decide whether the configured setup
  can produce a confusion matrix at all (supervised + classification +
  at least two classes) and explain *why not* when it cannot, mirroring
  :func:`app.core.balancing.detect_imbalance`.
* :func:`fit_and_evaluate` — fit the default classifier on the training
  rows, predict the held-out test rows and assemble the JSON-safe payload.
* :func:`compute_confusion` — pure metric maths: counts, row-normalised
  matrix, per-class precision/recall/F1 and the binary tp/fp/fn/tn block.

Leakage contract (mandatory — same rigor as SMOTE)
---------------------------------------------------
* The classifier is fitted **on the training split only**, plus the SMOTE
  synthetic rows — which are themselves interpolated from the training
  split, so no held-out row ever contributes to the fit.
* The matrix is computed **only on the held-out test split** — never on a
  training row.
* Rows flagged ``is_synthetic`` must never appear in the evaluation set:
  the executor builds the test frame from the *pre-SMOTE* transformed data
  (structurally impossible to contain one), and :func:`fit_and_evaluate`
  additionally drops any row whose marker column is truthy and reports the
  count in ``synthetic_rows_in_eval`` (always ``0``).

Conventions
-----------
* ``labels`` is the class order computed once from the labelled data; classes
  missing from the predictions simply produce zero rows/columns.
* For binary problems the **positive** class is the minority class of the
  evaluated rows (ties fall back to the last label, matching scikit-learn's
  ``classes_[1]`` convention) and is stated explicitly in the payload.
* Every numpy scalar is cast to plain Python so the payload serialises to
  JSON without surprises.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support
from sklearn.preprocessing import OrdinalEncoder

# The default (and only) classifier used for the evaluation run.
DEFAULT_MODEL = "RandomForestClassifier"
DEFAULT_N_ESTIMATORS = 100
# Decimal places kept for every float in the payload.
FLOAT_DIGITS = 6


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


def _sorted_labels(values: Any) -> list[Any]:
    """Deduplicate and order class labels (numeric labels sort numerically)."""
    unique: list[Any] = []
    for value in values:
        value = _label(value)
        if value not in unique:
            unique.append(value)
    try:
        return sorted(unique)
    except TypeError:
        # Mixed label types (e.g. 1 and "a") are not mutually comparable.
        return sorted(unique, key=lambda item: (type(item).__name__, str(item)))


def _effective_task(frame: pd.DataFrame, target: str | None, task: str | None) -> str | None:
    """Use the configured task, else apply the same rule as the configure endpoint."""
    if task in ("classification", "regression"):
        return task
    if not target or target not in frame.columns:
        return None
    series = frame[target]
    if pd.api.types.is_numeric_dtype(series) and series.nunique(dropna=True) > 20:
        return "regression"
    return "classification"


# --------------------------------------------------------------------------- #
# Eligibility guard (same pattern as detect_imbalance)
# --------------------------------------------------------------------------- #
def detect_confusion_eligibility(
    frame: pd.DataFrame,
    *,
    target: str | None,
    learning_type: str | None,
    task: str | None = None,
) -> dict[str, Any]:
    """Describe whether a confusion matrix can be computed, and why not.

    The payload is intentionally explicit so the API/UI can explain itself
    without guessing — exactly like the SMOTE eligibility report.
    """
    report: dict[str, Any] = {
        "eligible": False,
        "reason": "",
        "learning_type": learning_type,
        "task": task,
        "target": target,
        "n_classes": 0,
        "total_labelled": 0,
        "labels": [],
    }

    if learning_type != "supervised" or not target:
        report["reason"] = (
            "A confusion matrix applies to supervised learning — choose a target "
            "column on the Import page."
        )
        return report
    if target not in frame.columns:
        report["reason"] = f"The target column `{target}` is not part of this dataset."
        return report

    report["task"] = _effective_task(frame, target, task)
    if report["task"] == "regression":
        report["reason"] = (
            "The target looks continuous (regression) — a confusion matrix only "
            "makes sense for discrete classes."
        )
        return report

    y = frame[target].dropna()
    labels = _sorted_labels(pd.unique(y))
    if len(labels) < 2:
        report["reason"] = (
            "The target holds a single class — a confusion matrix needs at least two."
        )
        return report

    report.update(
        eligible=True,
        n_classes=len(labels),
        total_labelled=int(len(y)),
        labels=labels,
        reason=(
            f"{len(labels)} classes detected — the matrix is computed on the "
            "held-out test split only."
        ),
    )
    return report


# --------------------------------------------------------------------------- #
# Metric maths
# --------------------------------------------------------------------------- #
def _binary_block(
    counts: np.ndarray, support: np.ndarray, labels: list[Any], total: int
) -> dict[str, Any]:
    """tp / fp / fn / tn for a two-class matrix (positive class stated)."""
    # Positive = minority class of the evaluated rows; ties → last label.
    if int(support[0]) < int(support[1]):
        positive = 0
    else:
        positive = 1
    negative = 1 - positive
    tp = int(counts[positive, positive])
    fn = int(counts[positive, :].sum() - tp)
    fp = int(counts[:, positive].sum() - tp)
    tn = int(total - tp - fn - fp)
    return {
        "positive_label": _label(labels[positive]),
        "negative_label": _label(labels[negative]),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
    }


def compute_confusion(y_true: Any, y_pred: Any, labels: Any = None) -> dict[str, Any]:
    """Build the confusion payload for binary *and* multiclass targets.

    Returns::

        {labels, matrix, normalized, per_class, accuracy, macro_f1,
         weighted_f1, total, binary}

    * ``matrix``       — counts, rows = actual, columns = predicted.
    * ``normalized``   — row-normalised fractions (a zero-support row is
                         filled with 0.0 instead of dividing by zero).
    * ``per_class``    — precision / recall / f1 / support per label.
    * ``binary``       — tp / fp / fn / tn with the positive class stated
                         explicitly; ``None`` for multiclass problems.

    Classes missing from ``y_pred`` (or from ``y_true``) keep their zero
    row/column, and every value is cast to plain Python for JSON.
    """
    y_true = np.asarray(y_true)
    y_pred = np.asarray(y_pred)

    # Union the declared labels with anything actually observed, so sklearn
    # never sees a value outside `labels` (and unknown classes still show up).
    final: list[Any] = [_label(value) for value in (labels or [])]
    for value in list(y_true) + list(y_pred):
        value = _label(value)
        if value not in final:
            final.append(value)
    if not final:
        raise ValueError("compute_confusion needs at least one class label.")

    counts = np.asarray(confusion_matrix(y_true, y_pred, labels=final), dtype=int)
    row_sums = counts.sum(axis=1)
    normalized = np.divide(
        counts.astype(float),
        row_sums[:, None].astype(float),
        out=np.zeros(counts.shape, dtype=float),
        where=row_sums[:, None] != 0,
    )

    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=final, average=None, zero_division=0
    )

    total = int(counts.sum())
    accuracy = round(float(np.trace(counts)) / total, FLOAT_DIGITS) if total else 0.0
    macro_f1 = round(float(np.mean(f1)), FLOAT_DIGITS)
    weighted_f1 = (
        round(float(np.average(f1, weights=support)), FLOAT_DIGITS) if total else 0.0
    )

    payload: dict[str, Any] = {
        "labels": [_label(value) for value in final],
        "matrix": counts.tolist(),
        "normalized": np.round(normalized, FLOAT_DIGITS).tolist(),
        "per_class": [
            {
                "label": _label(final[index]),
                "precision": round(float(precision[index]), FLOAT_DIGITS),
                "recall": round(float(recall[index]), FLOAT_DIGITS),
                "f1": round(float(f1[index]), FLOAT_DIGITS),
                "support": int(support[index]),
            }
            for index in range(len(final))
        ],
        "accuracy": accuracy,
        "macro_f1": macro_f1,
        "weighted_f1": weighted_f1,
        "total": total,
        "binary": None,
    }
    if len(final) == 2:
        payload["binary"] = _binary_block(counts, support, final, total)
    return payload


# --------------------------------------------------------------------------- #
# Model fit (statistics fitted on the training rows only)
# --------------------------------------------------------------------------- #
def _model_matrix(
    X_train: pd.DataFrame, X_test: pd.DataFrame
) -> tuple[np.ndarray, np.ndarray] | None:
    """Numeric design matrices for the default classifier.

    * numeric/boolean columns are kept as-is (median imputed from the
      **training** rows, so the held-out rows never contribute a statistic);
    * bypassed categorical columns are ordinal-encoded with an encoder
      fitted on the training rows only (unseen categories → -1);
    * datetime columns are skipped — they should have been expanded by the
      pipeline and cannot be fed to a tree as-is.

    Returns ``None`` when nothing usable is left.
    """
    numeric = [column for column in X_train.columns if pd.api.types.is_numeric_dtype(X_train[column])]
    categorical = [
        column
        for column in X_train.columns
        if column not in numeric
        and not pd.api.types.is_datetime64_any_dtype(X_train[column])
    ]
    if not numeric and not categorical:
        return None

    train_parts: list[np.ndarray] = []
    test_parts: list[np.ndarray] = []
    if numeric:
        train_num = X_train[numeric].apply(pd.to_numeric, errors="coerce").astype("float64")
        medians = train_num.median()
        train_num = train_num.fillna(medians).fillna(0.0)
        test_num = (
            X_test[numeric].apply(pd.to_numeric, errors="coerce").astype("float64").fillna(medians).fillna(0.0)
        )
        train_parts.append(train_num.to_numpy(dtype="float64"))
        test_parts.append(test_num.to_numpy(dtype="float64"))
    if categorical:
        encoder = OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)
        train_cat = X_train[categorical].fillna("__missing__").astype(str)
        test_cat = X_test[categorical].fillna("__missing__").astype(str)
        encoder.fit(train_cat)
        train_parts.append(encoder.transform(train_cat).astype("float64"))
        test_parts.append(encoder.transform(test_cat).astype("float64"))

    return np.hstack(train_parts), np.hstack(test_parts)


def fit_and_evaluate(
    X_train: pd.DataFrame,
    y_train: pd.Series,
    X_test: pd.DataFrame,
    y_test: pd.Series,
    *,
    labels: list[Any],
    marker_column: str | None = None,
    random_state: int = 42,
) -> tuple[dict[str, Any] | None, str | None]:
    """Fit the default classifier on the training rows and score the test rows.

    Returns ``(payload, None)`` on success or ``(None, reason)`` when the run
    cannot be evaluated — the reason is human-readable so the UI can show an
    honest "not applicable" state.

    **Leakage contract:** only held-out rows are ever scored; any row flagged
    by ``marker_column`` (SMOTE synthetic) is dropped defensively and counted.
    """
    # ---- evaluation rows: held-out test split only ------------------------ #
    eval_X, eval_y = X_test, y_test
    synthetic_in_eval = 0
    if marker_column and marker_column in eval_X.columns:
        flagged = eval_X[marker_column].fillna(False).astype(bool).to_numpy()
        synthetic_in_eval = int(flagged.sum())
        if synthetic_in_eval:
            eval_X = eval_X[~flagged]
            eval_y = eval_y[~flagged]

    labelled = eval_y.notna().to_numpy()
    eval_X = eval_X[labelled]
    eval_y = eval_y[labelled]
    if len(eval_y) == 0:
        return None, (
            "No labelled held-out row survived — there is nothing to evaluate "
            "without leaking into the training split."
        )

    # ---- training rows (natural + SMOTE synthetic, all from train) -------- #
    train_labelled = y_train.notna().to_numpy()
    train_X = X_train[train_labelled]
    train_y = y_train[train_labelled]
    if len(train_y) == 0:
        return None, "No labelled training row survived preparation — the model cannot be fitted."
    if pd.unique(train_y).size < 2:
        return None, (
            "The training split holds a single class — a classifier needs at least two."
        )

    matrices = _model_matrix(train_X, eval_X)
    if matrices is None:
        return None, (
            "No usable feature column is left for the model (datetime-only "
            "features were skipped)."
        )
    X_fit, X_score = matrices

    try:
        model = RandomForestClassifier(
            n_estimators=DEFAULT_N_ESTIMATORS, random_state=random_state, n_jobs=-1
        )
        model.fit(X_fit, train_y.to_numpy())
        y_pred = model.predict(X_score)
    except Exception as exc:  # noqa: BLE001 - degraded to a reason, never a 500
        return None, (
            f"The default classifier could not be fitted ({type(exc).__name__}: {exc})."
        )

    payload = compute_confusion(eval_y.to_numpy(), y_pred, labels)
    payload.update(
        model=DEFAULT_MODEL,
        scope="held-out test split only",
        train_rows=int(len(train_X)),
        synthetic_rows_in_eval=synthetic_in_eval,
    )
    return payload, None
