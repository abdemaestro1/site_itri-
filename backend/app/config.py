"""Runtime configuration for the DataPrep Studio backend.

All values are overridable through environment variables so the same code base
can run in development, CI and production without edits.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_str(name: str, default: str) -> str:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip() or default


# `backend/` directory (two levels up from this file: app/config.py).
BASE_DIR = Path(__file__).resolve().parents[1]
# Vite build output that FastAPI serves as a static SPA in production.
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"


# --------------------------------------------------------------------------- #
# Allowed CORS origins
#
# READ FROM THE ENVIRONMENT ONLY — never hardcode them.
#   ALLOWED_ORIGINS  (preferred)  comma-separated list of full origins
#   CORS_ORIGINS     (legacy)     honoured for backward compatibility
#
# A wildcard ("*") is refused when APP_ENV=production: an API that accepts
# every origin also accepts every other website.
# --------------------------------------------------------------------------- #
_DEFAULT_ORIGINS = (
    "http://localhost:5173,http://127.0.0.1:5173,"
    "http://localhost:8080,http://127.0.0.1:8080,"
    "http://localhost:8000,http://127.0.0.1:8000"
)


def _parse_allowed_origins() -> tuple[str, ...]:
    raw = os.getenv("ALLOWED_ORIGINS")
    if raw is None:
        raw = os.getenv("CORS_ORIGINS", _DEFAULT_ORIGINS)

    origins: list[str] = []
    for item in raw.split(","):
        origin = item.strip().rstrip("/")
        if not origin:
            continue
        if origin == "*":
            if _env_str("APP_ENV", "production").lower() == "production":
                raise RuntimeError(
                    "ALLOWED_ORIGINS contains a wildcard ('*'), which is not allowed "
                    "when APP_ENV=production. List explicit origins instead, e.g. "
                    "ALLOWED_ORIGINS=https://app.example.com"
                )
            origins.append(origin)
            continue
        if not origin.startswith(("http://", "https://")):
            raise RuntimeError(
                f"Invalid origin {origin!r} in ALLOWED_ORIGINS: an origin must include "
                "its scheme, e.g. https://app.example.com"
            )
        origins.append(origin)
    return tuple(origins)


ALLOWED_ORIGINS: tuple[str, ...] = _parse_allowed_origins()


@dataclass(frozen=True)
class Settings:
    """Immutable application settings."""

    # --- Runtime / deployment ----------------------------------------------
    # production | development — controls hardening such as the CORS wildcard ban.
    app_env: str = _env_str("APP_ENV", "production").lower()
    # debug | info | warning | error — applied to the app and uvicorn loggers.
    log_level: str = _env_str("LOG_LEVEL", "info").lower()
    # Port the API listens on (read from $PORT, see the Dockerfile CMD).
    port: int = _env_int("PORT", 8000)
    # Swagger/ReDoc/OpenAPI can be switched off for a public deployment.
    enable_docs: bool = _env_bool("ENABLE_DOCS", True)
    # Explicit, environment-driven CORS allow-list (never "*").
    allowed_origins: tuple[str, ...] = ALLOWED_ORIGINS

    # --- Upload constraints -------------------------------------------------
    max_upload_mb: int = _env_int("MAX_UPLOAD_MB", 100)
    max_rows: int = _env_int("MAX_ROWS", 500_000)
    max_columns: int = _env_int("MAX_COLUMNS", 500)
    allowed_extensions: tuple[str, ...] = (".csv", ".tsv", ".txt", ".xls", ".xlsx", ".xlsm")

    # --- Leakage-safe execution --------------------------------------------
    test_size: float = _env_float("TEST_SIZE", 0.2)
    random_state: int = _env_int("RANDOM_STATE", 42)
    # Fitting a pipeline on more than this many rows is pointless for a preview.
    preview_fit_cap: int = _env_int("PREVIEW_FIT_CAP", 5_000)
    preview_rows: int = _env_int("PREVIEW_ROWS", 12)

    # --- EDA limits ---------------------------------------------------------
    heatmap_sample_rows: int = _env_int("HEATMAP_SAMPLE_ROWS", 120)
    max_correlation_features: int = _env_int("MAX_CORRELATION_FEATURES", 18)
    histogram_bins: int = _env_int("HISTOGRAM_BINS", 24)
    max_categories_in_chart: int = _env_int("MAX_CATEGORIES_IN_CHART", 12)

    # --- Session store ------------------------------------------------------
    max_sessions: int = _env_int("MAX_SESSIONS", 25)
    session_ttl_minutes: int = _env_int("SESSION_TTL_MINUTES", 180)

    # --- HTTP ---------------------------------------------------------------
    serve_frontend: bool = _env_bool("SERVE_FRONTEND", True)

    # --- Quality thresholds used by the recommendation engine --------------
    outlier_iqr_factor: float = 1.5           # Tukey fence multiplier
    missing_low_threshold: float = 0.005   # > 0.5 % missing  -> low severity
    missing_medium_threshold: float = 0.05  # > 5 % missing   -> medium severity
    missing_high_threshold: float = 0.30    # > 30 % missing  -> high severity
    outlier_medium_threshold: float = 0.02  # > 2 % outliers  -> medium severity
    outlier_high_threshold: float = 0.10    # > 10 % outliers -> high severity
    skew_threshold: float = 1.0             # |skew| > 1      -> skewed
    correlation_threshold: float = 0.95     # |r| > 0.95      -> multicollinearity
    rare_category_threshold: float = 0.01   # < 1 % frequency -> rare category
    high_cardinality_absolute: int = 30
    high_cardinality_ratio: float = 0.4
    id_like_unique_ratio: float = 0.95      # unique ratio above this -> identifier
    # SMOTE is offered when minority/majority < this ratio (classification only).
    imbalance_ratio_threshold: float = _env_float("IMBALANCE_RATIO_THRESHOLD", 0.5)

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def cors_origins(self) -> tuple[str, ...]:
        """Backward-compatible alias for :attr:`allowed_origins`."""
        return self.allowed_origins


settings = Settings()
