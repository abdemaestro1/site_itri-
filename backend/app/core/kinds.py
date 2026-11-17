"""Column semantic-type inference.

The inferred *kind* drives everything downstream: which statistics are
computed, which anomalies are plausible and which cleaning actions the
recommendation engine may offer.
"""

from __future__ import annotations

import re

import pandas as pd

from ..config import settings

# Column names that behave like identifiers regardless of their content.
_ID_NAME_PATTERN = re.compile(
    r"(^|[_\s-])(id|ids|uuid|guid|key|index|ref|reference|code|pk|fk|numero|no|n°)"
    r"($|[_\s-])",
    re.IGNORECASE,
)
_DATE_NAME_PATTERN = re.compile(
    r"(date|time|timestamp|datetime|jour|annee|mois|created|updated|birth|naissance)",
    re.IGNORECASE,
)
# Values that look like an ISO-ish date — the primary signal used to promote
# a text column to a datetime column (name-independent).
_ISO_LIKE = re.compile(
    r"^\s*(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})"
    r"([ T]\d{1,2}:\d{2}(:\d{2})?)?\s*$"
)

KIND_NUMERIC = "numeric"
KIND_CATEGORICAL = "categorical"
KIND_BOOLEAN = "boolean"
KIND_DATETIME = "datetime"
KIND_TEXT = "text"
KIND_IDENTIFIER = "identifier"

ALL_KINDS = (
    KIND_NUMERIC,
    KIND_CATEGORICAL,
    KIND_BOOLEAN,
    KIND_DATETIME,
    KIND_TEXT,
    KIND_IDENTIFIER,
)


def _looks_like_datetime(sample: pd.Series) -> bool:
    """True when >90 % of non-null values parse as dates (name-independent)."""
    values = sample.dropna().astype(str).head(200)
    if values.empty:
        return False
    matches = values.str.match(_ISO_LIKE)
    return bool(matches.mean() >= 0.9)


def _try_datetime(series: pd.Series) -> pd.Series | None:
    """Best-effort conversion of an object/string column to datetimes."""
    sample = series.dropna().astype(str).head(200)
    if sample.empty:
        return None
    if not (bool(sample.str.match(_ISO_LIKE).mean() >= 0.9)):
        return None
    try:
        converted = pd.to_datetime(series, errors="coerce", format="mixed")
    except (ValueError, TypeError):
        return None
    if converted.notna().sum() >= max(1, int(series.notna().sum() * 0.8)):
        return converted
    return None


def maybe_parse_datetimes(frame: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Promote object columns whose values clearly denote dates.

    The screen is value-driven (ISO-like patterns), not name-driven, so a
    column called ``when``, ``dob`` or ``jour`` is recognised just as well as
    one called ``signup_date``. ``_try_datetime`` re-validates the whole
    column before anything is converted.
    """
    warnings: list[str] = []
    for column in list(frame.columns):
        series = frame[column]
        if not (pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series)):
            continue
        if pd.api.types.is_bool_dtype(series):
            continue
        if not _looks_like_datetime(series):
            continue
        converted = _try_datetime(series)
        if converted is not None:
            frame[column] = converted
            warnings.append(f"Column `{column}` parsed as a **datetime** column.")
    return frame, warnings


def detect_kind(series: pd.Series, column_name: str | None = None) -> str:
    """Classify a single column into one of the supported semantic kinds."""
    name = column_name if column_name is not None else str(series.name)
    dtype = series.dtype
    non_null = series.dropna()

    # 1. Booleans ---------------------------------------------------------- #
    if pd.api.types.is_bool_dtype(dtype):
        return KIND_BOOLEAN

    # 2. Dates ------------------------------------------------------------- #
    if pd.api.types.is_datetime64_any_dtype(dtype):
        return KIND_DATETIME

    # 3. Numeric ------------------------------------------------------------ #
    if pd.api.types.is_numeric_dtype(dtype):
        total = len(series)
        n_unique = int(series.nunique(dropna=True))
        unique_ratio = (n_unique / total) if total else 0.0
        is_integer = pd.api.types.is_integer_dtype(dtype)
        # All-integer, essentially unique columns are row identifiers.
        if (
            is_integer
            and total >= 20
            and unique_ratio >= 0.99
            and (_ID_NAME_PATTERN.search(name) or n_unique >= 100)
        ):
            return KIND_IDENTIFIER
        if _ID_NAME_PATTERN.search(name) and is_integer and unique_ratio > 0.9:
            return KIND_IDENTIFIER
        return KIND_NUMERIC

    # 4. Categorical dtypes (pandas category) ------------------------------- #
    if isinstance(dtype, pd.CategoricalDtype):
        return KIND_CATEGORICAL

    # 5. Strings / objects -------------------------------------------------- #
    if pd.api.types.is_string_dtype(dtype) or pd.api.types.is_object_dtype(dtype):
        if non_null.empty:
            return KIND_CATEGORICAL
        as_text = non_null.astype(str)
        lengths = as_text.str.len()
        avg_length = float(lengths.mean())
        max_length = int(lengths.max())
        total = len(series)
        n_unique = int(series.nunique(dropna=True))
        unique_ratio = (n_unique / total) if total else 0.0

        if _ID_NAME_PATTERN.search(name) and unique_ratio >= settings.id_like_unique_ratio:
            return KIND_IDENTIFIER
        # Long free-text answers are not model-ready.
        if avg_length > 45 or max_length > 160:
            return KIND_TEXT
        if unique_ratio >= settings.id_like_unique_ratio and avg_length > 18:
            return KIND_IDENTIFIER
        return KIND_CATEGORICAL

    # 6. Anything else (timedelta, complex, ...) ----------------------------- #
    if non_null.empty:
        return KIND_CATEGORICAL
    if non_null.astype(str).str.len().mean() > 45:
        return KIND_TEXT
    return KIND_CATEGORICAL


def detect_kinds(frame: pd.DataFrame) -> dict[str, str]:
    """Map every column of a frame to its semantic kind."""
    return {str(column): detect_kind(frame[column], str(column)) for column in frame.columns}


def kind_label(kind: str) -> str:
    return {
        KIND_NUMERIC: "Numeric",
        KIND_CATEGORICAL: "Categorical",
        KIND_BOOLEAN: "Boolean",
        KIND_DATETIME: "Datetime",
        KIND_TEXT: "Text",
        KIND_IDENTIFIER: "Identifier",
    }.get(kind, kind.title())
