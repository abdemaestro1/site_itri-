"""Thread-safe, LRU-bounded in-memory registry of uploaded datasets.

Each browser session uploads a file once and then reuses the ``dataset_id``
for profiling, planning, previewing, executing and downloading. The store is
bounded so a long-running server cannot grow without limit.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from .config import settings
from .errors import NotFoundError


@dataclass
class DatasetSession:
    """All state attached to one uploaded file."""

    dataset_id: str
    filename: str
    df: pd.DataFrame
    size_bytes: int
    created_at: float = field(default_factory=time.time)
    warnings: list[str] = field(default_factory=list)
    # Values that were NaN-ed out at import time (infinite values are unusable).
    infinite_counts: dict[str, int] = field(default_factory=dict)

    # --- configuration ------------------------------------------------------
    learning_type: str | None = None
    target: str | None = None
    task: str | None = None

    # --- derived state (cached lazily) -------------------------------------
    profile: dict[str, Any] | None = None
    analysis: dict[str, Any] | None = None

    # --- plan / execution ---------------------------------------------------
    decisions: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Row-level options plus the optional SMOTE configuration (nested dict).
    options: dict[str, Any] = field(
        default_factory=lambda: {"drop_duplicates": True, "drop_missing_target": True}
    )
    execution: dict[str, Any] | None = None
    clean_df: pd.DataFrame | None = None
    # --- feature selection (step 4) ----------------------------------------
    # Last run payload (scores, kept/dropped, history) and the keep-list the
    # user actually applied for export. Both are cleared when the target
    # changes, because they are derived from it.
    feature_selection: dict[str, Any] | None = None
    selected_features: list[str] | None = None
    last_access: float = field(default_factory=time.time)

    # Serialises plan/preview/execute operations for this dataset.
    lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    @property
    def configured(self) -> bool:
        return self.learning_type is not None

    @property
    def feature_columns(self) -> list[str]:
        if self.target is None:
            return list(self.df.columns)
        return [column for column in self.df.columns if column != self.target]


class DatasetStore:
    """LRU map of ``dataset_id -> DatasetSession`` protected by a lock."""

    def __init__(self, max_sessions: int | None = None) -> None:
        self._max_sessions = max_sessions or settings.max_sessions
        self._sessions: "OrderedDict[str, DatasetSession]" = OrderedDict()
        self._lock = threading.RLock()

    # -- lifecycle ---------------------------------------------------------- #
    def create(self, filename: str, df: pd.DataFrame, size_bytes: int,
               warnings: list[str] | None = None) -> DatasetSession:
        session = DatasetSession(
            dataset_id=uuid.uuid4().hex,
            filename=filename,
            df=df,
            size_bytes=size_bytes,
            warnings=list(warnings or []),
        )
        with self._lock:
            self._sessions[session.dataset_id] = session
            self._evict_locked()
        return session

    def get(self, dataset_id: str) -> DatasetSession:
        with self._lock:
            session = self._sessions.get(dataset_id)
            if session is None:
                raise NotFoundError(
                    "Dataset session not found.",
                    hint="The session may have expired after "
                    f"{settings.session_ttl_minutes} minutes — upload the file again.",
                )
            self._sessions.move_to_end(dataset_id)
            session.last_access = time.time()
            return session

    def delete(self, dataset_id: str) -> bool:
        with self._lock:
            return self._sessions.pop(dataset_id, None) is not None

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {"sessions": len(self._sessions), "max_sessions": self._max_sessions}

    # -- internals ---------------------------------------------------------- #
    def _evict_locked(self) -> None:
        """Drop expired entries, then the least recently used ones."""
        cutoff = time.time() - settings.session_ttl_minutes * 60
        expired = [
            key for key, session in self._sessions.items() if session.last_access < cutoff
        ]
        for key in expired:
            self._sessions.pop(key, None)
        while len(self._sessions) > self._max_sessions:
            self._sessions.popitem(last=False)


store = DatasetStore()
