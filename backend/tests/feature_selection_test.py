"""Feature-selection test suite (no HTTP server required).

Run with::

    cd backend && ../.venv/bin/python tests/feature_selection_test.py

Covers the three families (filter · wrapper · embedded), the payload contract
kept/dropped/excluded, the strict Pydantic request models and the four
router endpoints (meta / run / apply / download) against a real in-memory
dataset session.
"""

from __future__ import annotations

import io
import sys
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError                      # noqa: E402

from app.core.feature_selection import (                 # noqa: E402
    resolve_task,
    run_feature_selection,
)
from app.errors import DataError, PayloadError           # noqa: E402
from app.routers.dataset import _session_state           # noqa: E402
from app.routers import features as features_router      # noqa: E402
from app.schemas import (                                # noqa: E402
    ApplySelectionRequest,
    ConfigureRequest,
    FeatureSelectionRequest,
    FilterParams,
)
from app.store import store                              # noqa: E402

FAILURES: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    marker = "PASS" if condition else "FAIL"
    print(f"  [{marker}] {label}" + (f" — {detail}" if detail else ""))
    if not condition:
        FAILURES.append(label)


def expect_error(label: str, error_type: type[Exception], fn, *args, **kwargs) -> None:
    """Assert that calling ``fn`` raises exactly ``error_type``."""
    try:
        fn(*args, **kwargs)
    except error_type:
        check(label, True)
        return
    except Exception as exc:  # noqa: BLE001 - wrong error type is a failure
        check(label, False, f"raised {type(exc).__name__} instead of {error_type.__name__}")
        return
    check(label, False, f"no {error_type.__name__} raised")


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #
def make_classification_frame() -> pd.DataFrame:
    """5 scorable features (2 informative) + 3 unscorable + a binary target."""
    rng = np.random.default_rng(7)
    n = 400
    strong = rng.normal(0, 1, n)
    weak = 0.4 * strong + rng.normal(0, 1, n)
    noise = rng.normal(0, 1, n)
    constant = np.full(n, 3.0)
    colour = rng.choice(["red", "green", "blue"], n)
    y = (strong + 0.6 * (colour == "red") + rng.normal(0, 0.6, n) > 0).astype(int)
    return pd.DataFrame(
        {
            "strong": strong,
            "weak": weak,
            "noise": noise,
            "constant": constant,
            "colour": colour,
            "row_id": np.arange(n),                                  # identifier
            "when": pd.date_range("2023-01-01", periods=n, freq="h"),  # datetime
            "notes": ["a long free-text note that needs NLP " * 3] * n,  # text
            "target": y,
        }
    )


def make_regression_frame() -> pd.DataFrame:
    """Continuous target with one strong, one weak and one noise feature."""
    rng = np.random.default_rng(11)
    n = 350
    a = rng.normal(0, 1, n)
    b = rng.normal(0, 1, n)
    noise = rng.normal(0, 1, n)
    size = rng.choice(["x", "y", "z"], n)
    price = 100 + 25 * a - 10 * b + rng.normal(0, 5, n)
    return pd.DataFrame({"a": a, "b": b, "noise": noise, "size": size, "price": price})


CLS = make_classification_frame()
REG = make_regression_frame()

FILTER_THRESHOLD = {"metric": "auto", "selection": "threshold", "threshold": 0.2, "top_k": 5}
FILTER_TOPK = {"metric": "auto", "selection": "topk", "threshold": 0.05, "top_k": 2}


def run(frame, target, task, method, params):
    return run_feature_selection(frame, target=target, task=task, method=method, params=params)


# --------------------------------------------------------------------------- #
# A — task resolution & preparation guards
# --------------------------------------------------------------------------- #
def test_task_and_guards() -> None:
    print("\nA. task resolution & guards")
    check(
        "numeric target with >20 uniques → regression",
        resolve_task(REG["price"], "numeric") == "regression",
    )
    check(
        "numeric target with few uniques → classification",
        resolve_task(pd.Series([1, 2, 3] * 40), "numeric") == "classification",
    )
    check(
        "categorical target → classification",
        resolve_task(CLS["colour"], "categorical") == "classification",
    )

    expect_error(
        "unknown target raises DataError",
        DataError,
        run, CLS, "does_not_exist", "classification", "filter", FILTER_THRESHOLD,
    )
    single = CLS.copy()
    single["target"] = 1
    expect_error(
        "single-class target raises DataError",
        DataError,
        run, single, "target", "classification", "filter", FILTER_THRESHOLD,
    )
    expect_error(
        "regression on a categorical target raises DataError",
        DataError,
        run, REG, "size", "regression", "filter", FILTER_THRESHOLD,
    )
    tiny = CLS.head(10).copy()
    expect_error(
        "too few labelled rows raises PayloadError",
        PayloadError,
        run, tiny, "target", "classification", "filter", FILTER_THRESHOLD,
    )
    expect_error(
        "unknown method raises PayloadError",
        PayloadError,
        run, CLS, "target", "classification", "magic", FILTER_THRESHOLD,
    )
    expect_error(
        "accuracy metric on a regression target raises PayloadError",
        PayloadError,
        run, REG, "price", "regression", "wrapper",
        {"strategy": "forward", "metric": "accuracy", "estimator": "linear",
         "n_features": 2, "min_improvement": 0.001, "max_steps": 5},
    )
    expect_error(
        "r2 metric on a classification target raises PayloadError",
        PayloadError,
        run, CLS, "target", "classification", "wrapper",
        {"strategy": "forward", "metric": "r2", "estimator": "linear",
         "n_features": 2, "min_improvement": 0.001, "max_steps": 5},
    )


# --------------------------------------------------------------------------- #
# B — FILTER method
# --------------------------------------------------------------------------- #
def test_filter() -> None:
    print("\nB. filter method")
    result = run(CLS, "target", "classification", "filter", FILTER_THRESHOLD)
    features = {f["feature"]: f for f in result["features"]}

    check("summary counts add up",
          result["summary"]["features_total"]
          == result["summary"]["features_kept"]
          + result["summary"]["features_dropped"]
          + result["summary"]["features_excluded"])
    check("every score lives in [0, 1]",
          all(0.0 <= f["score"] <= 1.0 for f in result["features"] if f["eligible"]))
    check("strong feature kept at threshold 0.2", features["strong"]["kept"])
    check("noise feature dropped at threshold 0.2", not features["noise"]["kept"])
    check("constant feature scores 0 and is dropped",
          features["constant"]["score"] == 0.0 and not features["constant"]["kept"])
    check("auto metric pairs numeric → pearson",
          features["strong"]["metric"] == "pearson")
    check("auto metric pairs categorical → chi2",
          features["colour"]["metric"] == "chi2")
    check("chi2 reports a p-value and Cramér's V",
          features["colour"]["p_value"] is not None and "Cramér" in features["colour"]["detail"])
    check("identifier / datetime / text columns are excluded",
          {e["feature"] for e in result["excluded"]} == {"row_id", "when", "notes"})
    check("excluded columns carry a reason",
          all(e["reason"] for e in result["features"] if not e["eligible"]))
    check("ranks are unique 1..n and the list is rank-ordered",
          [f["rank"] for f in result["features"] if f["eligible"]]
          == list(range(1, result["summary"]["features_scored"] + 1)))
    check("kept ∪ dropped ∪ excluded covers every column",
          len(result["features"]) == CLS.shape[1] - 1)

    topk = run(CLS, "target", "classification", "filter", FILTER_TOPK)
    check("top-K keeps exactly K features", topk["summary"]["features_kept"] == 2)
    check("top-K keeps the most relevant feature first",
          topk["features"][0]["feature"] == "strong" and topk["features"][0]["rank"] == 1)

    again = run(CLS, "target", "classification", "filter", FILTER_THRESHOLD)
    check("runs are reproducible (identical kept list)",
          again["kept"] == result["kept"])

    # --- regression target -------------------------------------------------
    reg = run(REG, "price", "regression", "filter", FILTER_THRESHOLD)
    reg_metrics = set(reg["metrics_used"])
    check("regression auto: numeric → pearson, categorical → mutual_info",
          reg_metrics == {"pearson", "mutual_info"}, str(sorted(reg_metrics)))
    check("regression keeps the strongly correlated feature",
          "a" in reg["kept"] and "b" in reg["kept"])
    check("regression drops the noise feature", "noise" not in reg["kept"])

    # χ² is undefined for a continuous target → falls back to MI with a note.
    fallback = run(REG, "price", "regression", "filter",
                   {"metric": "chi2", "selection": "topk", "threshold": 0.05, "top_k": 3})
    check("forced χ² on a regression target falls back to mutual information",
          fallback["metrics_used"] == ["mutual_info"])
    check("the fallback is explained in the feature detail",
          any("χ² needs a classification target" in f["detail"]
              for f in fallback["features"] if f["eligible"]))

    # --- mutual information on a classification target ---------------------
    mi = run(CLS, "target", "classification", "filter",
             {"metric": "mutual_info", "selection": "topk", "threshold": 0.05, "top_k": 3})
    check("mutual information runs and stays bounded",
          all(0.0 <= f["score"] <= 1.0 for f in mi["features"] if f["eligible"]))
    check("mutual information ranks the informative feature first",
          mi["features"][0]["feature"] == "strong")

    # --- edge case: threshold = 1 keeps nothing (int must validate) --------
    params = FilterParams(threshold=1, top_k=3)  # JSON `1` (int) must be accepted
    check("integer threshold coerced to float by the schema",
          isinstance(params.threshold, float) and params.threshold == 1.0)
    strict = run(CLS, "target", "classification", "filter", params.model_dump())
    check("threshold = 1 keeps nothing and warns",
          strict["summary"]["features_kept"] == 0
          and any("No feature passed" in w for w in strict["warnings"]))


# --------------------------------------------------------------------------- #
# C — WRAPPER method
# --------------------------------------------------------------------------- #
def test_wrapper() -> None:
    print("\nC. wrapper method")

    forward = run(CLS, "target", "classification", "wrapper",
                  {"strategy": "forward", "metric": "f1", "estimator": "linear",
                   "n_features": 3, "min_improvement": 0.0001, "max_steps": 10})
    check("forward keeps a subset of the candidates",
          0 < len(forward["kept"]) <= 3, str(forward["kept"]))
    check("forward prefers the informative features",
          "strong" in forward["kept"] and "noise" not in forward["kept"], str(forward["kept"]))
    check("history starts at n=0 (null-model baseline)",
          forward["history"][0]["n_features"] == 0 and forward["history"][0]["action"] == "start")
    check("every history step adds one feature",
          all(h["action"] == "start" or h["n_features"] == i
              for i, h in enumerate(forward["history"])))
    check("history reports the validation score each step",
          all("score" in h and "value" in h for h in forward["history"]))
    check("baseline (null model) is reported",
          forward["baseline_score"] is not None and forward["baseline_score"] < 1.0)
    check("final score >= baseline", forward["final_score"] >= forward["baseline_score"] - 1e-9)
    check("kept list is rank-ordered by usefulness",
          [f["feature"] for f in forward["features"] if f["eligible"]][0] == "strong")
    check("evaluations counter is present and sane",
          0 < forward["evaluations"] <= 600)

    backward = run(CLS, "target", "classification", "wrapper",
                   {"strategy": "backward", "metric": "accuracy", "estimator": "linear",
                    "n_features": 2, "min_improvement": 0.0, "max_steps": 10})
    check("backward stops at exactly K when the budget allows",
          len(backward["kept"]) == 2, str(backward["kept"]))
    check("backward drops the noise feature", "noise" not in backward["kept"])
    check("backward history shrinks by one feature per step",
          all(h2["n_features"] == h1["n_features"] - 1
              for h1, h2 in zip(backward["history"], backward["history"][1:])))

    rfe = run(CLS, "target", "classification", "wrapper",
              {"strategy": "rfe", "metric": "f2", "estimator": "random_forest",
               "n_features": 3, "min_improvement": 0.0, "max_steps": 10})
    check("rfe stops at exactly K features",
          len(rfe["kept"]) == 3, str(rfe["kept"]))
    check("rfe keeps the strongly informative feature", "strong" in rfe["kept"])
    check("rfe eliminates at least the constant feature",
          "constant" not in rfe["kept"])
    check("rfe history actions are start/remove",
          {h["action"] for h in rfe["history"]} <= {"start", "remove"})

    # --- regression wrapper ------------------------------------------------
    reg = run(REG, "price", "regression", "wrapper",
              {"strategy": "forward", "metric": "r2", "estimator": "linear",
               "n_features": 3, "min_improvement": 0.0001, "max_steps": 8})
    check("regression forward keeps the informative features",
          "a" in reg["kept"] and "noise" not in reg["kept"], str(reg["kept"]))
    check("regression forward reaches a positive R²", reg["final_score"] > 0.3,
          f'{reg["final_score"]:.3f}')

    rmse = run(REG, "price", "regression", "wrapper",
               {"strategy": "forward", "metric": "rmse", "estimator": "linear",
                "n_features": 2, "min_improvement": 0.0001, "max_steps": 6})
    check("rmse run reports native RMSE in `value`",
          rmse["final_value"] > 0 and rmse["final_value"] != rmse["final_score"])
    check("rmse run warns about the sign flip",
          any("RMSE" in w for w in rmse["warnings"]))


# --------------------------------------------------------------------------- #
# D — EMBEDDED method
# --------------------------------------------------------------------------- #
def test_embedded() -> None:
    print("\nD. embedded method")

    rf = run(CLS, "target", "classification", "embedded",
             {"estimator": "random_forest", "selection": "threshold",
              "threshold": 0.2, "top_k": 10})
    check("random-forest keeps the strong feature", "strong" in rf["kept"], str(rf["kept"]))
    check("random-forest drops the noise feature", "noise" not in rf["kept"])
    check("random-forest drops the low-importance colour feature",
          "colour" not in rf["kept"])
    check("relative importances sum to ≈ 1",
          abs(sum(f["score"] for f in rf["features"] if f["eligible"]) - 1.0) < 1e-3)
    check("model class name is reported", rf["model"] == "RandomForestClassifier")
    check("importance detail mentions the weight type",
          all("impurity importance" in f["detail"] for f in rf["features"] if f["eligible"]))

    rf_top = run(CLS, "target", "classification", "embedded",
                 {"estimator": "random_forest", "selection": "topk",
                  "threshold": 0.02, "top_k": 2})
    check("random-forest top-K keeps the two most important features",
          set(rf_top["kept"]) == {"strong", "weak"}, str(rf_top["kept"]))

    lasso = run(CLS, "target", "classification", "embedded",
                {"estimator": "lasso", "selection": "topk", "threshold": 0.02, "top_k": 3})
    check("lasso top-K keeps exactly 3", len(lasso["kept"]) == 3, str(lasso["kept"]))
    check("lasso keeps the strong feature", "strong" in lasso["kept"])
    check("lasso detail mentions |coefficient|",
          all("|coefficient|" in f["detail"] for f in lasso["features"] if f["eligible"]))

    ridge = run(REG, "price", "regression", "embedded",
                {"estimator": "ridge", "selection": "threshold",
                 "threshold": 0.05, "top_k": 10})
    check("regression ridge keeps the correlated features",
          "a" in ridge["kept"] and "noise" not in ridge["kept"], str(ridge["kept"]))
    check("regression ridge model reported", ridge["model"] == "Ridge")


# --------------------------------------------------------------------------- #
# E — Pydantic request contracts (strict mode)
# --------------------------------------------------------------------------- #
def test_schemas() -> None:
    print("\nE. request schemas")

    minimal = FeatureSelectionRequest(method="filter", target="target")
    check("minimal body uses server-side defaults",
          minimal.task == "auto" and minimal.filter is None)
    check("threshold int coerced to float",
          FilterParams(threshold=1).threshold == 1.0)

    expect_error("threshold > 1 rejected", ValidationError,
                 FilterParams, threshold=1.5)
    expect_error("threshold < 0 rejected", ValidationError,
                 FilterParams, threshold=-0.2)
    expect_error("unknown metric rejected", ValidationError,
                 FilterParams, metric="spearman")
    expect_error("empty target rejected", ValidationError,
                 FeatureSelectionRequest, method="filter", target="   ")
    expect_error("unknown field rejected", ValidationError,
                 FeatureSelectionRequest, method="filter", target="y", foo=1)
    expect_error("empty keep-list rejected", ValidationError,
                 ApplySelectionRequest, features=[])
    expect_error("blank column names stripped to empty → rejected", ValidationError,
                 ApplySelectionRequest, features=["  "])

    apply = ApplySelectionRequest(features=[" a ", "b", "a", "", "c"])
    check("apply dedupes and strips column names",
          apply.features == ["a", "b", "c"], str(apply.features))

    from app.schemas import EmbeddedParams, WrapperParams
    check("wrapper defaults are sane",
          WrapperParams().strategy == "forward" and WrapperParams().metric == "accuracy")
    check("embedded defaults are sane",
          EmbeddedParams().estimator == "random_forest"
          and EmbeddedParams().selection == "threshold")
    expect_error("wrapper min_improvement < 0 rejected", ValidationError,
                 WrapperParams, min_improvement=-1)
    expect_error("wrapper unknown strategy rejected", ValidationError,
                 WrapperParams, strategy="sideways")


# --------------------------------------------------------------------------- #
# F — router endpoints (meta / run / apply / download)
# --------------------------------------------------------------------------- #
def test_router() -> None:
    print("\nF. router endpoints")
    from app.routers.dataset import configure_dataset

    frame = make_classification_frame().drop(columns=["notes", "when", "row_id"])

    # Upload through the real store (auto-registers a session with a fresh id).
    session = store.create("sample.csv", frame,
                           size_bytes=int(frame.memory_usage(deep=True).sum()))
    dataset_id = session.dataset_id
    body = ConfigureRequest(learning_type="supervised", target="target")
    try:
        configure_dataset(dataset_id, body)
        check("configure succeeded", True)
    except Exception as exc:  # noqa: BLE001
        check("configure succeeded", False, f"{type(exc).__name__}: {exc}")
        return

    # --- meta --------------------------------------------------------------
    meta = features_router.feature_selection_meta(dataset_id, target="target")
    check("meta lists every column", len(meta["columns"]) == frame.shape[1])
    check("meta suggests classification for the target",
          meta["target"]["suggested_task"] == "classification")
    check("meta reports the class distribution",
          len(meta["target"]["classes"]) == 2 and meta["target"]["classes"][0]["count"] > 0)
    check("meta echoes the configured default target",
          meta["defaults"]["target"] == "target")

    meta_reg = features_router.feature_selection_meta(dataset_id, target="strong")
    check("meta suggests regression for a continuous column",
          meta_reg["target"]["suggested_task"] == "regression")
    check("meta reports numeric stats for a regression target",
          meta_reg["target"]["stats"] is not None and "mean" in meta_reg["target"]["stats"])

    expect_error("meta rejects an unknown target", DataError,
                 features_router.feature_selection_meta, dataset_id, target="nope")

    # --- run ---------------------------------------------------------------
    body = FeatureSelectionRequest(method="filter", target="target",
                                   filter=FilterParams(metric="auto", threshold=0.2))
    result = features_router.run_selection(dataset_id, body)
    check("run returns the scored payload", result["summary"]["features_kept"] > 0)
    check("run resolves auto → classification", result["task"] == "classification")
    check("run stamps dataset_id and filename",
          result["dataset_id"] == dataset_id and result["filename"] == "sample.csv")
    check("run persists on the session", session.feature_selection is not None)
    check("run clears any previous keep-list", session.selected_features is None)

    state = _session_state(session)
    check("state exposes feature_selection for restore",
          state.feature_selection is not None and state.feature_selection["method"] == "filter")
    check("state exposes selected_features (null until applied)",
          state.selected_features is None)

    # --- apply -------------------------------------------------------------
    keep = result["kept"]
    applied = features_router.apply_selection(dataset_id,
                                              ApplySelectionRequest(features=keep + ["target"]))
    # `selected_features` holds feature columns only — the target is exported
    # automatically and must not appear in the keep-list.
    check("apply keeps the requested columns in original order",
          applied["selected_features"] == [c for c in frame.columns
                                           if c in set(keep) and c != "target"],
          str(applied["selected_features"]))
    check("apply reports the dropped columns (target excluded)",
          set(applied["dropped_features"])
          == set(frame.columns) - set(applied["selected_features"]) - {"target"},
          str(applied["dropped_features"]))
    check("apply persists on the session", session.selected_features is not None)

    state = _session_state(session)
    check("state restores selected_features after apply",
          state.selected_features == applied["selected_features"])

    expect_error("apply rejects a keep-list of only the target", PayloadError,
                 features_router.apply_selection, dataset_id,
                 ApplySelectionRequest(features=["target"]))
    expect_error("apply rejects unknown columns", DataError,
                 features_router.apply_selection, dataset_id,
                 ApplySelectionRequest(features=["strong", "ghost_column"]))

    # --- download ----------------------------------------------------------
    csv_response = features_router.download_selected_dataset(dataset_id, format="csv")
    exported = pd.read_csv(io.BytesIO(csv_response.body))
    expected_columns = [c for c in frame.columns
                        if c in set(applied["selected_features"]) or c == "target"]
    check("csv export has exactly kept + target columns",
          list(exported.columns) == expected_columns, str(list(exported.columns)))
    check("csv export keeps every row", len(exported) == len(frame))
    check("csv export sets an attachment filename",
          "sample_selected.csv" in csv_response.headers["content-disposition"])
    check("csv export is UTF-8 with BOM", csv_response.body[:3] == b"\xef\xbb\xbf")

    xlsx_response = features_router.download_selected_dataset(dataset_id, format="xlsx")
    check("xlsx export returns bytes", len(xlsx_response.body) > 1000)
    check("xlsx export uses the xlsx media type", "spreadsheetml" in xlsx_response.media_type)

    # A fresh session without an applied selection must refuse to export.
    fresh = store.create("fresh.csv", frame.copy(),
                         size_bytes=int(frame.memory_usage(deep=True).sum()))
    fresh_id = fresh.dataset_id
    expect_error("apply refuses without a prior run", PayloadError,
                 features_router.apply_selection, fresh_id,
                 ApplySelectionRequest(features=["strong"]))
    fresh.feature_selection = dict(result)  # run happened, but nothing applied
    expect_error("download refuses before apply", PayloadError,
                 features_router.download_selected_dataset, fresh_id, format="csv")

    # --- invalidation on target change -------------------------------------
    fresh.feature_selection = dict(result)
    fresh.selected_features = ["strong"]
    configure_dataset(fresh_id, ConfigureRequest(learning_type="supervised",
                                                 target="strong"))
    check("changing the target clears feature_selection",
          fresh.feature_selection is None)
    check("changing the target clears selected_features",
          fresh.selected_features is None)

    # Cleanup so other suites start from a clean store.
    store.delete(dataset_id)
    store.delete(fresh_id)


# --------------------------------------------------------------------------- #
def main() -> int:
    print("Feature selection test suite")
    print("=" * 60)
    for step in (test_task_and_guards, test_filter, test_wrapper,
                 test_embedded, test_schemas, test_router):
        try:
            step()
        except Exception:  # noqa: BLE001 - a crashing step must not hide the rest
            traceback.print_exc()
            FAILURES.append(step.__name__)
    print("\n" + "=" * 60)
    if FAILURES:
        print(f"RESULT: {len(FAILURES)} FAILURE(S)")
        for failure in FAILURES:
            print(f"  - {failure}")
        return 1
    print("RESULT: ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
