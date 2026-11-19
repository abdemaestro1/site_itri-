"""Automated Excel report generation (Tab 3 deliverable).

The workbook is a self-contained audit trail of the whole session:

======================  ==================================================
Sheet                   Content
======================  ==================================================
``Dataset_Overview``    File, shape, learning setup, quality scorecard
``Feature_Summary``     Per-column type / missing / cardinality grid
``Statistical_Metrics`` mean, std, quartiles, skew, outliers per feature
``Missing_Values``      Missing count + percentage per column
``Anomalies``           Every finding with severity + statistical rationale
``Transformations``     Applied action per feature: steps, params, status
``Before_After``        Quality metrics before vs after execution
``Confusion_Matrix``    Counts + row-normalised matrix, per-class metrics
``Clean_Data_Sample``   First 50 rows of the exported dataset
======================  ==================================================
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
import xlsxwriter

SEVERITY_COLORS = {
    "high": "#FEF2F2",
    "medium": "#FFFBEB",
    "low": "#ECFDF5",
}
SEVERITY_TEXT = {
    "high": "#B91C1C",
    "medium": "#B45309",
    "low": "#047857",
}
STATUS_TEXT = {
    "recommended": "#1D4ED8",
    "custom": "#6D28D9",
    "bypassed": "#64748B",
    "dropped": "#B91C1C",
    "target": "#0F766E",
    "auto": "#0369A1",
}


def _cell(value: Any) -> Any:
    """Coerce any value into something xlsxwriter can write."""
    if value is None:
        return None
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        number = float(value)
        if np.isnan(number) or np.isinf(number):
            return None
        return number
    if isinstance(value, (pd.Timestamp, datetime, np.datetime64)):
        return pd.Timestamp(value).isoformat()
    if isinstance(value, (dict, list, tuple)):
        return str(value)
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, str):
        return value
    return str(value)


class ReportBuilder:
    """Accumulates sheets into a single formatted workbook."""

    def __init__(self) -> None:
        self.buffer = io.BytesIO()
        self.workbook = xlsxwriter.Workbook(
            self.buffer,
            {"in_memory": True, "default_date_format": "yyyy-mm-dd"},
        )
        self.book = self.workbook
        self._formats = self._build_formats()
        self._row_cursor: dict[str, int] = {}

    # ------------------------------------------------------------------ #
    def _build_formats(self) -> dict[str, Any]:
        return {
            "title": self.book.add_format(
                {
                    "bold": True,
                    "font_size": 15,
                    "font_color": "#0F172A",
                    "bottom": 2,
                    "bottom_color": "#6366F1",
                }
            ),
            "subtitle": self.book.add_format(
                {"italic": True, "font_color": "#64748B", "font_size": 10}
            ),
            "header": self.book.add_format(
                {
                    "bold": True,
                    "font_color": "#FFFFFF",
                    "bg_color": "#1E293B",
                    "border": 0,
                    "text_wrap": True,
                    "valign": "vcenter",
                }
            ),
            "cell": self.book.add_format({"font_color": "#0F172A", "valign": "top"}),
            "cell_wrap": self.book.add_format(
                {"font_color": "#0F172A", "text_wrap": True, "valign": "top"}
            ),
            "cell_num": self.book.add_format({"font_color": "#0F172A", "num_format": "0.####"}),
            "cell_pct": self.book.add_format({"font_color": "#0F172A", "num_format": "0.00"}),
            "cell_frac": self.book.add_format({"font_color": "#0F172A", "num_format": "0.0%"}),
            "label": self.book.add_format({"bold": True, "font_color": "#334155"}),
            "value": self.book.add_format({"font_color": "#0F172A"}),
            "section": self.book.add_format(
                {"bold": True, "font_color": "#FFFFFF", "bg_color": "#4F46E5"}
            ),
        }

    def _severity_formats(self, severity: str) -> Any:
        key = f"sev_{severity}"
        if key not in self._formats:
            self._formats[key] = self.book.add_format(
                {
                    "bg_color": SEVERITY_COLORS.get(severity, "#FFFFFF"),
                    "font_color": SEVERITY_TEXT.get(severity, "#0F172A"),
                    "bold": True,
                    "valign": "top",
                }
            )
        return self._formats[key]

    def _status_formats(self, status: str) -> Any:
        key = f"status_{status}"
        if key not in self._formats:
            self._formats[key] = self.book.add_format(
                {
                    "font_color": STATUS_TEXT.get(status, "#0F172A"),
                    "bold": True,
                    "valign": "top",
                }
            )
        return self._formats[key]

    # ------------------------------------------------------------------ #
    def add_title(self, sheet: Any, title: str, subtitle: str = "", width: int = 8) -> int:
        sheet.merge_range(0, 0, 0, max(width, 1), title, self._formats["title"])
        if subtitle:
            sheet.merge_range(1, 0, 1, max(width, 1), subtitle, self._formats["subtitle"])
            return 3
        return 2

    def write_table(
        self,
        sheet: Any,
        start_row: int,
        columns: list[str],
        rows: list[list[Any]],
        widths: list[int] | None = None,
        wrap_columns: set[int] | None = None,
        column_formats: dict[int, Any] | None = None,
        row_formats: dict[int, Any] | None = None,
    ) -> int:
        wrap_columns = wrap_columns or set()
        column_formats = column_formats or {}
        row_formats = row_formats or {}

        for index, name in enumerate(columns):
            sheet.write(start_row, index, name, self._formats["header"])
        sheet.set_row(start_row, 30)

        for offset, row in enumerate(rows):
            excel_row = start_row + 1 + offset
            base_format = row_formats.get(offset)
            for index, value in enumerate(row):
                fmt = (
                    base_format
                    or column_formats.get(index)
                    or (
                        self._formats["cell_wrap"]
                        if index in wrap_columns
                        else self._formats["cell"]
                    )
                )
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    fmt = column_formats.get(index, self._formats["cell_num"])
                    if base_format is not None:
                        fmt = base_format
                sheet.write(excel_row, index, _cell(value), fmt)

        if widths:
            for index, width in enumerate(widths):
                sheet.set_column(index, index, width)
        if rows:
            sheet.autofilter(start_row, 0, start_row + len(rows), len(columns) - 1)
        sheet.freeze_panes(start_row + 1, 0)
        return start_row + len(rows) + 2

    def write_key_values(
        self, sheet: Any, start_row: int, pairs: list[tuple[str, Any]], label_width: int = 32
    ) -> int:
        for offset, (label, value) in enumerate(pairs):
            row = start_row + offset
            sheet.write(row, 0, label, self._formats["label"])
            sheet.write(row, 1, _cell(value), self._formats["value"])
        sheet.set_column(0, 0, label_width)
        sheet.set_column(1, 1, 60)
        return start_row + len(pairs) + 1

    # ------------------------------------------------------------------ #
    def finalize(self) -> bytes:
        self.workbook.close()
        return self.buffer.getvalue()


# --------------------------------------------------------------------------- #
# Sheet builders
# --------------------------------------------------------------------------- #
def _overview_sheet(builder: ReportBuilder, payload: dict[str, Any]) -> Any:
    sheet = builder.book.add_worksheet("Dataset_Overview")
    row = builder.add_title(
        sheet,
        "DataPrep Studio — Dataset Overview",
        f"Generated {payload['generated_at']} · automated preprocessing report",
        width=2,
    )
    row = builder.write_key_values(
        sheet,
        row,
        [
            ("Source file", payload["filename"]),
            ("Rows", payload["rows"]),
            ("Columns", payload["columns"]),
            ("Learning type", payload["learning_type"] or "—"),
            ("Target variable", payload["target"] or "— (unsupervised)"),
            ("Task", payload.get("task") or "—"),
            ("Missing cells", f"{payload['missing_cells']} ({payload['missing_pct']} %)"),
            ("Complete rows", f"{payload['complete_rows']} ({payload['complete_rows_pct']} %)"),
            ("Duplicate rows", payload["duplicate_rows"]),
            ("Memory (MB)", payload["memory_mb"]),
            ("Pipeline status", payload["pipeline_status"]),
            ("Rows exported", payload.get("rows_exported", "—")),
            ("Columns exported", payload.get("columns_exported", "—")),
            ("Split strategy", payload.get("split_strategy", "—")),
            ("Fitted on", payload.get("fitted_on", "—")),
        ],
    )

    if payload.get("quality_rows"):
        row += 1
        sheet.merge_range(row, 0, row, 3, " Quality scorecard (before → after) ", builder._formats["section"])
        row += 1
        row = builder.write_table(
            sheet,
            row,
            ["Metric", "Before", "After", "Change"],
            payload["quality_rows"],
            widths=[34, 16, 16, 24],
            wrap_columns={3},
        )
    return sheet


def _feature_summary_sheet(builder: ReportBuilder, profile: dict[str, Any]) -> None:
    sheet = builder.book.add_worksheet("Feature_Summary")
    row = builder.add_title(sheet, "Feature Summary Grid", "One row per column of the source file", width=9)
    columns = [
        "Feature",
        "Semantic type",
        "Role",
        "Pandas dtype",
        "Missing",
        "Missing %",
        "Unique",
        "Unique %",
        "Constant",
        "Example",
    ]
    rows = [
        [
            feature["name"],
            feature["kind"],
            feature["role"],
            feature["dtype"],
            feature["missing"],
            feature["missing_pct"],
            feature["unique"],
            feature["unique_pct"],
            "yes" if feature["constant"] else "no",
            _cell(feature["example"]),
        ]
        for feature in profile["features"]
    ]
    builder.write_table(
        sheet,
        row,
        columns,
        rows,
        widths=[28, 16, 10, 16, 10, 11, 10, 11, 10, 34],
        column_formats={4: builder._formats["cell_num"], 6: builder._formats["cell_num"]},
        wrap_columns={9},
    )


def _statistics_sheet(builder: ReportBuilder, profile: dict[str, Any]) -> None:
    sheet = builder.book.add_worksheet("Statistical_Metrics")
    row = builder.add_title(
        sheet, "Statistical Metrics", "Numeric features — computed on the raw imported data", width=15
    )
    columns = [
        "Feature",
        "Count",
        "Mean",
        "Std",
        "Min",
        "25%",
        "Median",
        "75%",
        "Max",
        "IQR",
        "Skew",
        "Kurtosis",
        "Zeros",
        "Negatives",
        "Outliers (1.5×IQR)",
        "Outliers %",
    ]
    rows = [
        [
            stat["name"],
            stat["count"],
            stat["mean"],
            stat["std"],
            stat["min"],
            stat["p25"],
            stat["median"],
            stat["p75"],
            stat["max"],
            stat["iqr"],
            stat["skew"],
            stat["kurtosis"],
            stat["zeros"],
            stat["negatives"],
            stat["outliers_iqr"],
            stat["outliers_pct"],
        ]
        for stat in profile["statistics"]
    ]
    builder.write_table(
        sheet,
        row,
        columns,
        rows,
        widths=[24, 9, 12, 12, 12, 12, 12, 12, 12, 12, 10, 12, 9, 11, 18, 12],
    )

    row += len(rows) + 3
    if profile.get("categorical_stats"):
        sheet.merge_range(
            row, 0, row, 7, " Categorical / boolean features ", builder._formats["section"]
        )
        row += 1
        cat_rows = [
            [
                stat["name"],
                stat["kind"],
                stat["count"],
                stat["unique"],
                stat["top"],
                stat["top_pct"],
                stat["rare_categories"],
                stat["rare_pct"],
            ]
            for stat in profile["categorical_stats"]
        ]
        builder.write_table(
            sheet,
            row,
            ["Feature", "Kind", "Count", "Unique", "Top value", "Top %", "Rare levels", "Rare %"],
            cat_rows,
            widths=[24, 14, 9, 9, 28, 10, 13, 10],
        )


def _missing_sheet(builder: ReportBuilder, profile: dict[str, Any]) -> None:
    sheet = builder.book.add_worksheet("Missing_Values")
    missing = profile["missing"]
    row = builder.add_title(
        sheet,
        "Missing Values",
        f"{missing['total_missing']} missing cells ({missing['total_pct']} %) · "
        f"{missing['rows_with_missing']} rows affected ({missing['rows_with_missing_pct']} %)",
        width=3,
    )
    rows = [
        [column["name"], column["missing"], column["pct"]]
        for column in missing["columns"]
        if column["missing"] > 0
    ]
    if not rows:
        rows = [["(no missing values)", 0, 0.0]]
    builder.write_table(
        sheet,
        row,
        ["Feature", "Missing cells", "Missing %"],
        rows,
        widths=[34, 16, 14],
    )


def _anomalies_sheet(builder: ReportBuilder, analysis: dict[str, Any]) -> None:
    sheet = builder.book.add_worksheet("Anomalies")
    summary = analysis["summary"]
    row = builder.add_title(
        sheet,
        "Anomalies & Statistical Findings",
        f"{summary['features_flagged']} of {summary['features_total']} features flagged · "
        f"{summary['high']} high / {summary['medium']} medium / {summary['low']} low severity",
        width=6,
    )

    if analysis.get("dataset_findings"):
        sheet.merge_range(row, 0, row, 5, " Dataset-level findings ", builder._formats["section"])
        row += 1
        finding_rows = [
            [
                "(dataset)",
                finding["type"],
                finding["severity"],
                finding["metric"],
                finding["detail"],
                finding["justification"],
            ]
            for finding in analysis["dataset_findings"]
        ]
        row = builder.write_table(
            sheet,
            row,
            ["Feature", "Finding", "Severity", "Metric", "Detail", "Statistical justification"],
            finding_rows,
            widths=[22, 22, 12, 26, 34, 80],
            wrap_columns={4, 5},
            row_formats={
                index: builder._severity_formats(item[2]) for index, item in enumerate(finding_rows)
            },
        )

    sheet.merge_range(row, 0, row, 5, " Feature-level findings ", builder._formats["section"])
    row += 1
    feature_rows: list[list[Any]] = []
    row_formats: dict[int, Any] = {}
    for feature in analysis["features"]:
        if not feature["anomalies"]:
            feature_rows.append(
                [
                    feature["name"],
                    "no_issue",
                    "—",
                    f"health {feature['health_score']}/100",
                    "No anomaly detected for this feature.",
                    "All monitored statistics are within the configured thresholds.",
                ]
            )
            continue
        for anomaly in feature["anomalies"]:
            row_formats[len(feature_rows)] = builder._severity_formats(anomaly["severity"])
            feature_rows.append(
                [
                    feature["name"],
                    anomaly["type"],
                    anomaly["severity"],
                    anomaly["metric"],
                    anomaly["detail"],
                    anomaly["justification"],
                ]
            )

    builder.write_table(
        sheet,
        row,
        ["Feature", "Finding", "Severity", "Metric", "Detail", "Statistical justification"],
        feature_rows,
        widths=[22, 22, 12, 26, 34, 90],
        wrap_columns={4, 5},
        row_formats=row_formats,
    )


def _transformations_sheet(builder: ReportBuilder, applied: list[dict[str, Any]]) -> None:
    sheet = builder.book.add_worksheet("Transformations")
    row = builder.add_title(
        sheet,
        "Applied Transformations",
        "Action taken for every feature, with the parameters actually used",
        width=7,
    )
    rows: list[list[Any]] = []
    row_formats: dict[int, Any] = {}
    for item in applied:
        row_formats[len(rows)] = builder._status_formats(item["status"])
        rows.append(
            [
                item["feature"],
                item["kind"],
                item["label"],
                item["status"],
                " → ".join(item["step_labels"]) if item["step_labels"] else "(no column change)",
                str(item.get("params") or {}),
                item.get("rationale") or "",
            ]
        )
    builder.write_table(
        sheet,
        row,
        ["Feature", "Kind", "Action", "Status", "Pipeline steps", "Parameters", "Rationale"],
        rows,
        widths=[26, 14, 34, 14, 46, 44, 96],
        wrap_columns={4, 5, 6},
        row_formats=row_formats,
    )


def _before_after_sheet(builder: ReportBuilder, execution: dict[str, Any]) -> None:
    sheet = builder.book.add_worksheet("Before_After")
    row = builder.add_title(
        sheet,
        "Data Quality — Before vs After",
        "Measured on the exported dataset vs the originally uploaded file",
        width=4,
    )
    metrics = execution["metrics"]
    quality_rows = execution.get("quality_rows", [])
    if not quality_rows:
        quality_rows = []
    builder.write_table(
        sheet,
        row,
        ["Metric", "Before", "After", "Change"],
        quality_rows,
        widths=[36, 18, 18, 34],
        wrap_columns={3},
    )

    row += len(quality_rows) + 3
    sheet.merge_range(row, 0, row, 3, " Leakage-safe split ", builder._formats["section"])
    row += 1
    split = execution.get("split", {})
    row = builder.write_key_values(
        sheet,
        row,
        [
            ("Strategy", split.get("strategy", "—")),
            ("Training rows (fit)", split.get("train_rows", "—")),
            ("Held-out rows", split.get("test_rows", "—")),
            ("Rows actually fitted on", split.get("fit_rows", "—")),
            ("Transformers fitted on", split.get("fitted_on", "—")),
            ("Note", split.get("note", "")),
        ],
    )

    # Optional class balancing report (present only when SMOTE was requested).
    smote = execution.get("smote")
    if smote:
        sheet.merge_range(row, 0, row, 3, " Class balancing (SMOTE) ", builder._formats["section"])
        row += 1
        if smote.get("applied"):
            before = ", ".join(
                f"{entry['label']}: {entry['count']}" for entry in smote.get("classes_before", [])
            )
            after = ", ".join(
                f"{entry['label']}: {entry['count']}" for entry in smote.get("classes_after", [])
            )
            marker = smote.get("marker_column") or "is_synthetic"
            row = builder.write_key_values(
                sheet,
                row,
                [
                    ("Method", smote.get("method", "—")),
                    ("Scope", smote.get("scope", "training split only")),
                    ("Target ratio (minority/majority)", smote.get("sampling_strategy", "auto")),
                    ("k-neighbours used", smote.get("k_neighbors_used", "—")),
                    ("Synthetic rows added", smote.get("synthetic_rows", 0)),
                    ("Training classes before", before or "—"),
                    ("Training classes after", after or "—"),
                    ("Audit marker column", marker),
                    (
                        "Note",
                        "Synthetic rows were interpolated from the training split only — the "
                        f"held-out rows never contributed a neighbour. Drop rows where `{marker}` "
                        "= TRUE before any downstream evaluation.",
                    ),
                ],
            )
        else:
            row = builder.write_key_values(
                sheet,
                row,
                [("Status", f"Not applied — {smote.get('reason') or 'disabled'}")],
            )


def _confusion_sheet(builder: ReportBuilder, execution: dict[str, Any] | None) -> None:
    """Counts + row-normalised matrix, per-class metrics and a summary block.

    The sheet is always present (a report is a complete audit trail): when no
    matrix could be computed it records the human-readable reason instead.
    """
    sheet = builder.book.add_worksheet("Confusion_Matrix")
    execution = execution or {}
    confusion = execution.get("confusion")
    labels = [str(label) for label in confusion["labels"]] if confusion else []
    size = len(labels)

    row = builder.add_title(
        sheet,
        "Confusion Matrix",
        "Rows = actual class · columns = predicted class · held-out test split only",
        width=max(size, 6),
    )

    def _kv(pairs: list[tuple[str, Any]]) -> None:
        """Label in column A, value merged across the matrix columns."""
        nonlocal row
        span = max(size, 2)
        for label, value in pairs:
            sheet.write(row, 0, label, builder._formats["label"])
            fmt = (
                builder._formats["cell_num"]
                if isinstance(value, (int, float)) and not isinstance(value, bool)
                else builder._formats["value"]
            )
            sheet.merge_range(row, 1, row, span, _cell(value), fmt)
            row += 1
        row += 1

    if not confusion:
        reason = execution.get("confusion_reason") or (
            execution.get("metrics") or {}
        ).get("confusion_reason") or (
            "The pipeline has not been executed yet — run it on the Execution "
            "page to compute the matrix."
        )
        _kv(
            [
                ("Status", "Not computed"),
                ("Reason", reason),
                (
                    "Leakage contract",
                    "The matrix is only ever computed on the held-out test split — "
                    "never on a training row and never on an SMOTE synthetic row.",
                ),
            ]
        )
        sheet.set_column(0, 0, 30)
        return

    binary = confusion.get("binary") or {}
    summary: list[tuple[str, Any]] = [
        ("Model", confusion.get("model", "—")),
        ("Evaluated on", confusion.get("scope", "held-out test split only")),
        ("Rows evaluated (test split)", confusion.get("total", 0)),
        ("Rows trained on", confusion.get("train_rows", 0)),
        ("Synthetic rows in evaluation", confusion.get("synthetic_rows_in_eval", 0)),
        ("Accuracy", confusion.get("accuracy", 0.0)),
        ("Macro F1", confusion.get("macro_f1", 0.0)),
        ("Weighted F1", confusion.get("weighted_f1", 0.0)),
    ]
    if binary:
        summary.extend(
            [
                ("Positive class", binary.get("positive_label", "—")),
                ("Negative class", binary.get("negative_label", "—")),
                ("True positives (tp)", binary.get("tp", 0)),
                ("False positives (fp)", binary.get("fp", 0)),
                ("False negatives (fn)", binary.get("fn", 0)),
                ("True negatives (tn)", binary.get("tn", 0)),
            ]
        )
    _kv(summary)

    def _matrix_block(title: str, values: list[list[Any]], fmt_key: str) -> None:
        nonlocal row
        sheet.merge_range(
            row, 0, row, size, f" {title} ", builder._formats["section"]
        )
        row += 1
        header_row = row
        sheet.write(header_row, 0, "Actual \\ Predicted", builder._formats["header"])
        for index, label in enumerate(labels):
            sheet.write(header_row, index + 1, label, builder._formats["header"])
        sheet.set_row(header_row, 30)
        first = header_row + 1
        for r, label in enumerate(labels):
            excel_row = first + r
            sheet.write(excel_row, 0, label, builder._formats["label"])
            for c in range(size):
                sheet.write(excel_row, c + 1, _cell(values[r][c]), builder._formats[fmt_key])
        last = first + size - 1
        # Red → amber → green heat scale so the diagonal reads at a glance.
        sheet.conditional_format(
            first,
            1,
            last,
            size,
            {
                "type": "3_color_scale",
                "min_color": "#FEE2E2",
                "mid_color": "#FEF3C7",
                "max_color": "#DCFCE7",
            },
        )
        row = last + 2

    _matrix_block("Counts", confusion["matrix"], "cell_num")
    _matrix_block("Row-normalised (share of each actual class)", confusion["normalized"], "cell_frac")

    sheet.merge_range(row, 0, row, 4, " Per-class metrics ", builder._formats["section"])
    row += 1
    header_row = row
    for index, name in enumerate(["Class", "Precision", "Recall", "F1", "Support"]):
        sheet.write(header_row, index, name, builder._formats["header"])
    sheet.set_row(header_row, 30)
    for offset, entry in enumerate(confusion["per_class"]):
        excel_row = header_row + 1 + offset
        sheet.write(excel_row, 0, _cell(entry["label"]), builder._formats["label"])
        sheet.write(excel_row, 1, entry["precision"], builder._formats["cell_frac"])
        sheet.write(excel_row, 2, entry["recall"], builder._formats["cell_frac"])
        sheet.write(excel_row, 3, entry["f1"], builder._formats["cell_frac"])
        sheet.write(excel_row, 4, int(entry["support"]), builder._formats["cell_num"])
    row = header_row + len(confusion["per_class"]) + 2

    _kv(
        [
            (
                "Leakage contract",
                "The classifier was fitted on the training split (plus any SMOTE "
                "synthetic tail) and scored only on the held-out test split — no "
                "training row and no synthetic row entered this matrix.",
            ),
        ]
    )

    # Column widths last: `write_key_values`-style helpers and the tables above
    # would otherwise leave column B at 60 characters wide.
    sheet.set_column(0, 0, 30)
    if size:
        sheet.set_column(1, size, 14)


def _sample_sheet(builder: ReportBuilder, clean_df: pd.DataFrame) -> None:
    sheet = builder.book.add_worksheet("Clean_Data_Sample")
    row = builder.add_title(
        sheet,
        "Clean Dataset — First 50 Rows",
        f"{clean_df.shape[0]} rows × {clean_df.shape[1]} columns in the exported file",
        width=max(clean_df.shape[1] - 1, 1),
    )
    columns = [str(column) for column in clean_df.columns]
    sample = clean_df.head(50)
    rows = [
        [_cell(value) for value in record]
        for record in sample.itertuples(index=False, name=None)
    ]
    builder.write_table(
        sheet,
        row,
        columns,
        rows,
        widths=[max(12, min(28, len(str(column)) + 6)) for column in columns],
    )


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def build_report(
    *,
    filename: str,
    profile: dict[str, Any],
    analysis: dict[str, Any],
    applied: list[dict[str, Any]],
    execution: dict[str, Any] | None,
    clean_df: pd.DataFrame | None,
    learning_type: str | None,
    target: str | None,
    task: str | None = None,
) -> bytes:
    """Render the complete multi-sheet workbook and return its bytes."""
    overview = profile["overview"]
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    quality_rows: list[list[Any]] = []
    if execution:
        metrics = execution["metrics"]

        def _delta(before: Any, after: Any, unit: str = "") -> str:
            try:
                difference = float(after) - float(before)
            except (TypeError, ValueError):  # pragma: no cover
                return "—"
            sign = "+" if difference > 0 else ""
            return f"{sign}{difference:.3f}".rstrip("0").rstrip(".") + unit

        quality_rows = [
            [
                "Rows",
                metrics["rows_before"],
                metrics["rows_after"],
                _delta(metrics["rows_before"], metrics["rows_after"]),
            ],
            [
                "Columns",
                metrics["columns_before"],
                metrics["columns_after"],
                _delta(metrics["columns_before"], metrics["columns_after"]),
            ],
            [
                "Missing cells",
                metrics["missing_before"],
                metrics["missing_after"],
                _delta(metrics["missing_before"], metrics["missing_after"]),
            ],
            [
                "Missing %",
                metrics["missing_pct_before"],
                metrics["missing_pct_after"],
                _delta(metrics["missing_pct_before"], metrics["missing_pct_after"], " pts"),
            ],
            [
                "Duplicate rows",
                metrics["duplicates_before"],
                metrics["duplicates_after"],
                _delta(metrics["duplicates_before"], metrics["duplicates_after"]),
            ],
            [
                "Outlier values (1.5×IQR)",
                metrics["outliers_before"],
                metrics["outliers_after"],
                _delta(metrics["outliers_before"], metrics["outliers_after"]),
            ],
            [
                "Completeness %",
                metrics["completeness_before"],
                metrics["completeness_after"],
                _delta(metrics["completeness_before"], metrics["completeness_after"], " pts"),
            ],
            [
                "Memory (MB)",
                metrics["memory_mb_before"],
                metrics["memory_mb_after"],
                _delta(metrics["memory_mb_before"], metrics["memory_mb_after"]),
            ],
        ]

    builder = ReportBuilder()
    payload = {
        "filename": filename,
        "generated_at": generated_at,
        "rows": overview["rows"],
        "columns": overview["columns"],
        "learning_type": learning_type,
        "target": target,
        "task": task,
        "missing_cells": overview["missing_cells"],
        "missing_pct": overview["missing_pct"],
        "complete_rows": overview["complete_rows"],
        "complete_rows_pct": overview["complete_rows_pct"],
        "duplicate_rows": overview["duplicate_rows"],
        "memory_mb": overview["memory_mb"],
        "pipeline_status": "executed" if execution else "not executed",
        "rows_exported": execution["metrics"]["rows_after"] if execution else "—",
        "columns_exported": execution["metrics"]["columns_after"] if execution else "—",
        "split_strategy": execution["split"]["strategy"] if execution else "—",
        "fitted_on": execution["split"]["fitted_on"] if execution else "—",
        "quality_rows": quality_rows,
    }

    _overview_sheet(builder, payload)
    _feature_summary_sheet(builder, profile)
    _statistics_sheet(builder, profile)
    _missing_sheet(builder, profile)
    _anomalies_sheet(builder, analysis)
    _transformations_sheet(builder, applied)
    if execution:
        execution = {**execution, "quality_rows": quality_rows}
        _before_after_sheet(builder, execution)
    # Always present (even before execution) so the workbook is a complete
    # audit trail — the "not computed" state records the reason.
    _confusion_sheet(builder, execution)
    if clean_df is not None and not clean_df.empty:
        _sample_sheet(builder, clean_df)

    return builder.finalize()
