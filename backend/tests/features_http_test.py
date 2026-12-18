"""HTTP-level smoke test for the feature-selection endpoints.

Usage: python tests/features_http_test.py [base_url]
"""

from __future__ import annotations

import io
import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8017"
FAILURES: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    print(f"  [{'PASS' if condition else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))
    if not condition:
        FAILURES.append(label)


def upload_multipart(path: str, filename: str, content: bytes):
    boundary = "----dataprepBoundaryFs9"
    parts = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: text/csv\r\n\r\n"
    ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"{BASE}{path}",
        data=parts,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            return response.status, json.loads(response.read()), dict(response.headers)
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read()), dict(exc.headers)
        except Exception:
            return exc.code, {}, dict(exc.headers)


def request(method: str, path: str, body=None, raw=False):
    data = None
    headers = {}
    if body is not None:
        if isinstance(body, bytes):
            data = body
            headers["Content-Type"] = "text/csv"
        else:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"{BASE}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as response:
            payload = response.read()
            if raw:
                return response.status, payload, dict(response.headers)
            return response.status, json.loads(payload), dict(response.headers)
    except urllib.error.HTTPError as exc:
        payload = exc.read()
        try:
            return exc.code, json.loads(payload), dict(exc.headers)
        except Exception:
            return exc.code, {"raw": payload[:200]}, dict(exc.headers)


def main() -> int:
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(3)
    n = 300
    strong = rng.normal(0, 1, n)
    noise = rng.normal(0, 1, n)
    colour = rng.choice(["r", "g", "b"], n)
    y = (strong + rng.normal(0, 0.7, n) > 0).astype(int)
    df = pd.DataFrame({
        "strong": strong, "noise": noise, "colour": colour,
        "row_id": np.arange(n), "target": y,
    })
    csv_bytes = df.to_csv(index=False).encode()

    print("\n1. upload + configure")
    status, upload, _ = upload_multipart("/api/dataset/upload", "sample.csv", csv_bytes)
    check("upload 201", status == 201, str(status))
    dataset_id = upload["dataset_id"]

    status, configured, _ = request(
        "POST", f"/api/dataset/{dataset_id}/configure",
        {"learning_type": "supervised", "target": "target"},
    )
    check("configure 200", status == 200, str(status))

    print("\n2. meta")
    status, meta, _ = request("GET", f"/api/dataset/{dataset_id}/feature-selection/meta?target=target")
    check("meta 200", status == 200, str(status))
    check("meta lists all columns", len(meta["columns"]) == df.shape[1])
    check("meta suggests classification", meta["target"]["suggested_task"] == "classification")
    check("meta carries the class distribution", len(meta["target"]["classes"]) == 2)

    print("\n3. run — filter / wrapper / embedded")
    status, filt, _ = request(
        "POST", f"/api/dataset/{dataset_id}/feature-selection/run",
        {"target": "target", "method": "filter",
         "filter": {"metric": "auto", "selection": "threshold", "threshold": 0.1, "top_k": 5}},
    )
    check("filter run 200", status == 200, str(status))
    check("filter kept the strong feature", "strong" in filt.get("kept", []), str(filt.get("kept")))
    check("filter excluded the id column",
          any(e["feature"] == "row_id" for e in filt.get("excluded", [])))
    check("filter ranks present", [f["rank"] for f in filt["features"] if f["eligible"]]
          == list(range(1, filt["summary"]["features_scored"] + 1)))

    status, wrap, _ = request(
        "POST", f"/api/dataset/{dataset_id}/feature-selection/run",
        {"target": "target", "method": "wrapper",
         "wrapper": {"strategy": "forward", "metric": "accuracy", "estimator": "linear",
                     "n_features": 2, "min_improvement": 0.001, "max_steps": 8}},
    )
    check("wrapper run 200", status == 200, str(status))
    check("wrapper produced a history", len(wrap.get("history") or []) >= 2)
    check("wrapper reports baseline + final",
          wrap.get("baseline_value") is not None and wrap.get("final_value") is not None)

    status, embed, _ = request(
        "POST", f"/api/dataset/{dataset_id}/feature-selection/run",
        {"target": "target", "method": "embedded",
         "embedded": {"estimator": "random_forest", "selection": "topk",
                      "threshold": 0.02, "top_k": 2}},
    )
    check("embedded run 200", status == 200, str(status))
    check("embedded top-K keeps 2", len(embed.get("kept") or []) == 2, str(embed.get("kept")))

    print("\n4. validation errors keep the envelope")
    status, err, _ = request(
        "POST", f"/api/dataset/{dataset_id}/feature-selection/run",
        {"target": "target", "method": "filter", "filter": {"threshold": 2}},
    )
    check("threshold > 1 rejected with 422", status == 422, str(status))
    check("error envelope present", "error" in err and "message" in err.get("error", {}))

    status, err, _ = request(
        "POST", f"/api/dataset/{dataset_id}/feature-selection/run",
        {"target": "ghost", "method": "filter"},
    )
    check("unknown target → 4xx with hint", status >= 400 and status < 500, str(status))

    print("\n5. apply + download")
    keep = filt["kept"]
    status, applied, _ = request(
        "POST", f"/api/dataset/{dataset_id}/feature-selection/apply",
        {"features": keep + ["target"]},
    )
    check("apply 200", status == 200, str(status))
    check("apply returns ordered features",
          applied["selected_features"] == [c for c in df.columns
                                           if c in set(keep) and c != "target"],
          str(applied.get("selected_features")))

    status, csv_body, headers = request(
        "GET", f"/api/dataset/{dataset_id}/feature-selection/download?format=csv", raw=True
    )
    check("download 200", status == 200, str(status))
    exported = pd.read_csv(io.BytesIO(csv_body))
    expected = [c for c in df.columns if c in set(applied["selected_features"]) or c == "target"]
    check("download columns = kept + target", list(exported.columns) == expected,
          str(list(exported.columns)))
    check("download keeps every row", len(exported) == n)
    disposition = headers.get("content-disposition") or headers.get("Content-Disposition") or ""
    check("attachment header set", "selected.csv" in disposition, disposition[:80])

    status, xlsx_body, _ = request(
        "GET", f"/api/dataset/{dataset_id}/feature-selection/download?format=xlsx", raw=True
    )
    check("xlsx download 200", status == 200 and len(xlsx_body) > 1000, str(status))

    print("\n6. state restore after reload")
    status, state, _ = request("GET", f"/api/dataset/{dataset_id}")
    check("state 200", status == 200, str(status))
    check("state restores feature_selection", state.get("feature_selection") is not None)
    check("state restores selected_features",
          state.get("selected_features") == applied["selected_features"])

    print("\n7. re-target invalidates the selection")
    status, _, _ = request(
        "POST", f"/api/dataset/{dataset_id}/configure",
        {"learning_type": "supervised", "target": "strong"},
    )
    check("re-configure 200", status == 200, str(status))
    status, state, _ = request("GET", f"/api/dataset/{dataset_id}")
    check("feature_selection cleared", state.get("feature_selection") is None)
    check("selected_features cleared", state.get("selected_features") is None)

    # cleanup
    request("DELETE", f"/api/dataset/{dataset_id}")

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
