"""Cleaning action catalogue.

Every cleaning decision the UI can express is declared here once:

* ``SPECS``            — JSON-serialisable metadata used by the frontend to
                         render labels, descriptions and dynamic parameter
                         controls (data-driven form generation).
* ``build_steps``      — turns an action + parameters into an ordered list of
                         scikit-learn-ready step descriptors.
* ``available_actions``— the actions that are valid for a given column kind.

The ordering of steps inside a pipeline is always:
missing-value handling -> structural change (rare grouping / date expansion)
-> outlier treatment -> transformation (log / bin / encode) -> scaling.
"""

from __future__ import annotations

from typing import Any

from ..errors import PayloadError
from .kinds import (
    ALL_KINDS,
    KIND_BOOLEAN,
    KIND_CATEGORICAL,
    KIND_DATETIME,
    KIND_IDENTIFIER,
    KIND_NUMERIC,
    KIND_TEXT,
)

# --------------------------------------------------------------------------- #
# Step vocabulary (consumed by the executor)
# --------------------------------------------------------------------------- #
STEP_LABELS: dict[str, str] = {
    "impute": "Impute missing values",
    "rare_group": "Group rare categories",
    "onehot": "One-hot encode",
    "ordinal": "Ordinal encode",
    "frequency": "Frequency encode",
    "outlier_clip": "Clip outliers (winsorise)",
    "log": "Log1p transform",
    "bin": "Bin into quantiles",
    "scale": "Scale / normalise",
    "datetime_expand": "Extract date parts",
}

CATEGORY_LABELS: dict[str, str] = {
    "keep": "Keep",
    "impute": "Imputation",
    "transform": "Transformation",
    "encode": "Encoding",
    "remove": "Removal",
    "datetime": "Datetime",
}


def _select(label: str, options: list[tuple[str, str]], default: Any) -> dict[str, Any]:
    return {
        "type": "select",
        "label": label,
        "options": [{"value": value, "label": text} for value, text in options],
        "default": default,
    }


def _number(label: str, default: int, minimum: int, maximum: int, hint: str | None = None) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "type": "number",
        "label": label,
        "default": default,
        "min": minimum,
        "max": maximum,
    }
    if hint:
        spec["hint"] = hint
    return spec


def _text(label: str, default: Any, hint: str | None = None) -> dict[str, Any]:
    spec: dict[str, Any] = {"type": "text", "label": label, "default": default}
    if hint:
        spec["hint"] = hint
    return spec


def _multiselect(label: str, options: list[tuple[str, str]], defaults: list[str]) -> dict[str, Any]:
    return {
        "type": "multiselect",
        "label": label,
        "options": [{"value": value, "label": text} for value, text in options],
        "default": defaults,
    }


# --------------------------------------------------------------------------- #
# Action specifications
# --------------------------------------------------------------------------- #
_SPECS: dict[str, dict[str, Any]] = {
    "drop": {
        "label": "Drop feature",
        "category": "remove",
        "kinds": list(ALL_KINDS),
        "description": "Remove the column completely — for identifiers, free text or unusable features.",
        "params": {},
    },
    "none": {
        "label": "Bypass (keep as-is)",
        "category": "keep",
        "kinds": list(ALL_KINDS),
        "description": "Skip this feature: it keeps its raw values in the exported dataset.",
        "params": {},
    },
    "impute": {
        "label": "Impute missing values",
        "category": "impute",
        "kinds": list(ALL_KINDS),
        "description": "Fill empty cells with a statistically justified estimate computed on the training split only.",
        "params": {},
    },
    "scale": {
        "label": "Scale / normalise",
        "category": "transform",
        "kinds": [KIND_NUMERIC],
        "description": "Rescale the numeric range without touching missing values handling.",
        "params": {},
    },
    "impute_scale": {
        "label": "Impute + scale",
        "category": "transform",
        "kinds": [KIND_NUMERIC],
        "description": "Fill missing values, then bring the feature to a comparable range for distance-based models.",
        "params": {},
    },
    "impute_clip": {
        "label": "Impute + clip outliers",
        "category": "transform",
        "kinds": [KIND_NUMERIC],
        "description": "Fill missing values, then winsorise extreme values at the IQR fences so they cannot dominate.",
        "params": {},
    },
    "impute_clip_scale": {
        "label": "Impute + clip + scale",
        "category": "transform",
        "kinds": [KIND_NUMERIC],
        "description": "The full robust treatment: impute, winsorise at the IQR fences, then scale with quartile-based scaling.",
        "params": {},
    },
    "impute_log_scale": {
        "label": "Impute + log1p + scale",
        "category": "transform",
        "kinds": [KIND_NUMERIC],
        "description": "Compress a strongly right-skewed feature with a logarithm before scaling.",
        "params": {},
    },
    "outlier_remove": {
        "label": "Remove outlier rows",
        "category": "remove",
        "kinds": [KIND_NUMERIC],
        "description": "Delete rows whose value falls outside the 1.5×IQR fences of this feature (fences fitted on the training split).",
        "params": {},
    },
    "bin": {
        "label": "Bin into quantile buckets",
        "category": "transform",
        "kinds": [KIND_NUMERIC],
        "description": "Replace the continuous value by a bucket index — robust to skew and heavy tails.",
        "params": {},
    },
    "encode": {
        "label": "Impute + group rare + one-hot",
        "category": "encode",
        "kinds": [KIND_CATEGORICAL, KIND_BOOLEAN],
        "description": "Fill missing values, merge rare categories into “Other”, then create one binary column per category.",
        "params": {},
    },
    "ordinal_encode": {
        "label": "Impute + ordinal encode",
        "category": "encode",
        "kinds": [KIND_CATEGORICAL, KIND_BOOLEAN],
        "description": "Map each category to an integer code — compact, but it implies an order between categories.",
        "params": {},
    },
    "frequency_encode": {
        "label": "Impute + frequency encode",
        "category": "encode",
        "kinds": [KIND_CATEGORICAL, KIND_BOOLEAN, KIND_IDENTIFIER],
        "description": "Replace each category by its training-set frequency — safe for high-cardinality columns.",
        "params": {},
    },
    "datetime_expand": {
        "label": "Extract date parts",
        "category": "datetime",
        "kinds": [KIND_DATETIME],
        "description": "Decompose the timestamp into numeric components (year, month, day…) and drop the original column.",
        "params": {},
    },
}

_STRATEGY_OPTIONS: dict[str, list[tuple[str, str]]] = {
    KIND_NUMERIC: [
        ("median", "Median (robust to outliers)"),
        ("mean", "Mean (preserves the average)"),
        ("most_frequent", "Most frequent (mode)"),
        ("constant", "Constant value"),
    ],
    KIND_DATETIME: [
        ("most_frequent", "Most frequent (mode)"),
        ("constant", "Constant value"),
    ],
    KIND_CATEGORICAL: [
        ("most_frequent", "Most frequent (mode)"),
        ("constant", "Constant value"),
    ],
}
# Every non-numeric, non-datetime kind shares the categorical strategy list.
for _kind in (KIND_BOOLEAN, KIND_TEXT, KIND_IDENTIFIER):
    _STRATEGY_OPTIONS[_kind] = _STRATEGY_OPTIONS[KIND_CATEGORICAL]

_DEFAULT_STRATEGY: dict[str, str] = {
    KIND_NUMERIC: "median",
    KIND_DATETIME: "most_frequent",
    KIND_CATEGORICAL: "most_frequent",
    KIND_BOOLEAN: "most_frequent",
    KIND_TEXT: "most_frequent",
    KIND_IDENTIFIER: "most_frequent",
}
_SCALE_METHODS = [
    ("standard", "StandardScaler (mean 0, std 1)"),
    ("minmax", "MinMaxScaler (0 → 1 range)"),
    ("robust", "RobustScaler (median/IQR based)"),
]
_DATETIME_COMPONENTS = [
    ("year", "Year"),
    ("month", "Month (1-12)"),
    ("day", "Day of month"),
    ("dayofweek", "Day of week (0-6)"),
    ("hour", "Hour"),
    ("quarter", "Quarter"),
    ("is_weekend", "Is weekend (0/1)"),
    ("day_of_year", "Day of year"),
]


# Actions that carry an imputation step (and therefore expose the strategy).
_IMPUTE_FAMILY = {
    "impute",
    "impute_scale",
    "impute_clip",
    "impute_clip_scale",
    "impute_log_scale",
    "encode",
    "ordinal_encode",
    "frequency_encode",
    "bin",
    "datetime_expand",
    "outlier_remove",
}


def _params_for(action: str, kind: str) -> dict[str, Any]:
    """Return the dynamic form specification for an action on a column kind."""
    params: dict[str, Any] = {}

    if action in _IMPUTE_FAMILY:
        strategy_kind = kind if kind in _STRATEGY_OPTIONS else KIND_CATEGORICAL
        default_strategy = _DEFAULT_STRATEGY.get(strategy_kind, "most_frequent")
        params["strategy"] = _select(
            "Imputation strategy",
            _STRATEGY_OPTIONS[strategy_kind],
            default_strategy,
        )
        params["fill_value"] = _text(
            "Fill value",
            0 if kind == KIND_NUMERIC else "Missing",
            "Only used when the strategy is “Constant value”.",
        )

    if action in {"scale", "impute_scale", "impute_clip_scale", "impute_log_scale"}:
        params["method"] = _select(
            "Scaling method",
            _SCALE_METHODS,
            "robust" if "clip" in action else "standard",
        )

    if action in {"impute_clip", "impute_clip_scale"}:
        params["factor"] = _select(
            "IQR fence factor",
            [("1.5", "1.5 × IQR (standard)"), ("3.0", "3.0 × IQR (conservative)")],
            "1.5",
        )

    if action == "outlier_remove":
        params["factor"] = _select(
            "IQR fence factor",
            [("1.5", "1.5 × IQR (standard)"), ("3.0", "3.0 × IQR (conservative)")],
            "1.5",
        )

    if action == "bin":
        params["n_bins"] = _number("Number of buckets", 5, 2, 20)
        params["bin_strategy"] = _select(
            "Binning strategy",
            [("quantile", "Quantile (equal counts)"), ("uniform", "Uniform (equal width)")],
            "quantile",
        )

    if action == "encode":
        params["min_frequency"] = _select(
            "Rare-category threshold",
            [
                ("0.005", "Below 0.5 % of rows"),
                ("0.01", "Below 1 % of rows"),
                ("0.05", "Below 5 % of rows"),
            ],
            "0.01",
        )

    if action == "datetime_expand":
        params["components"] = _multiselect(
            "Date parts to extract",
            _DATETIME_COMPONENTS,
            ["year", "month", "day", "dayofweek"],
        )

    return params


def available_actions(kind: str) -> list[dict[str, Any]]:
    """Serializable list of actions valid for a column kind (UI-ready)."""
    actions: list[dict[str, Any]] = []
    for key, spec in _SPECS.items():
        if kind not in spec["kinds"]:
            continue
        params = _params_for(key, kind)
        actions.append(
            {
                "action": key,
                "label": spec["label"],
                "category": spec["category"],
                "category_label": CATEGORY_LABELS.get(spec["category"], spec["category"]),
                "description": spec["description"],
                "params": params,
                "default_params": {
                    name: control["default"] for name, control in params.items()
                },
                "steps": build_steps(key, {name: control["default"] for name, control in params.items()}),
                "step_labels": [
                    STEP_LABELS.get(step["step"], step["step"].replace("_", " ").title())
                    for step in build_steps(key, {name: control["default"] for name, control in params.items()})
                ],
            }
        )
    return actions


def action_label(action: str) -> str:
    spec = _SPECS.get(action)
    if spec is None:
        raise PayloadError(
            f"Unknown cleaning action `{action}`.",
            hint="Pick one of the actions proposed by the analysis.",
        )
    return spec["label"]


def is_valid_action(action: str, kind: str) -> bool:
    spec = _SPECS.get(action)
    return bool(spec and kind in spec["kinds"])


def _step(name: str, **params: Any) -> dict[str, Any]:
    return {"step": name, "params": params}


def build_steps(action: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Compile an action into the ordered list of pipeline steps it implies."""
    if action not in _SPECS:
        raise PayloadError(
            f"Unknown cleaning action `{action}`.",
            hint="Pick one of the actions proposed by the analysis.",
        )
    raw = dict(params or {})
    spec_params = _SPECS[action]["params"]
    merged: dict[str, Any] = {}
    for name, control in spec_params.items():
        merged[name] = raw.get(name, control["default"])
    for name, value in raw.items():
        merged.setdefault(name, value)

    if action in ("none", "drop", "outlier_remove"):
        return []

    if action == "impute":
        return [_step("impute", strategy=merged.get("strategy", "median"), fill_value=merged.get("fill_value"))]

    if action == "scale":
        return [_step("scale", method=merged.get("method", "standard"))]

    if action == "impute_scale":
        return [
            _step("impute", strategy=merged.get("strategy", "median"), fill_value=merged.get("fill_value")),
            _step("scale", method=merged.get("method", "standard")),
        ]

    if action == "impute_clip":
        return [
            _step("impute", strategy=merged.get("strategy", "median"), fill_value=merged.get("fill_value")),
            _step("outlier_clip", factor=float(merged.get("factor", 1.5))),
        ]

    if action == "impute_clip_scale":
        return [
            _step("impute", strategy=merged.get("strategy", "median"), fill_value=merged.get("fill_value")),
            _step("outlier_clip", factor=float(merged.get("factor", 1.5))),
            _step("scale", method=merged.get("method", "robust")),
        ]

    if action == "impute_log_scale":
        return [
            _step("impute", strategy=merged.get("strategy", "median"), fill_value=merged.get("fill_value")),
            _step("log", offset="auto"),
            _step("scale", method=merged.get("method", "standard")),
        ]

    if action == "bin":
        return [
            _step("impute", strategy=merged.get("strategy", "median"), fill_value=merged.get("fill_value")),
            _step(
                "bin",
                n_bins=int(merged.get("n_bins", 5)),
                strategy=str(merged.get("bin_strategy", "quantile")),
            ),
        ]

    if action == "encode":
        return [
            _step("impute", strategy=merged.get("strategy", "most_frequent"), fill_value=merged.get("fill_value")),
            _step("rare_group", min_frequency=float(merged.get("min_frequency", 0.01))),
            _step("onehot"),
        ]

    if action == "ordinal_encode":
        return [
            _step("impute", strategy=merged.get("strategy", "most_frequent"), fill_value=merged.get("fill_value")),
            _step("ordinal"),
        ]

    if action == "frequency_encode":
        return [
            _step("impute", strategy=merged.get("strategy", "most_frequent"), fill_value=merged.get("fill_value")),
            _step("frequency"),
        ]

    if action == "datetime_expand":
        components = merged.get("components") or ["year", "month", "day", "dayofweek"]
        if isinstance(components, str):
            components = [part for part in components.split(",") if part]
        return [
            _step("impute", strategy=merged.get("strategy", "most_frequent"), fill_value=merged.get("fill_value")),
            _step("datetime_expand", components=list(components)),
        ]

    raise PayloadError(f"Action `{action}` has no compiled pipeline definition.")


def step_label(step_name: str) -> str:
    return STEP_LABELS.get(step_name, step_name.replace("_", " ").title())


def describe_steps(steps: list[dict[str, Any]]) -> list[str]:
    return [step_label(step["step"]) for step in steps]


# Backwards-friendly alias used by the planner for kind validation.
ACTION_KINDS: dict[str, list[str]] = {key: list(spec["kinds"]) for key, spec in _SPECS.items()}
