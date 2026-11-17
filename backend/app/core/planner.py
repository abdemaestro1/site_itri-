"""Turns user decisions into a validated, executable cleaning plan.

The planner sits between the analysis (what is wrong) and the executor (what
actually happens). It is the only place where a decision is validated against
the column kind, where automatic safety nets are added (defensive imputation
before a scaler/encoder) and where the final step list per feature is
compiled — so the executor can stay a dumb, reliable machine.
"""

from __future__ import annotations

from typing import Any

from ..errors import PayloadError
from . import actions as action_catalog
from .anomalies import analyze_dataset
from .kinds import KIND_NUMERIC, detect_kind

# Steps that blow up (or silently produce garbage) if the column still holds NaN.
_NEEDS_NO_NAN = {
    "scale",
    "onehot",
    "ordinal",
    "frequency",
    "log",
    "bin",
    "outlier_clip",
}

_STEP_LABEL = action_catalog.step_label


def default_decisions(analysis: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Extract ``feature -> {action, params, status}`` from an analysis payload."""
    decisions: dict[str, dict[str, Any]] = {}
    for feature in analysis.get("features", []):
        if feature.get("role") == "target":
            continue
        recommendation = feature["recommendation"]
        decisions[feature["name"]] = {
            "action": recommendation["action"],
            "params": dict(recommendation.get("params", {})),
            "status": "recommended",
        }
    return decisions


def _resolve_status(
    action: str,
    params: dict[str, Any],
    recommendation: dict[str, Any],
    was_given: bool,
) -> str:
    if action == "none":
        return "bypassed" if was_given or recommendation["action"] != "none" else "recommended"
    if action == "drop":
        return "dropped"
    if not was_given:
        return "recommended"
    if action == recommendation["action"] and _params_match(params, recommendation.get("params", {})):
        return "recommended"
    return "custom"


def _params_match(left: dict[str, Any], right: dict[str, Any]) -> bool:
    """Compare only the keys that carry a meaning for the chosen action."""
    for key, value in (right or {}).items():
        if str(left.get(key)) != str(value):
            return False
    return True


def _estimate_output_columns(frame: Any, feature: str, steps: list[dict[str, Any]]) -> int:
    kinds = {step["step"] for step in steps}
    if "onehot" in kinds:
        try:
            cardinality = int(frame[feature].nunique(dropna=True))
        except (KeyError, TypeError):  # pragma: no cover - defensive
            cardinality = 1
        # Rare categories are merged into a single bucket, and an upper bound
        # keeps the estimate sane on high-cardinality columns.
        return max(1, min(cardinality + 1, 200))
    if "datetime_expand" in kinds:
        for step in steps:
            if step["step"] == "datetime_expand":
                return max(1, len(step["params"].get("components", [])))
    return 1


def build_plan(
    frame: Any,
    analysis: dict[str, Any],
    *,
    dataset_id: str,
    target: str | None,
    learning_type: str | None,
    decisions: dict[str, dict[str, Any]],
    options: dict[str, bool],
) -> dict[str, Any]:
    """Compile the full plan: per-feature steps + row-level operations."""
    features_by_name = {feature["name"]: feature for feature in analysis.get("features", [])}
    warnings: list[str] = []
    columns: list[dict[str, Any]] = []
    dropped_columns: list[str] = []
    transformed_columns: list[str] = []
    outlier_remove_ops: list[dict[str, Any]] = []
    estimated_output = 0

    drop_duplicates = bool(options.get("drop_duplicates", True))
    drop_missing_target = bool(options.get("drop_missing_target", True))
    if not (learning_type == "supervised" and target):
        drop_missing_target = False

    for column in frame.columns:
        name = str(column)
        feature = features_by_name.get(name)
        kind = feature["kind"] if feature else detect_kind(frame[column], name)
        recommendation = (
            feature["recommendation"]
            if feature
            else {"action": "none", "label": "Bypass (keep as-is)", "params": {}, "rationale": ""}
        )

        # ------------------------- the target ------------------------------ #
        if name == target:
            columns.append(
                {
                    "feature": name,
                    "kind": kind,
                    "action": "none",
                    "label": "Target — excluded from all transformations",
                    "steps": [],
                    "step_labels": [],
                    "status": "target",
                    "rationale": recommendation.get("rationale"),
                    "params": {},
                }
            )
            estimated_output += 1
            continue

        # ---------------------- resolve the decision ------------------------ #
        decision = decisions.get(name)
        was_given = decision is not None
        action = decision["action"] if was_given else recommendation["action"]
        params = dict(decision["params"]) if was_given else dict(recommendation.get("params", {}))

        if not action_catalog.is_valid_action(action, kind):
            warnings.append(
                f"`{name}`: the action **{action}** does not apply to a {kind} column — "
                f"reverted to the recommendation `{recommendation['action']}`."
            )
            action = recommendation["action"]
            params = dict(recommendation.get("params", {}))
            was_given = False

        try:
            steps = action_catalog.build_steps(action, params)
        except PayloadError as exc:  # pragma: no cover - validated above
            warnings.append(f"`{name}`: {exc.message} Reverted to the recommendation.")
            action = recommendation["action"]
            params = dict(recommendation.get("params", {}))
            steps = action_catalog.build_steps(action, params)
            was_given = False

        # ------------------- automatic safety net --------------------------- #
        step_names = {step["step"] for step in steps}
        if step_names & _NEEDS_NO_NAN and "impute" not in step_names:
            missing = int(frame[column].isna().sum())
            if missing > 0:
                strategy = "median" if kind == KIND_NUMERIC else "most_frequent"
                steps.insert(
                    0,
                    {"step": "impute", "params": {"strategy": strategy, "fill_value": None}},
                )
                warnings.append(
                    f"`{name}`: {missing} missing value(s) detected — an automatic "
                    f"**{strategy}** imputation was inserted before "
                    f"{', '.join(sorted(step_names))} so no transformer ever receives NaN."
                )

        # --------------------- row-level operations ------------------------- #
        if action == "outlier_remove":
            try:
                factor = float(params.get("factor", 1.5))
            except (TypeError, ValueError):
                factor = 1.5
            outlier_remove_ops.append({"feature": name, "factor": factor})

        status = _resolve_status(action, params, recommendation, was_given)
        label = action_catalog.action_label(action)
        if action == "none" and status == "recommended":
            label = "Bypass — no transformation needed"

        columns.append(
            {
                "feature": name,
                "kind": kind,
                "action": action,
                "label": label,
                "steps": steps,
                "step_labels": [_STEP_LABEL(step["step"]) for step in steps],
                "status": status,
                "rationale": recommendation.get("rationale"),
                "params": params,
            }
        )

        if action == "drop":
            dropped_columns.append(name)
        elif steps:
            transformed_columns.append(name)

        estimated_output += _estimate_output_columns(frame, name, steps)

    # --------------------------- global warnings ---------------------------- #
    if drop_duplicates:
        duplicates = int(frame.duplicated().sum())
        if duplicates == 0:
            drop_duplicates = False
    if drop_missing_target and target:
        missing_target = int(frame[target].isna().sum())
        if missing_target == 0:
            drop_missing_target = False

    if any(item["action"] == "none" for item in columns if item["status"] != "target"):
        bypassed = sum(
            1 for item in columns if item["action"] == "none" and item["status"] != "target"
        )
        warnings.append(
            f"{bypassed} feature(s) are bypassed: they keep their raw values in the exported file."
        )

    row_operations = {
        "drop_duplicates": drop_duplicates,
        "drop_missing_target": drop_missing_target,
        "outlier_remove": outlier_remove_ops,
    }

    return {
        "dataset_id": dataset_id,
        "columns": columns,
        "row_operations": row_operations,
        "dropped_columns": dropped_columns,
        "transformed_columns": transformed_columns,
        "warnings": warnings,
        "estimated_output_columns": estimated_output,
    }


def plan_from_session(session: Any, plan_request: Any) -> dict[str, Any]:
    """Convenience wrapper used by the routers (caches analysis on the session)."""
    if session.analysis is None:
        session.analysis = analyze_dataset(
            session.df,
            target=session.target,
            learning_type=session.learning_type,
            infinite_counts=session.infinite_counts,
        )
    decisions = {
        decision.feature: {"action": decision.action, "params": dict(decision.params)}
        for decision in plan_request.decisions
    }
    # Decisions that were never sent fall back to the stored ones, then to the
    # engine's recommendations — so partial updates behave predictably.
    merged = default_decisions(session.analysis)
    merged.update(session.decisions)
    merged.update(decisions)

    options = {
        "drop_duplicates": plan_request.drop_duplicates,
        "drop_missing_target": plan_request.drop_missing_target,
    }
    return build_plan(
        session.df,
        session.analysis,
        dataset_id=session.dataset_id,
        target=session.target,
        learning_type=session.learning_type,
        decisions=merged,
        options=options,
    )
