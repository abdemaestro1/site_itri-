"""HTTP-level API test: exercises every endpoint against a running server.

Usage: python tests/api_test.py [base_url]
"""

from __future__ import annotations

import io
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
FAILURES: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    print(f"  [{'PASS' if condition else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))
    if not condition:
        FAILURES.append(label)


def request(method: str, path: str, body=None, raw=False, content_type="application/json"):
    data = None
    headers = {}
    if body is not None:
        if isinstance(body, bytes):
            data = body
            headers["Content-Type"] = content_type
        else:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            payload = response.read()
            status = response.status
            ctype = response.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        payload = exc.read()
        status = exc.code
        ctype = exc.headers.get("Content-Type", "")
    if raw:
        return status, payload, ctype
    try:
        return status, json.loads(payload.decode()), ctype
    except json.JSONDecodeError:
        return status, payload, ctype


def upload_multipart(path: str, filename: str, content: bytes) -> tuple[int, object]:
    boundary = "----dataprepBoundary7d91"
    parts = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: text/csv\r\n\r\n"
    ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
    return request("POST", path, body=parts, content_type=f"multipart/form-data; boundary={boundary}")


def make_csv() -> bytes:
    rng = np.random.default_rng(3)
    n = 300
    frame = pd.DataFrame(
        {
            "id": np.arange(n),
            "value": np.round(rng.normal(50, 15, n), 2),
            "label": rng.choice(["yes", "no"], n),
            "group": rng.choice(["a", "b", "c", "rare"], n, p=[0.45, 0.3, 0.2, 0.05]),
            "when": pd.date_range("2024-01-01", periods=n, freq="D"),
        }
    )
    frame.loc[frame.sample(20, random_state=1).index, "value"] = np.nan
    frame.loc[frame.sample(8, random_state=2).index, "label"] = None
    buffer = io.StringIO()
    frame.to_csv(buffer, index=False)
    return buffer.getvalue().encode()


def main() -> int:
    print("=" * 70)
    print("HEALTH")
    print("=" * 70)
    status, body, _ = request("GET", "/api/health")
    check("GET /api/health", status == 200 and body["status"] == "ok")

    status, body, _ = request("GET", "/api/does-not-exist")
    check("unknown API route returns JSON404",
          status == 404 and isinstance(body, dict) and "error" in body,
          str(body)[:100])

    print()
    print("=" * 70)
    print("UPLOAD")
    print("=" * 70)
    status, body, _ = upload_multipart("/api/dataset/upload", "sales.csv", make_csv())
    check("POST /api/dataset/upload", status == 201, f"status={status}")
    if status != 201:
        print(json.dumps(body, indent=2)[:800])
        return 1
    dataset_id = body["dataset_id"]
    check("shape returned", body["rows"] == 300 and body["columns"] == 5,
          f"{body['rows']}×{body['columns']}")
    check("kinds returned", body["column_kinds"].get("value") == "numeric",
          str(body["column_kinds"]))

    status, body, _ = request(
        "POST", "/api/dataset/upload", body=b"", content_type="multipart/form-data; boundary=x"
    )
    check("bad upload rejected", status in (400, 415, 422), f"status={status}")

    status, body, _ = request("GET", f"/api/dataset/unknown-id")
    check("unknown session → 404 envelope", status == 404 and body["error"]["code"] == "not_found",
          str(body)[:120])

    print()
    print("=" * 70)
    print("CONFIGURE")
    print("=" * 70)
    status, body, _ = request(
        "POST", f"/api/dataset/{dataset_id}/configure",
        {"learning_type": "supervised", "target": "label"},
    )
    check("configure supervised", status == 200 and body["target"] == "label",
          f"task={body.get('task')}")

    status, body, _ = request(
        "POST", f"/api/dataset/{dataset_id}/configure",
        {"learning_type": "supervised", "target": "nope"},
    )
    check("invalid target rejected", status == 422, str(body.get("error", {}))[:120])

    status, body, _ = request(
        "POST", f"/api/dataset/{dataset_id}/configure",
        {"learning_type": "supervised", "target": None},
    )
    check("missing target rejected", status == 422)

    status, body, _ = request(
        "POST", f"/api/dataset/{dataset_id}/configure",
        {"learning_type": "unsupervised", "target": None},
    )
    check("configure unsupervised", status == 200 and body["target"] is None)
    # back to supervised for the rest of the flow
    request("POST", f"/api/dataset/{dataset_id}/configure",
            {"learning_type": "supervised", "target": "label"})

    print()
    print("=" * 70)
    print("EDA")
    print("=" * 70)
    status, profile, _ = request("GET", f"/api/dataset/{dataset_id}/profile")
    check("GET profile", status == 200)
    check("profile sections", all(key in profile for key in
          ("overview", "features", "statistics", "missing", "correlations", "distributions")))
    check("heatmap present", len(profile["missing"]["heatmap"]["matrix"]) > 0)
    check("target block present", profile["target_block"] is not None)

    print()
    print("=" * 70)
    print("ANALYSIS / PLAN / PREVIEW")
    print("=" * 70)
    status, analysis, _ = request("GET", f"/api/dataset/{dataset_id}/analysis")
    check("GET analysis", status == 200 and len(analysis["features"]) == 5)
    check("summary present", "summary" in analysis and "dataset_findings" in analysis)

    status, plan, _ = request(
        "POST", f"/api/dataset/{dataset_id}/plan",
        {"decisions": [], "drop_duplicates": True, "drop_missing_target": True},
    )
    check("POST plan", status == 200 and len(plan["columns"]) == 5, str(plan)[:200])

    status, plan, _ = request(
        "POST", f"/api/dataset/{dataset_id}/plan",
        {"decisions": [{"feature": "group", "action": "ordinal_encode", "params": {}}],
         "drop_duplicates": True, "drop_missing_target": True},
    )
    check("custom decision accepted",
          status == 200 and next(c for c in plan["columns"] if c["feature"] == "group")["action"]
          == "ordinal_encode")

    status, plan, _ = request(
        "POST", f"/api/dataset/{dataset_id}/plan",
        {"decisions": [{"feature": "value", "action": "scale", "params": {}}],
         "drop_duplicates": True, "drop_missing_target": True},
    )
    value_col = next(c for c in plan["columns"] if c["feature"] == "value")
    check("defensive impute inserted", value_col["steps"][0]["step"] == "impute",
          str(value_col["steps"]))

    status, preview, _ = request("GET", f"/api/dataset/{dataset_id}/preview?rows=6")
    check("GET preview", status == 200 and len(preview["before"]["rows"]) == 6)
    check("preview after-table exists", len(preview["after"]["rows"]) > 0)
    check("preview notes", len(preview["notes"]) > 0)

    print()
    print("=" * 70)
    print("EXECUTION / DOWNLOAD / REPORT")
    print("=" * 70)
    status, executed, _ = request(
        "POST", f"/api/dataset/{dataset_id}/execute",
        {"decisions": [], "drop_duplicates": True, "drop_missing_target": True},
    )
    check("POST execute", status == 200 and executed["status"] == "completed",
          f"rows {executed.get('rows_in')} → {executed.get('rows_out')}")
    check("split info", executed["split"]["strategy"] in ("stratified", "random", "no_split"))
    check("applied list", len(executed["applied"]) == 5)

    status, csv_bytes, ctype = request("GET", f"/api/dataset/{dataset_id}/download?format=csv", raw=True)
    check("download CSV", status == 200 and b"label" in csv_bytes.split(b"\n")[0], f"ctype={ctype}")
    round_trip = pd.read_csv(io.BytesIO(csv_bytes))
    check("CSV round-trips", round_trip.shape[1] >= 5 and round_trip.isna().sum().sum() == 0,
          f"{round_trip.shape}, missing={round_trip.isna().sum().sum()}")

    status, xlsx_bytes, ctype = request("GET", f"/api/dataset/{dataset_id}/download?format=xlsx", raw=True)
    check("download XLSX", status == 200 and xlsx_bytes[:2] == b"PK", f"ctype={ctype}")
    check("XLSX readable", pd.read_excel(io.BytesIO(xlsx_bytes)).shape[0] == round_trip.shape[0])

    status, report_bytes, ctype = request("GET", f"/api/dataset/{dataset_id}/report", raw=True)
    check("report generated", status == 200 and report_bytes[:2] == b"PK")
    sheets = pd.ExcelFile(io.BytesIO(report_bytes)).sheet_names
    check("report sheets", len(sheets) == 9, ", ".join(sheets))

    status, body, _ = request("GET", f"/api/dataset/{dataset_id}")
    check("state restore", status == 200 and body["executed"] is True
          and body["configured"] is True)

    print()
    print("=" * 70)
    print("SMOTE / IMBALANCE")
    print("=" * 70)
    status, body, _ = request("GET", f"/api/dataset/{dataset_id}/imbalance")
    check("GET /imbalance", status == 200, str(body)[:120])
    check("imbalance: eligible", body.get("eligible") is True)
    check("imbalance: classes listed", len(body.get("classes", [])) >= 2,
          str(body.get("classes"))[:120])
    check("imbalance: ratio is a number", isinstance(body.get("imbalance_ratio"), float),
          str(body.get("imbalance_ratio")))

    status, body, _ = request(
        "POST", f"/api/dataset/{dataset_id}/execute",
        {"decisions": [], "drop_duplicates": True, "drop_missing_target": True,
         "balancing": {"enabled": True, "sampling_strategy": 1.0, "k_neighbors": 5}},
    )
    check("execute with SMOTE", status == 200 and body.get("smote") is not None,
          str(body.get("error") or body.get("smote"))[:140])
    smote = body.get("smote") or {}
    if smote.get("applied"):
        check("SMOTE grew the dataset", body["rows_out"] > body["rows_in"],
              f"{body['rows_in']} → {body['rows_out']}")
        check("marker column exported", "is_synthetic" in body["columns_out_names"])
        check("synthetic metric matches",
              body["metrics"].get("synthetic_rows") == smote.get("synthetic_rows"))
        check("train-only scope reported", smote.get("scope") == "training split only")
    else:
        check("SMOTE no-op reports a reason", bool(smote.get("reason")),
              str(smote.get("reason")))

    status, body, _ = request("GET", f"/api/dataset/{dataset_id}")
    check("SMOTE config persisted in state",
          (body.get("options") or {}).get("balancing", {}).get("enabled") is True,
          str((body.get("options") or {}).get("balancing"))[:100])

    status, body, _ = request(
        "POST", f"/api/dataset/{dataset_id}/execute",
        {"decisions": [], "balancing": {"enabled": True, "sampling_strategy": 1.5}},
    )
    check("ratio > 1 rejected", status == 422, str(body.get("error", {}))[:120])

    status, body, _ = request(
        "POST", f"/api/dataset/{dataset_id}/execute",
        {"decisions": [], "balancing": {"enabled": True, "bogus": 1}},
    )
    check("unknown balancing field rejected", status == 422,
          str(body.get("error", {}))[:120])

    print()
    print("=" * 70)
    print("CONFUSION MATRIX")
    print("=" * 70)
    status, body, _ = request("GET", f"/api/dataset/{dataset_id}/confusion")
    check("GET /confusion (classification)", status == 200, str(body)[:140])
    confusion = (body or {}).get("confusion") or {}
    labels = confusion.get("labels") or []
    matrix = confusion.get("matrix") or []
    check("confusion: payload returned", bool(confusion), str(body)[:140])
    check("confusion: square matrix over ≥ 2 classes",
          len(labels) >= 2 and len(matrix) == len(labels)
          and all(len(row) == len(labels) for row in matrix),
          f"{len(matrix)}x{len(matrix[0]) if matrix else 0}")
    matrix_total = sum(sum(row) for row in matrix)
    check("confusion: matrix sums to its total",
          matrix_total == confusion.get("total"), f"{matrix_total}")
    check("confusion: scored on the held-out split only",
          confusion.get("scope") == "held-out test split only",
          str(confusion.get("scope")))
    check("confusion: no synthetic row evaluated",
          confusion.get("synthetic_rows_in_eval") == 0,
          str(confusion.get("synthetic_rows_in_eval")))
    check("confusion: per-class metrics cover every class",
          len(confusion.get("per_class") or []) == len(labels))
    check("confusion: accuracy reported",
          isinstance(confusion.get("accuracy"), float), str(confusion.get("accuracy")))
    binary = confusion.get("binary")
    check("confusion: binary tp+fp+fn+tn == total",
          bool(binary) and sum(binary[k] for k in ("tp", "fp", "fn", "tn"))
          == confusion.get("total"), str(binary))
    check("confusion: eligibility reported alongside",
          (body or {}).get("eligibility", {}).get("eligible") is True)

    status, state, _ = request("GET", f"/api/dataset/{dataset_id}")
    check("confusion persisted in session state",
          status == 200 and ((state.get("execution") or {}).get("confusion")) is not None,
          str(((state.get("execution") or {}).get("confusion")))[:100])
    metrics = (state.get("execution") or {}).get("metrics") or {}
    check("confusion: metrics echo accuracy",
          abs(metrics.get("accuracy", -1) - confusion.get("accuracy", 0)) < 1e-3,
          f"metrics={metrics.get('accuracy')} payload={confusion.get('accuracy')}")

    # The response contract is strict: an unknown field must be rejected the
    # same way FastAPI rejects an unexpected request field (422).
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from pydantic import ValidationError

        from app.schemas import ConfusionMatrixOut

        try:
            ConfusionMatrixOut.model_validate({**confusion, "bogus_field": 1})
            unknown_rejected = False
        except ValidationError:
            unknown_rejected = True
        check("confusion: unknown payload field rejected (422 contract)", unknown_rejected)
    except ImportError:  # pragma: no cover - app package not importable
        check("confusion: unknown payload field rejected (422 contract)", False,
              "app.schemas not importable")

    status, body, _ = request(
        "POST", f"/api/dataset/{dataset_id}/execute",
        {"decisions": [], "bogus_top_level": True},
    )
    check("unknown execute field rejected (422)", status == 422,
          str(body.get("error", {}))[:120])

    # --- regression target: null payload + human-readable reason --------- #
    status, body, _ = request(
        "POST", f"/api/dataset/{dataset_id}/configure",
        {"learning_type": "supervised", "target": "value"},
    )
    check("configure continuous target → regression",
          status == 200 and body.get("task") == "regression", str(body.get("task")))

    status, body, _ = request(
        "POST", f"/api/dataset/{dataset_id}/execute",
        {"decisions": [], "drop_duplicates": True, "drop_missing_target": True},
    )
    check("regression execute returns null confusion",
          status == 200 and body.get("confusion") is None,
          str(body.get("error") or body.get("confusion"))[:140])
    check("regression reason surfaced in metrics",
          "regression" in (body.get("metrics", {}).get("confusion_reason") or ""),
          str(body.get("metrics", {}).get("confusion_reason"))[:140])

    status, body, _ = request("GET", f"/api/dataset/{dataset_id}/confusion")
    hint = (body.get("error") or {}).get("hint", "")
    check("regression GET /confusion → 422 with reason",
          status == 422 and "regression" in hint, f"status={status} hint={hint[:120]}")

    # --- eligible but never executed → 404 ------------------------------ #
    status, fresh, _ = upload_multipart("/api/dataset/upload", "fresh.csv", make_csv())
    check("second upload for the 404 path", status == 201, f"status={status}")
    fresh_id = fresh["dataset_id"]
    status, _, _ = request(
        "POST", f"/api/dataset/{fresh_id}/configure",
        {"learning_type": "supervised", "target": "label"},
    )
    check("second dataset configured", status == 200, f"status={status}")
    status, body, _ = request("GET", f"/api/dataset/{fresh_id}/confusion")
    hint = (body.get("error") or {}).get("hint", "")
    check("not-executed GET /confusion → 404 with hint",
          status == 404 and bool(hint), f"status={status} hint={hint[:120]}")
    request("DELETE", f"/api/dataset/{fresh_id}")

    status, body, _ = request("DELETE", f"/api/dataset/{dataset_id}")
    check("delete session", status == 200 and body["deleted"] is True)
    status, _, _ = request("GET", f"/api/dataset/{dataset_id}/profile")
    check("session gone after delete", status == 404)

    print()
    print("=" * 70)
    if FAILURES:
        print(f"RESULT: {len(FAILURES)} FAILURE(S)")
        for failure in FAILURES:
            print(f"  - {failure}")
        return 1
    print("RESULT: ALL HTTP CHECKS PASSED")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
