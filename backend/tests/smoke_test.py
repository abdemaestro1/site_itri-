"""End-to-end backend smoke test (no HTTP server required).

Run with::

    cd backend && python tests/smoke_test.py

It generates a deliberately messy dataset, then walks through import → EDA →
analysis → plan → preview → execution → report, asserting the properties that
matter most (clean output, correct imputation, **no leakage** across the
train/test split).
"""

from __future__ import annotations

import io
import sys
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.anomalies import analyze_dataset            # noqa: E402
from app.core.balancing import detect_imbalance          # noqa: E402
from app.core.executor import (                            # noqa: E402
    _fit_pipelines,
    _prepare_rows,
    _split_indices,
    build_preview,
    execute,
)
from app.core.loading import read_table                    # noqa: E402
from app.core.confusion import (                          # noqa: E402
    compute_confusion,
    detect_confusion_eligibility,
    fit_and_evaluate,
)
from app.core.planner import build_plan, default_decisions # noqa: E402
from app.core.profiling import build_profile               # noqa: E402
from app.core.reporting import build_report                # noqa: E402
from app.core.kinds import maybe_parse_datetimes           # noqa: E402

FAILURES: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    marker = "PASS" if condition else "FAIL"
    print(f"  [{marker}] {label}" + (f" — {detail}" if detail else ""))
    if not condition:
        FAILURES.append(label)


def make_messy_csv() -> bytes:
    rng = np.random.default_rng(42)
    n = 500

    ages = rng.normal(40, 12, n)
    ages[rng.choice(n, 40, replace=False)] = np.nan           # 8 % missing
    ages[rng.choice(n, 12, replace=False)] = 250              # extreme outliers

    heights = np.round(rng.normal(170, 8, n), 1)              # symmetric, clean
    heights[rng.choice(n, 50, replace=False)] = np.nan        # 10 % missing

    salaries = np.round(rng.lognormal(10.6, 0.7, n), 2)       # strongly skewed
    salaries[rng.choice(n, 25, replace=False)] = np.nan

    cities = rng.choice(
        ["Paris", "Lyon", "Marseille", "Nice", "Toulouse", "Nantes"], n, p=[0.4, 0.2, 0.15, 0.1, 0.1, 0.05]
    )
    cities = cities.astype(object)
    cities[rng.choice(n, 30, replace=False)] = None           # missing
    for index in rng.choice(n, 15, replace=False):            # ultra-rare levels
        cities[index] = f"Village-{index}"

    countries = [f"C{index:03d}" for index in rng.integers(0, 60, n)]

    dates = pd.Timestamp("2023-01-01") + pd.to_timedelta(
        rng.integers(0, 700, n), unit="D"
    )
    dates = np.array(dates.to_numpy(dtype="datetime64[ns]"), copy=True)
    dates[rng.choice(n, 20, replace=False)] = np.datetime64("NaT")

    scores = np.zeros(n)
    scores[:20] = rng.uniform(0, 1, 20)                      # near-zero variance

    comments = [
        "This product changed my life completely, the support team was fantastic "
        "and delivery arrived two days early without any issue at all."
        if rng.random() > 0.2
        else "Ok."
        for _ in range(n)
    ]

    target = rng.choice(["churn", "stay"], n, p=[0.12, 0.88]).astype(object)
    target[rng.choice(n, 6, replace=False)] = None           # missing labels

    frame = pd.DataFrame(
        {
            "row_id": np.arange(1, n + 1),
            "age": ages,
            "height": heights,
            "annual_salary": salaries,
            "city": cities,
            "country_code": countries,
            "signup_date": dates,
            "score": scores,
            "is_member": rng.choice([True, False], n).astype(object),
            "comments": comments,
            "churn_target": target,
        }
    )
    # exact duplicates
    duplicated = pd.concat([frame, frame.head(12)], ignore_index=True)
    duplicated = duplicated.sample(frac=1.0, random_state=7).reset_index(drop=True)

    buffer = io.StringIO()
    duplicated.to_csv(buffer, index=False, sep=";")
    return buffer.getvalue().encode("utf-8")


def main() -> int:
    print("=" * 78)
    print("1. IMPORT")
    print("=" * 78)
    raw = make_messy_csv()
    frame, warnings = read_table(raw, "customers.csv")
    frame, dt_warnings = maybe_parse_datetimes(frame)
    warnings += dt_warnings

    check("rows imported", len(frame) >= 500, f"{len(frame)} rows")
    check("columns imported", frame.shape[1] == 11, str(frame.shape[1]))
    check("`;` separator detected", any("separator" in w for w in warnings), "; ".join(warnings[:3]))
    check("signup_date parsed as datetime", pd.api.types.is_datetime64_any_dtype(frame["signup_date"]))
    check("duplicates detected", int(frame.duplicated().sum()) >= 12,
          f"{int(frame.duplicated().sum())} duplicates")

    print()
    print("=" * 78)
    print("2. EDA PROFILE")
    print("=" * 78)
    profile = build_profile(frame, target="churn_target", learning_type="supervised")
    check("overview populated", profile["overview"]["rows"] == len(frame))
    check("missing heatmap rows sampled", 0 < len(profile["missing"]["heatmap"]["row_labels"]) <= 120)
    check("correlation matrix built", len(profile["correlations"]["columns"]) >= 2,
          f"{len(profile['correlations']['columns'])} numeric columns")
    check("distributions generated", len(profile["distributions"]) >= 5,
          f"{len(profile['distributions'])} charts")
    check("target block has classes", profile["target_block"]["n_classes"] >= 2)
    check("statistics include percentiles",
          all(key in profile["statistics"][0] for key in ("p25", "median", "p75", "skew")))

    print()
    print("=" * 78)
    print("3. ANOMALY ANALYSIS")
    print("=" * 78)
    analysis = analyze_dataset(
        frame, target="churn_target", learning_type="supervised",
        infinite_counts=frame.attrs.get("infinite_counts", {}),
    )
    by_name = {feature["name"]: feature for feature in analysis["features"]}
    check("every feature analysed", len(analysis["features"]) == frame.shape[1])
    check("age flagged for outliers", any(a["type"] == "outliers" for a in by_name["age"]["anomalies"]))
    check("age flagged for missing", any(a["type"] == "missing_values" for a in by_name["age"]["anomalies"]))
    check("city flagged for rare categories",
          any(a["type"] == "rare_categories" for a in by_name["city"]["anomalies"]))
    check("comments recommended as drop", by_name["comments"]["recommendation"]["action"] == "drop")
    check("row_id recommended as drop", by_name["row_id"]["recommendation"]["action"] == "drop")
    check("target marked as target", by_name["churn_target"]["role"] == "target")
    check("justifications carry statistics",
          any("IQR" in a["justification"] for a in by_name["age"]["anomalies"]))
    check("dataset findings include duplicates",
          any(f["type"] == "duplicate_rows" for f in analysis["dataset_findings"]))
    check("missing target rows reported",
          any(f["type"] == "missing_target" for f in analysis["dataset_findings"]))
    check("action catalogue exposed", len(by_name["age"]["available_actions"]) >= 5)

    print()
    print("=" * 78)
    print("4. PLAN (default recommendations)")
    print("=" * 78)
    decisions = default_decisions(analysis)
    plan = build_plan(
        frame, analysis, dataset_id="test", target="churn_target",
        learning_type="supervised", decisions=decisions,
        options={"drop_duplicates": True, "drop_missing_target": True},
    )
    check("plan covers every column", len(plan["columns"]) == frame.shape[1])
    check("target excluded from transforms",
          next(c for c in plan["columns"] if c["feature"] == "churn_target")["status"] == "target")
    check("identifier dropped", "row_id" in plan["dropped_columns"])
    check("duplicate rows dropped by default", plan["row_operations"]["drop_duplicates"] is True)
    check("estimated output columns computed", plan["estimated_output_columns"] > 0)

    print()
    print("=" * 78)
    print("5. PREVIEW (before / after)")
    print("=" * 78)
    preview = build_preview(frame, plan, target="churn_target", learning_type="supervised", rows=8)
    check("before table has rows", len(preview["before"]["rows"]) == 8)
    check("after table has rows", len(preview["after"]["rows"]) >= 1)
    check("after has more columns (one-hot)", len(preview["after"]["columns"]) > len(preview["before"]["columns"]),
          f"{len(preview['before']['columns'])} → {len(preview['after']['columns'])}")
    check("preview explains the fit", any("fitted on" in note for note in preview["notes"]))

    print()
    print("=" * 78)
    print("6. EXECUTION + LEAKAGE CHECK")
    print("=" * 78)
    result = execute(frame, plan, target="churn_target", learning_type="supervised")
    clean = result.clean_df

    check("no NaN in imputed columns",
          int(clean[[c for c in clean.columns if c in ("age", "annual_salary", "city")]].isna().sum().sum()) == 0)
    check("rows reduced (duplicates + missing target)",
          len(clean) < len(frame), f"{len(frame)} → {len(clean)}")
    check("duplicate rows removed in output", int(clean.duplicated().sum()) == 0)
    check("split is stratified", result.split["strategy"] == "stratified")
    check("fit uses training rows only", result.split["fit_rows"] == result.split["train_rows"])
    check("metrics reported", result.metrics["missing_after"] <= result.metrics["missing_before"])

    # --- direct leakage assertion: the scaler's centre must equal the *train*
    # statistic and must differ from the full-data statistic ---------------- #
    work, _, _ = _prepare_rows(
        frame, target="churn_target",
        row_operations={"drop_duplicates": True, "drop_missing_target": True},
    )
    train_idx, test_idx, _, _ = _split_indices(
        work, target="churn_target", learning_type="supervised", test_size=0.2, random_state=42
    )
    pipelines, _, _ = _fit_pipelines(work, plan, train_idx)

    height_plan = next(c for c in plan["columns"] if c["feature"] == "height")
    impute_strategy = height_plan["steps"][0]["params"]["strategy"]
    scale_method = height_plan["steps"][1]["params"]["method"]
    scaler = pipelines["height"].named_steps["1_scale"]

    train_values = work.iloc[train_idx]["height"]
    full_values = work["height"]
    if impute_strategy == "mean":
        train_fill, full_fill = train_values.mean(), full_values.mean()
    elif impute_strategy == "median":
        train_fill, full_fill = train_values.median(), full_values.median()
    else:
        train_fill, full_fill = train_values.mode().iloc[0], full_values.mode().iloc[0]
    train_stat = train_values.fillna(train_fill)
    full_stat = full_values.fillna(full_fill)

    if scale_method == "robust":
        fitted, expected_train, expected_full = (
            float(scaler.center_[0]), float(train_stat.median()), float(full_stat.median())
        )
    elif scale_method == "minmax":
        fitted = float(scaler.data_min_[0])
        expected_train, expected_full = float(train_stat.min()), float(full_stat.min())
    else:
        fitted, expected_train, expected_full = (
            float(scaler.mean_[0]), float(train_stat.mean()), float(full_stat.mean())
        )

    check(
        f"scaler fitted on TRAIN {scale_method} statistic only",
        abs(fitted - expected_train) < 1e-9,
        f"fitted={fitted:.6f} train={expected_train:.6f} full={expected_full:.6f} "
        f"(strategy={impute_strategy}, method={scale_method})",
    )
    check(
        "train statistic differs from full-data statistic (would leak otherwise)",
        abs(expected_train - expected_full) > 1e-6,
        f"Δ={abs(expected_train - expected_full):.6f}",
    )
    check(
        "imputer fitted on TRAIN fill value only",
        abs(float(pipelines["height"].named_steps["0_impute"].fill_value_) - float(train_fill)) < 1e-9,
    )

    # target must be untouched
    original_targets = set(frame["churn_target"].dropna().astype(str).unique())
    exported_targets = set(clean["churn_target"].dropna().astype(str).unique()) \
        if "churn_target" in clean.columns else set()
    check("target column preserved untouched", exported_targets.issubset(original_targets),
          f"{sorted(exported_targets)}")

    print()
    print("=" * 78)
    print("7. CUSTOM DECISIONS")
    print("=" * 78)
    custom = dict(decisions)
    custom["annual_salary"] = {"action": "impute_log_scale", "params": {"strategy": "median", "method": "standard"}, "status": "custom"}
    custom["city"] = {"action": "frequency_encode", "params": {"strategy": "most_frequent"}, "status": "custom"}
    custom["is_member"] = {"action": "none", "params": {}, "status": "bypassed"}
    plan2 = build_plan(
        frame, analysis, dataset_id="test", target="churn_target",
        learning_type="supervised", decisions=custom,
        options={"drop_duplicates": True, "drop_missing_target": True},
    )
    by_feature = {c["feature"]: c for c in plan2["columns"]}
    check("custom log pipeline compiled",
          [s["step"] for s in by_feature["annual_salary"]["steps"]] == ["impute", "log", "scale"])
    check("custom frequency encoding compiled",
          [s["step"] for s in by_feature["city"]["steps"]] == ["impute", "frequency"])
    check("bypass keeps raw column", by_feature["is_member"]["status"] == "bypassed")
    check("invalid action rejected with warning",
          len(build_plan(
              frame, analysis, dataset_id="t", target="churn_target", learning_type="supervised",
              decisions={"city": {"action": "scale", "params": {}}, **{k: v for k, v in decisions.items() if k != "city"}},
              options={"drop_duplicates": False, "drop_missing_target": True},
          )["warnings"]) > 0)

    result2 = execute(frame, plan2, target="churn_target", learning_type="supervised")
    check("frequency-encoded output is numeric",
          pd.api.types.is_numeric_dtype(result2.clean_df["city"]))
    check("bypassed column keeps original dtype",
          bool(result2.clean_df["is_member"].dtype == object or
               pd.api.types.is_bool_dtype(result2.clean_df["is_member"].dtype)))

    print()
    print("=" * 78)
    print("8. EXCEL REPORT")
    print("=" * 78)
    report = build_report(
        filename="customers.csv",
        profile=profile,
        analysis=analysis,
        applied=result2.applied,
        execution={"metrics": result2.metrics, "split": result2.split},
        clean_df=result2.clean_df,
        learning_type="supervised",
        target="churn_target",
        task="classification",
    )
    check("report is a real xlsx (zip)", report[:2] == b"PK")
    sheets = pd.ExcelFile(io.BytesIO(report)).sheet_names
    expected = [
        "Dataset_Overview", "Feature_Summary", "Statistical_Metrics",
        "Missing_Values", "Anomalies", "Transformations", "Before_After",
        "Confusion_Matrix", "Clean_Data_Sample",
    ]
    check("all sheets present", sheets == expected, ", ".join(sheets))

    print()
    print("=" * 78)
    print("9. EDGE CASES")
    print("=" * 78)
    tiny = pd.DataFrame({"a": [1.0, 2.0, 3.0], "b": ["x", "y", "x"], "t": [0, 1, 0]})
    tiny_analysis = analyze_dataset(tiny, target="t", learning_type="supervised")
    tiny_plan = build_plan(
        tiny, tiny_analysis, dataset_id="tiny", target="t", learning_type="supervised",
        decisions=default_decisions(tiny_analysis),
        options={"drop_duplicates": True, "drop_missing_target": True},
    )
    tiny_result = execute(tiny, tiny_plan, target="t", learning_type="supervised")
    check("tiny dataset executes without split", tiny_result.split["strategy"] == "no_split")
    check("tiny dataset output non-empty", tiny_result.clean_df.shape[0] > 0)

    constant = pd.DataFrame({"c": [1, 1, 1, 1, 1], "t": [0, 1, 0, 1, 0]})
    const_analysis = analyze_dataset(constant, target="t", learning_type="supervised")
    const_rec = {f["name"]: f for f in const_analysis["features"]}["c"]["recommendation"]["action"]
    check("constant column recommended for drop", const_rec == "drop", const_rec)

    all_nan = pd.DataFrame({"z": [np.nan] * 20, "t": [0, 1] * 10})
    nan_analysis = analyze_dataset(all_nan, target=None, learning_type="unsupervised")
    nan_rec = {f["name"]: f for f in nan_analysis["features"]}["z"]["recommendation"]["action"]
    check("all-NaN column recommended for drop", nan_rec == "drop", nan_rec)

    print()
    print("=" * 78)
    print("10. SMOTE BALANCING")
    print("=" * 78)
    rng = np.random.default_rng(11)
    n_maj, n_min = 80, 20
    imb = (
        pd.DataFrame(
            {
                "age": np.concatenate([rng.normal(45, 10, n_maj), rng.normal(30, 8, n_min)]),
                "city": list(rng.choice(["paris", "lyon", "nice"], n_maj + n_min)),
                "churn": ["no"] * n_maj + ["yes"] * n_min,
            }
        )
        .sample(frac=1, random_state=0)
        .reset_index(drop=True)
    )

    report = detect_imbalance(
        imb, target="churn", learning_type="supervised", task="classification"
    )
    check("imbalance: eligible for SMOTE", report["eligible"])
    check("imbalance: flagged imbalanced", report["imbalanced"])
    check(
        "imbalance: ratio = minority/majority",
        report["imbalance_ratio"] == 0.25,
        str(report["imbalance_ratio"]),
    )
    check("imbalance: both classes described", report["n_classes"] == 2)
    reg_report = detect_imbalance(
        imb.assign(churn=imb["age"]),
        target="churn",
        learning_type="supervised",
        task="regression",
    )
    check("imbalance: regression target not eligible", not reg_report["eligible"])

    imb_analysis = analyze_dataset(imb, target="churn", learning_type="supervised")
    imb_plan = build_plan(
        imb, imb_analysis, dataset_id="imb", target="churn", learning_type="supervised",
        decisions=default_decisions(imb_analysis),
        options={"drop_duplicates": True, "drop_missing_target": True},
    )
    bal_cfg = {"enabled": True, "sampling_strategy": 1.0, "k_neighbors": 5}
    smote_result = execute(
        imb, imb_plan, target="churn", learning_type="supervised", balancing=bal_cfg
    )
    smote = smote_result.smote

    check("smote: applied", bool(smote and smote["applied"]))
    check("smote: method chosen", smote["method"] in ("SMOTE", "SMOTENC"), str(smote["method"]))
    check(
        "smote: synthetic rows appended",
        smote_result.rows_out > smote_result.rows_in,
        f"{smote_result.rows_in} -> {smote_result.rows_out}",
    )
    check(
        "smote: metric mirrors synthetic count",
        smote_result.metrics["synthetic_rows"] == smote["synthetic_rows"],
    )
    check(
        "smote: training split balanced",
        smote["classes_after"][-1]["count"] == smote["classes_after"][0]["count"],
        str([(c["label"], c["count"]) for c in smote["classes_after"]]),
    )
    n_natural = smote_result.rows_out - smote["synthetic_rows"]
    marker = smote["marker_column"]
    check(
        "smote: natural rows come first, unflagged",
        list(smote_result.clean_df[marker][:n_natural]) == [False] * n_natural,
    )
    check(
        "smote: only the synthetic tail is flagged",
        bool(smote_result.clean_df[marker][n_natural:].all()),
    )
    natural = smote_result.clean_df.iloc[:n_natural]
    check(
        "smote: natural class counts unchanged",
        natural["churn"].value_counts().to_dict() == imb["churn"].value_counts().to_dict(),
    )

    # Balanced target → SMOTE is a no-op and adds no marker column.
    balanced = pd.DataFrame({"f": rng.normal(size=100), "t": ["no"] * 50 + ["yes"] * 50})
    bal_analysis = analyze_dataset(balanced, target="t", learning_type="supervised")
    bal_plan = build_plan(
        balanced, bal_analysis, dataset_id="bal", target="t", learning_type="supervised",
        decisions=default_decisions(bal_analysis),
        options={"drop_duplicates": True, "drop_missing_target": True},
    )
    noop = execute(balanced, bal_plan, target="t", learning_type="supervised", balancing=bal_cfg)
    check("smote: balanced target is a no-op", noop.rows_out == noop.rows_in)
    check("smote: no-op reports a reason", bool(noop.smote["reason"]), str(noop.smote["reason"]))
    check(
        "smote: no marker column when nothing was added",
        "is_synthetic" not in noop.clean_df.columns,
    )

    print()
    print("=" * 78)
    print("11. CONFUSION MATRIX")
    print("=" * 78)

    # ---- pure metric maths --------------------------------------------- #
    y_true = np.array(["no", "no", "yes", "yes"])
    y_pred = np.array(["no", "yes", "yes", "no"])
    binary = compute_confusion(y_true, y_pred, labels=["no", "yes"])
    check("confusion: labels preserved", binary["labels"] == ["no", "yes"], str(binary["labels"]))
    check("confusion: matrix sums to the evaluated rows",
          sum(map(sum, binary["matrix"])) == len(y_true), str(binary["matrix"]))
    check("confusion: binary tp+fp+fn+tn == total",
          sum(binary["binary"][key] for key in ("tp", "fp", "fn", "tn")) == binary["total"],
          str(binary["binary"]))
    check("confusion: positive class stated explicitly",
          binary["binary"]["positive_label"] in ("no", "yes"),
          str(binary["binary"]["positive_label"]))
    check("confusion: accuracy in [0, 1]",
          0.0 <= binary["accuracy"] <= 1.0, str(binary["accuracy"]))

    multi_true = np.array(["a", "a", "b", "b", "c", "c"])
    multi_pred = np.array(["a", "b", "b", "b", "c", "a"])
    multi = compute_confusion(multi_true, multi_pred, labels=["a", "b", "c"])
    check("confusion: multiclass is NxN",
          len(multi["matrix"]) == 3 and all(len(row) == 3 for row in multi["matrix"]),
          f"{len(multi['matrix'])}x{len(multi['matrix'][0])}")
    check("confusion: multiclass has no binary block", multi["binary"] is None)
    check("confusion: multiclass matrix sums to the evaluated rows",
          sum(map(sum, multi["matrix"])) == len(multi_true))
    check(
        "confusion: row-normalised rows sum to 1",
        all(abs(sum(row) - 1.0) < 1e-6 for row in multi["normalized"]),
        str([round(sum(row), 6) for row in multi["normalized"]]),
    )

    # A declared class that never appears keeps a zero row/column.
    absent = compute_confusion(
        np.array(["a", "b", "a"]), np.array(["a", "a", "b"]), labels=["a", "b", "ghost"]
    )
    check(
        "confusion: absent class keeps a zero row and column",
        len(absent["labels"]) == 3
        and absent["matrix"][2] == [0, 0, 0]
        and [row[2] for row in absent["matrix"]] == [0, 0, 0],
        str(absent["matrix"]),
    )

    # ---- end-to-end: binary classification run -------------------------- #
    check(
        "confusion: classification run computed the matrix",
        result.confusion is not None,
        f"reason={result.metrics.get('confusion_reason')}",
    )
    if result.confusion is not None:
        check(
            "confusion: matrix sums to the held-out test size",
            sum(map(sum, result.confusion["matrix"])) == result.split["test_rows"],
            f"{sum(map(sum, result.confusion['matrix']))} vs {result.split['test_rows']}",
        )
        check(
            "confusion: no training row evaluated",
            result.confusion["total"] == result.split["test_rows"],
        )
        check(
            "confusion: metrics mirror the payload",
            abs(result.metrics["accuracy"] - result.confusion["accuracy"]) < 1e-3,
            f"{result.metrics['accuracy']} vs {result.confusion['accuracy']}",
        )
        check(
            "confusion: per-class support covers every evaluated row",
            sum(entry["support"] for entry in result.confusion["per_class"])
            == result.confusion["total"],
        )
        check(
            "confusion: JSON-safe payload (no numpy types)",
            not any(
                type(value).__module__.startswith("numpy")
                for value in (
                    result.confusion["accuracy"],
                    result.confusion["total"],
                    result.confusion["labels"][0],
                    result.confusion["matrix"][0][0],
                )
            ),
        )

    # ---- SMOTE run: a synthetic row must never be evaluated -------------- #
    check(
        "confusion: SMOTE run still computed the matrix",
        smote_result.confusion is not None,
        f"reason={smote_result.metrics.get('confusion_reason')}",
    )
    if smote_result.confusion is not None:
        check(
            "confusion: zero synthetic rows in the evaluation set",
            smote_result.confusion["synthetic_rows_in_eval"] == 0,
            str(smote_result.confusion["synthetic_rows_in_eval"]),
        )
        check(
            "confusion: matrix sums to the held-out test size (SMOTE run)",
            sum(map(sum, smote_result.confusion["matrix"]))
            == smote_result.split["test_rows"],
            f"{sum(map(sum, smote_result.confusion['matrix']))} vs "
            f"{smote_result.split['test_rows']}",
        )
        check(
            "confusion: training rows include the synthetic tail",
            smote_result.confusion["train_rows"]
            == smote_result.split["train_rows"] + smote_result.smote["synthetic_rows"],
            f"{smote_result.confusion['train_rows']} vs "
            f"{smote_result.split['train_rows']}+{smote_result.smote['synthetic_rows']}",
        )
        check(
            "confusion: SMOTE export carries the marker (so the eval check is non-trivial)",
            smote_result.smote["marker_column"] in smote_result.clean_df.columns,
            smote_result.smote["marker_column"],
        )

    # ---- multiclass run -------------------------------------------------- #
    multi_frame = pd.DataFrame(
        {
            "f1": rng.normal(0, 1, 300),
            "f2": rng.normal(0, 1, 300),
            "grp": rng.choice(["x", "y"], 300),
            "cls": rng.choice(["low", "mid", "high"], 300),
        }
    )
    multi_analysis = analyze_dataset(multi_frame, target="cls", learning_type="supervised")
    multi_plan = build_plan(
        multi_frame, multi_analysis, dataset_id="multi", target="cls",
        learning_type="supervised", decisions=default_decisions(multi_analysis),
        options={"drop_duplicates": True, "drop_missing_target": True},
    )
    multi_result = execute(multi_frame, multi_plan, target="cls", learning_type="supervised")
    check(
        "confusion: multiclass run computed a square matrix",
        multi_result.confusion is not None
        and len(multi_result.confusion["matrix"]) == len(multi_result.confusion["labels"])
        and len(multi_result.confusion["labels"]) == 3,
        str(multi_result.confusion and multi_result.confusion["labels"]),
    )
    if multi_result.confusion is not None:
        check(
            "confusion: multiclass matrix sums to the test size",
            sum(map(sum, multi_result.confusion["matrix"]))
            == multi_result.split["test_rows"],
        )
        check(
            "confusion: multiclass has no binary block",
            multi_result.confusion["binary"] is None,
        )

    # ---- ineligible setups must explain themselves ----------------------- #
    reg_frame = imb.assign(churn=imb["age"])
    reg_analysis = analyze_dataset(reg_frame, target="churn", learning_type="supervised")
    reg_plan = build_plan(
        reg_frame, reg_analysis, dataset_id="reg", target="churn",
        learning_type="supervised", decisions=default_decisions(reg_analysis),
        options={"drop_duplicates": True, "drop_missing_target": True},
    )
    reg_result = execute(reg_frame, reg_plan, target="churn", learning_type="supervised",
                         task="regression")
    check("confusion: regression run returns null", reg_result.confusion is None)
    check(
        "confusion: regression explains why",
        "regression" in (reg_result.metrics.get("confusion_reason") or ""),
        str(reg_result.metrics.get("confusion_reason")),
    )
    check("confusion: regression metrics carry no accuracy", "accuracy" not in reg_result.metrics)

    unsup_frame = imb.drop(columns=["churn"])
    unsup_analysis = analyze_dataset(unsup_frame, target=None, learning_type="unsupervised")
    unsup_plan = build_plan(
        unsup_frame, unsup_analysis,
        dataset_id="unsup", target=None, learning_type="unsupervised",
        decisions=default_decisions(unsup_analysis),
        options={"drop_duplicates": True, "drop_missing_target": True},
    )
    unsup_result = execute(unsup_frame, unsup_plan, target=None,
                           learning_type="unsupervised")
    check("confusion: unsupervised run returns null", unsup_result.confusion is None)
    check(
        "confusion: unsupervised explains why",
        "supervised" in (unsup_result.metrics.get("confusion_reason") or ""),
        str(unsup_result.metrics.get("confusion_reason")),
    )

    eligibility = detect_confusion_eligibility(
        imb, target="churn", learning_type="supervised", task="regression"
    )
    check("confusion: eligibility guard flags regression", not eligibility["eligible"])
    check(
        "confusion: eligibility guard carries a reason",
        bool(eligibility["reason"]),
        str(eligibility["reason"]),
    )

    # ---- the evaluation really is the held-out split -------------------- #
    work_cf, _, _ = _prepare_rows(
        frame, target="churn_target",
        row_operations={"drop_duplicates": True, "drop_missing_target": True},
    )
    tr_idx, te_idx, _, _ = _split_indices(
        work_cf, target="churn_target", learning_type="supervised",
        test_size=0.2, random_state=42,
    )
    payload, failure = fit_and_evaluate(
        work_cf.iloc[tr_idx].drop(columns=["churn_target"]),
        work_cf.iloc[tr_idx]["churn_target"],
        work_cf.iloc[te_idx].drop(columns=["churn_target"]),
        work_cf.iloc[te_idx]["churn_target"],
        labels=["churn", "stay"],
        random_state=42,
    )
    check("confusion: fit_and_evaluate scores the test rows only",
          failure is None and payload is not None and payload["total"] == len(te_idx),
          str(failure or payload and payload["total"]))
    check("confusion: fit_and_evaluate reports its scope",
          payload is not None and payload["scope"] == "held-out test split only",
          str(payload and payload["scope"]))

    # ---- the Excel sheet ------------------------------------------------- #
    cm_report = build_report(
        filename="customers.csv",
        profile=profile,
        analysis=analysis,
        applied=result.applied,
        execution={
            "metrics": result.metrics,
            "split": result.split,
            "smote": result.smote,
            "confusion": result.confusion,
        },
        clean_df=result.clean_df,
        learning_type="supervised",
        target="churn_target",
        task="classification",
    )
    cm_sheet = pd.read_excel(io.BytesIO(cm_report), sheet_name="Confusion_Matrix", header=None)
    sheet_text = " ".join(str(cell) for cell in cm_sheet.to_numpy().flatten())
    check("confusion: report sheet has the matrix header",
          "Actual" in sheet_text, sheet_text[:160])
    check("confusion: report sheet reports accuracy",
          "Accuracy" in sheet_text, sheet_text[:160])
    check("confusion: report sheet states the leakage contract",
          "held-out test split" in sheet_text, sheet_text[:200])

    print()
    print("=" * 78)
    if FAILURES:
        print(f"RESULT: {len(FAILURES)} FAILURE(S)")
        for failure in FAILURES:
            print(f"  - {failure}")
        return 1
    print("RESULT: ALL CHECKS PASSED")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        sys.exit(2)
