# Data Cleaner

**Data preprocessing & cleaning platform** — upload a messy CSV/Excel file, explore it,
review every anomaly with its statistical justification, run a leakage-safe cleaning
pipeline (with optional **SMOTE class balancing** for imbalanced classification targets),
evaluate it with a **confusion matrix** on the held-out test split, and download the cleaned
dataset plus an automated multi-sheet Excel report.

Built as a TP (Travaux Pratiques) deliverable: a **React (Vite + Tailwind CSS)** frontend
on top of a **FastAPI** backend using **pandas** and **scikit-learn**.

---

## Architecture

```
                        ┌─────────────────────────────────────────────┐
  browser  ──HTTP──▶    │  frontend container  (nginx:1.27-alpine)    │
  :8080                 │  • serves the built React bundle            │
                        │  • SPA fallback → React Router deep links   │
                        │  • gzip + security headers                  │
                        └───────────────────┬─────────────────────────┘
                                            │  /api/*  (internal network, :8000)
                                            ▼
                        ┌─────────────────────────────────────────────┐
                        │  backend container  (python:3.12-slim)      │
                        │  • FastAPI + uvicorn (non-root user)        │
                        │  • pandas · NumPy · scikit-learn            │
                        │  • in-memory dataset sessions (no database) │
                        │  • /health liveness probe                   │
                        └─────────────────────────────────────────────┘
```

By default the browser only talks to **one origin** (nginx), which proxies `/api` to the
backend — so no CORS is involved. The backend is additionally published on
`127.0.0.1:8000` so you can open the Swagger UI locally.

| Layer | Technology |
|---|---|
| Frontend | React 18 · **Vite 5** · Tailwind CSS 3 · react-router-dom · Recharts · lucide-react |
| Backend | FastAPI · Pydantic v2 · uvicorn |
| Data / ML | pandas · NumPy · scikit-learn (per-feature `Pipeline`s, fit on the train split only) · imbalanced-learn (SMOTE) |
| Reporting | xlsxwriter (report) + openpyxl (dataset export) |
| Infra | Docker multi-stage builds · Docker Compose · Nginx |

---

## Prerequisites

| Tool | Version | Check |
|---|---|---|
| Docker Engine | 20.10+ | `docker --version` |
| Docker Compose | v2 (`docker compose`) | `docker compose version` |
| Git | any | `git --version` |

> Only needed for local development **without** Docker: Python 3.12+, Node 20+ (nvm works well).

---

## Quick start (Docker — recommended)

> **Just want it running?** With Node 20+ and Python 3.12 installed, skip Docker and run
> `npm run dev` from the project root — it starts the API and the UI together (see
> *Local development* below).

### 1. Clone the repository

```bash
git clone <repository-url>
cd TP-site-web-itri
```

### 2. Configure the environment

```bash
cp .env.example .env
```

Open `.env` and adjust at least:

| Variable | Default | Purpose |
|---|---|---|
| `FRONTEND_PORT` | `8080` | Port of the web UI you open in the browser |
| `PORT` | `8000` | Port of the API (published on `127.0.0.1` only) |
| `ALLOWED_ORIGINS` | `http://localhost:8080,…` | Origins allowed to call the API directly |
| `VITE_API_BASE` | *(empty)* | API base URL **baked into the bundle at build time** |
| `MAX_UPLOAD_MB` | `100` | Upload limit, enforced by both Nginx and FastAPI |
| `LOG_LEVEL` | `info` | `debug` \| `info` \| `warning` \| `error` |
| `SECRET_KEY` | placeholder | Reserved for future auth — generate with `openssl rand -hex 32` |

Every value has a safe default, so the stack also runs **without** a `.env` file.

### 3. Build and start

```bash
docker compose up --build
```

or, with the legacy binary name:

```bash
docker-compose up --build
```

First build takes a few minutes (scikit-learn/pandas wheels + `npm ci`). Add `-d` to run
in the background:

```bash
docker compose up --build -d
```

### 4. Open the application

| URL | What it is |
|---|---|
| <http://localhost:8080> | **The application** (present this one) |
| <http://127.0.0.1:8000/api/docs> | Swagger UI / API documentation |
| <http://127.0.0.1:8000/health> | Backend liveness probe → `{"status":"ok"}` |
| <http://localhost:8080/healthz> | Frontend liveness probe → `ok` |

Change `FRONTEND_PORT` or `PORT` in `.env` if the defaults are taken.

---

## Configuration reference

All variables live in `.env` (git-ignored — **never commit it**). Compose reads them for
`${VARIABLE}` interpolation and passes them to the containers.

| Variable | Default | Consumed by | Description |
|---|---|---|---|
| `APP_ENV` | `production` | backend | `production` forbids wildcard CORS origins |
| `PORT` | `8000` | compose → backend | Host port for the API (`127.0.0.1` bound) |
| `FRONTEND_PORT` | `8080` | compose → frontend | Host port for the web UI |
| `LOG_LEVEL` | `info` | backend | Application + uvicorn log level |
| `ALLOWED_ORIGINS` | localhost list | backend | Comma-separated CORS allow-list, no `*` in production |
| `VITE_API_BASE` | *(empty)* | frontend **build** | API base URL; empty = same-origin `/api` proxy |
| `MAX_UPLOAD_MB` | `100` | backend + nginx | Maximum request body size |
| `MAX_ROWS` / `MAX_COLUMNS` | `500000` / `500` | backend | Dataset guardrails |
| `MAX_SESSIONS` / `SESSION_TTL_MINUTES` | `25` / `180` | backend | In-memory dataset sessions (LRU + TTL) |
| `TEST_SIZE` / `RANDOM_STATE` | `0.2` / `42` | backend | Leakage-safe train/test split |
| `IMBALANCE_RATIO_THRESHOLD` | `0.5` | backend | Below this minority/majority ratio a target is flagged imbalanced (SMOTE offered) |
| `ENABLE_DOCS` | `true` | backend | Set `false` to hide `/api/docs` publicly |
| `SECRET_KEY` | placeholder | — | Reserved for future auth; not read by the current build |

> **`VITE_API_BASE` is a build-time variable.** Vite inlines `import.meta.env.VITE_*` into
> the JavaScript bundle, so changing it requires a rebuild:
> `docker compose build --no-cache frontend`.

---

## Local development (without Docker)

The repository root ships a `package.json` with convenience scripts, so the whole
stack starts with one command — from the **project root**, not from `frontend/`:

```bash
npm run dev          # FastAPI :8000 + Vite :5173  (proxies /api → :8000)
```

| Command | What it starts |
|---|---|
| `npm run dev` | backend **and** frontend, tagged output, one Ctrl+C stops both |
| `npm run dev:api` | FastAPI only → <http://127.0.0.1:8000/api/docs> |
| `npm run dev:web` | Vite only → <http://localhost:5173> |
| `npm run build` | production bundle into `frontend/dist/` |
| `npm start` | FastAPI serving the built bundle on a single port → <http://127.0.0.1:8000> |
| `npm test` | backend smoke test (no server needed) |

One-time setup (the launcher finds `.venv` on Windows and `.venv/bin` on Linux/macOS):

```bash
python -m venv .venv
.venv/Scripts/pip install -r backend/requirements.txt   # macOS/Linux: .venv/bin/pip
npm --prefix frontend install
```

Prefer to run the two processes yourself? The underlying commands are still:

```bash
# Terminal 1 — backend
.venv/Scripts/python -m uvicorn app.main:app --reload --port 8000 --app-dir backend

# Terminal 2 — frontend
npm --prefix frontend run dev        # http://localhost:5173
```

Vite only exposes variables prefixed with `VITE_` — see `frontend/.env.example`.

---

## Tests

```bash
# End-to-end logic + leakage assertions (no server needed)
npm test

# Same suite by hand (Windows path shown; use .venv/bin/python on Linux/macOS)
cd backend && ..\.venv\Scripts\python.exe tests/smoke_test.py

# Feature selection — all three families + router contract (no server needed)
cd backend && ../.venv/bin/python tests/feature_selection_test.py

# HTTP contract tests (needs a running server on :8000)
<<<<<<< HEAD
.venv/bin/uvicorn app.main:app --port 8000 --app-dir backend &
cd backend && ../.venv/bin/python tests/api_test.py
cd backend && ../.venv/bin/python tests/features_http_test.py
=======
npm run dev:api        # in a second terminal
npm test -- tests/api_test.py
>>>>>>> improuve
```

The smoke test contains a **direct leakage assertion**: the fitted scaler's centre must
equal the *training-split* statistic and must differ from the full-data statistic.

---

## Confusion matrix

For a **supervised classification** target the execution step also fits a default
classifier (`RandomForestClassifier`, 100 trees, `RANDOM_STATE`) and scores it, producing a
confusion matrix (error matrix) that the UI, the API and the Excel report all share.

| | |
|---|---|
| **Backend** | `app/core/confusion.py` — `compute_confusion()` (pure metric maths), `detect_confusion_eligibility()` (guard + reason), `fit_and_evaluate()` (fit → predict → payload) |
| **Wired in** | `executor.py` attaches it to `ExecutionResult.confusion` and mirrors `accuracy` / `macro_f1` / `weighted_f1` into `metrics` |
| **Contract** | `ConfusionMatrixOut` (`schemas.py`, `extra="forbid"`); `ExecuteResponse.confusion` is `null` for regression / unsupervised runs |
| **Endpoint** | `GET /api/dataset/{id}/confusion` → `200` with the payload, `422` when ineligible (with the reason in `hint`), `404` when eligible but not yet computed |
| **Persistence** | stored in `session.execution` like `smote`, so a browser reload restores it |
| **Report** | `Confusion_Matrix` sheet: counts with a red→amber→green colour scale, a row-normalised table, per-class precision/recall/F1/support and a summary block |
| **Frontend** | `ConfusionMatrixCard.jsx` on the Export page — CSS-grid heatmap, Counts / Normalized toggle, per-cell tooltip, per-class table, accuracy & macro-F1 badges |

**Payload shape**

```json
{
  "labels": ["no", "yes"],
  "matrix": [[41, 16], [14, 4]],
  "normalized": [[0.719, 0.281], [0.778, 0.222]],
  "per_class": [{"label": "no", "precision": 0.74, "recall": 0.72, "f1": 0.73, "support": 57}],
  "accuracy": 0.6, "macro_f1": 0.47, "weighted_f1": 0.61, "total": 75,
  "binary": {"positive_label": "yes", "negative_label": "no", "tp": 4, "fp": 16, "fn": 14, "tn": 41},
  "model": "RandomForestClassifier", "scope": "held-out test split only",
  "train_rows": 300, "synthetic_rows_in_eval": 0
}
```

* `matrix` is rows = actual, columns = predicted; a class absent from the evaluated split
  keeps a zero row/column instead of disappearing.
* `normalized` is row-normalised (a zero-support row is `0.0`, never a division by zero).
* For binary problems `binary` states the **positive class explicitly** — the minority class
  of the evaluated rows, ties falling back to the last label (scikit-learn `classes_[1]`
  convention) — and gives `tp` / `fp` / `fn` / `tn`, which always sum to `total`.
* **Eligibility**: supervised + classification + ≥ 2 classes. Otherwise the payload is `null`
  and `metrics.confusion_reason` carries a human-readable explanation, which the UI shows as
  an honest "not applicable" state instead of an empty chart.

### Leakage contract (mandatory)

The same rigor as SMOTE applies, and it is enforced in code, not by convention:

1. The classifier is fitted **on the training split only** — the natural rows that survived
   preparation plus the SMOTE synthetic tail (both derive from `train_idx`).
2. The matrix is computed **only on the held-out test split** — never on a training row.
3. Rows flagged `is_synthetic` can never enter the evaluation set: the test frame is built
   from the *pre-SMOTE* transform, and `fit_and_evaluate()` additionally drops any flagged
   row and reports the count in `synthetic_rows_in_eval` (always `0`).

Assertions live in the smoke test (`matrix sums to the test-set size`,
`synthetic_rows_in_eval == 0`, `fit_and_evaluate` scores exactly `len(test_idx)` rows).

---

## Feature selection

Step 4 of the wizard scores **every candidate column against the target (Y)** with one of the
three foundational families and exports the pruned dataset.

| Family | Methods | Score (normalised to [0, 1]) | Keep rule |
|---|---|---|---|
| **Filter** | Pearson r (numeric) · χ² → Cramér's V (categorical) · mutual information (any dependence) | relevance of the feature to Y | threshold (`score ≥ t`) or top-K |
| **Wrapper** | forward selection · backward elimination · RFE — evaluated on a held-out split | change in the validation metric (gain / removal delta / final weight) | stop at K or on the plateau tolerance |
| **Embedded** | Random Forest impurity importance · Lasso / Ridge \|coefficient\| (one fit) | share of the total model weight | threshold or top-K |

| | |
|---|---|
| **Backend** | `app/core/feature_selection.py` — one float matrix column per original feature (ordinal-encoded + imputed, analysis-only), `run_feature_selection()` dispatches to `_run_filter` / `_run_wrapper` / `_run_embedded` |
| **Contract** | `FeatureSelectionRequest` + `FilterParams` / `WrapperParams` / `EmbeddedParams` / `ApplySelectionRequest` (`schemas.py`, `extra="forbid"`, strict) |
| **Endpoints** | `GET …/feature-selection/meta` (columns + target preview) · `POST …/run` · `POST …/apply` · `GET …/download?format=csv\|xlsx` |
| **Persistence** | `session.feature_selection` (last run) + `session.selected_features` (applied keep-list) — restored by `GET /api/dataset/{id}`, both invalidated when the target changes |
| **Leakage** | wrapper methods score on a held-out 80/20 split; any standardisation is fitted on the train rows only; everything seeded with `RANDOM_STATE` |
| **Frontend** | `FeatureSelectionPage.jsx` — 4-step wizard (target → method & params → importance charts → export); horizontal bar chart (kept = green, dropped = slate), wrapper trajectory line chart, ranking table with click-to-override status pills |

* Unscorable columns (datetime / free text / identifier) are reported as **excluded** with a
  reason instead of being ranked low; they leave the export unless explicitly included.
* The export is **standalone**: it prunes the original uploaded table and does not touch the
  cleaning pipeline — both artefacts can coexist.

---

## Security notes

* **Secrets** — only environment variables; `.env` is git-ignored (`.env` / `.env.*`
  patterns in `.gitignore`) and `.env.example` contains placeholders only.
* **CORS** — explicit allow-list from `ALLOWED_ORIGINS`; a wildcard (`*`) aborts startup
  when `APP_ENV=production`.
* **Strict input validation** — request bodies use Pydantic models with
  `extra="forbid"` + `strict=True` (unknown fields and type coercion are rejected with 422).
* **Upload limits** — enforced twice: Nginx `client_max_body_size` and an ASGI middleware
  that returns `413` *before* the body is buffered.
* **Containers** — backend runs as a non-root user (`uid 10001`); images contain only
  production dependencies (no tests, no `.env`, no caches).
* **HTTP headers** — Nginx sets `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`, `Permissions-Policy`, a CSP and `server_tokens off`.
* **No data leakage** — imputers/scalers/encoders are `fit` on the training split only.
* **Leakage-safe SMOTE** — synthetic minority rows are interpolated from the training
  split only (held-out rows never contribute a neighbour), appended at the end of the
  export and flagged in an `is_synthetic` column so they can be audited or dropped.
* **Leakage-safe evaluation** — the confusion matrix is computed on the held-out test split
  only: no training row and no `is_synthetic` row is ever scored.

---

## Troubleshooting

| Symptom | Cause & fix |
|---|---|
| `port is already allocated` | Another service uses 8080/8000 → change `FRONTEND_PORT` / `PORT` in `.env`, then `docker compose up -d` |
| `frontend` container restarts, logs show *dependency failed to start* | The backend never became healthy → `docker compose logs backend` |
| Page loads but uploads fail with *Cannot reach the server* | Backend is down or not ready → `docker compose ps` (both should be `healthy`), `docker compose logs backend` |
| Changed `VITE_API_BASE`, nothing happens | It is compiled into the bundle → `docker compose build --no-cache frontend && docker compose up -d` |
| Browser console: CORS error | You set a cross-origin `VITE_API_BASE` → add that exact origin to `ALLOWED_ORIGINS` and restart |
| `413 file_too_large` on upload | File exceeds `MAX_UPLOAD_MB` → raise it in `.env` **and** keep nginx `client_max_body_size` (in `frontend/nginx.conf`) in sync |
| `422 invalid_payload` on plan/configure | Strict schema: an unknown field or a wrong type was sent (e.g. `"true"` instead of `true`) |
| Old JS/CSS after a redeploy | Hard-refresh (`Ctrl+Shift+R`); `index.html` is served with `no-cache`, hashed assets are immutable |
| `docker compose` says unknown option / old syntax | Install the Compose **v2 plugin** (`docker compose version`) |
| Build fails on `npm ci` | Delete stale host state: `rm -rf frontend/node_modules && docker compose build --no-cache frontend` |

Useful commands while debugging:

```bash
docker compose ps                 # status + health
docker compose logs -f backend    # API logs (LOG_LEVEL controls verbosity)
docker compose logs -f frontend   # nginx logs
```

---

## Stop and clean up

```bash
docker compose stop          # stop containers (keep them)
docker compose down          # stop + remove containers & networks (keep images)
docker compose down -v       # also remove named volumes
docker compose down --rmi local --volumes   # also remove the images built here
docker system prune -f       # optional: reclaim dangling build cache
```

To rebuild from scratch after pulling changes:

```bash
docker compose build --no-cache
docker compose up -d
```

---

## Project structure

```
TP-site-web-itri/
├── docker-compose.yml          # orchestration: frontend + backend + healthchecks
├── package.json                # npm entry point: dev · build · start · test
├── scripts/                    # dev.mjs (API + UI launcher) · test-backend.mjs
├── .env.example                # all supported environment variables (placeholders)
├── backend/
│   ├── Dockerfile              # multi-stage, slim, non-root, HEALTHCHECK
│   ├── .dockerignore
│   ├── requirements.txt        # production dependencies only
│   ├── app/
│   │   ├── main.py             # FastAPI app, CORS, body-size guard, /health
│   │   ├── config.py           # env-driven settings (PORT, ALLOWED_ORIGINS, …)
│   │   ├── errors.py           # unified {error:{code,message,hint,details}} envelope
│   │   ├── schemas.py          # strict Pydantic request/response contracts
│   │   ├── store.py            # in-memory LRU dataset sessions
│   │   ├── routers/            # dataset · analysis · execution · features
│   │   └── core/               # loading, kinds, profiling, anomalies, actions,
│   │                           # planner, executor, balancing, confusion,
│   │                           # reporting, feature_selection
│   └── tests/                  # smoke_test.py · feature_selection_test.py ·
│                               # api_test.py · features_http_test.py
└── frontend/
    ├── Dockerfile              # node:22-alpine build → nginx:1.27-alpine serve
    ├── nginx.conf              # SPA fallback, gzip, /api proxy, security headers
    ├── .dockerignore
    ├── .env.example            # VITE_API_BASE for local dev
    ├── vite.config.js          # dev proxy /api → :8000
    └── src/
        ├── api/client.js       # fetch wrapper — base URL from VITE_API_BASE
        ├── store/AppContext.jsx
<<<<<<< HEAD
        ├── components/         # ui · layout · shared · eda · preprocess · feature-selection
        └── pages/              # Import · EDA · Preprocessing · FeatureSelection · Export · 404
=======
        ├── components/         # ui · layout · shared · eda · preprocess
        └── pages/              # Intro (landing) · Import · EDA · Preprocessing · Export · 404
>>>>>>> improuve
```

---

## API overview

| Method | Route | Purpose |
|---|---|---|
| `POST` | `/api/dataset/upload` | multipart upload → dataset session |
| `POST` | `/api/dataset/{id}/configure` | learning type + target |
| `GET` | `/api/dataset/{id}` | full state (restores the UI after reload) |
| `GET` | `/api/dataset/{id}/profile` | EDA payload |
| `GET` | `/api/dataset/{id}/analysis` | anomalies, justifications, recommendations |
| `GET` | `/api/dataset/{id}/imbalance` | class distribution + SMOTE eligibility |
| `POST` | `/api/dataset/{id}/plan` | validate decisions → compiled pipeline |
| `GET` | `/api/dataset/{id}/preview` | before/after table (fit on train split only) |
| `POST` | `/api/dataset/{id}/execute` | run the pipeline → metrics + audit |
| `GET` | `/api/dataset/{id}/confusion` | confusion matrix (or the reason there is none) |
| `GET` | `/api/dataset/{id}/feature-selection/meta?target=` | column inventory + target preview |
| `POST` | `/api/dataset/{id}/feature-selection/run` | run filter / wrapper / embedded |
| `POST` | `/api/dataset/{id}/feature-selection/apply` | persist the keep-list |
| `GET` | `/api/dataset/{id}/feature-selection/download?format=csv\|xlsx` | pruned dataset (kept + target) |
| `GET` | `/api/dataset/{id}/download?format=csv\|xlsx` | cleaned dataset |
| `GET` | `/api/dataset/{id}/report` | automated Excel report |
| `DELETE` | `/api/dataset/{id}` | release the session |
| `GET` | `/health` · `/api/health` | liveness probe · detailed health |

All errors share one envelope:
`{"error": {"code": "…", "message": "…", "hint": "…", "details": …}}`.

---

*FastAPI · scikit-learn · React · Tailwind CSS · Docker*
