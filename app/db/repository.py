"""User-scoped repository layer with Postgres and offline SQLite implementations."""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterator, Sequence

ALLOWED_PREFERENCE_SOURCES = (
    "financials",
    "price_history",
    "technical_indicators",
    "documents",
    "news",
)
ALLOWED_REPORT_DETAILS = ("brief", "standard", "detailed")
ALLOWED_RISK_DISCLAIMERS = ("standard", "extended")
ALLOWED_CURRENCIES = ("INR", "USD", "EUR", "GBP")

DEFAULT_PREFERENCES: dict[str, Any] = {
    "report_detail": "standard",
    "risk_disclaimer_level": "standard",
    "default_currency": "INR",
    "preferred_sources": [],
}

_SUMMARY_HEADING_RE = re.compile(
    r"(?:^|\n)\s*(?:#{1,3}\s*summary\b|\*\*summary\*\*:?)\s*\n(.*?)(?=\n\s*(?:#{1,3}\s+|\*\*[A-Za-z][^*\n]*\*\*\s*\n)|\Z)",
    re.IGNORECASE | re.DOTALL,
)


class PreferenceValidationError(ValueError):
    """Raised when preferences contain unknown keys or invalid values."""


@dataclass(frozen=True)
class UserRecord:
    id: str
    name: str
    api_key_hash: str
    created_at: str
    disabled: bool = False


@dataclass(frozen=True)
class HistoryRecord:
    id: str
    user_id: str
    thread_id: str
    query: str
    company: str
    ticker: str | None
    sources_used: list[str]
    report_summary: str
    document_ids: list[str]
    created_at: str


def extract_report_summary(report: str, max_chars: int = 1500) -> str:
    """Deterministically extract the Summary section or first ``max_chars`` chars."""
    text = (report or "").strip()
    if not text:
        return ""
    match = _SUMMARY_HEADING_RE.search(text)
    if match:
        summary = match.group(1).strip()
        if summary:
            return summary[:max_chars]
    return text[:max_chars]


def validate_preferences_update(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate preference keys and values strictly against the allowlist."""
    if not isinstance(payload, dict) or not payload:
        raise PreferenceValidationError("Preferences payload must be a non-empty JSON object.")

    unknown = sorted(set(payload.keys()) - set(DEFAULT_PREFERENCES.keys()))
    if unknown:
        raise PreferenceValidationError(f"Unknown preference key(s): {', '.join(unknown)}")

    cleaned: dict[str, Any] = {}
    for key, val in payload.items():
        if key == "report_detail":
            if val not in ALLOWED_REPORT_DETAILS:
                raise PreferenceValidationError(
                    f"report_detail must be one of {ALLOWED_REPORT_DETAILS}"
                )
            cleaned[key] = val
        elif key == "risk_disclaimer_level":
            if val not in ALLOWED_RISK_DISCLAIMERS:
                raise PreferenceValidationError(
                    f"risk_disclaimer_level must be one of {ALLOWED_RISK_DISCLAIMERS}"
                )
            cleaned[key] = val
        elif key == "default_currency":
            if val not in ALLOWED_CURRENCIES:
                raise PreferenceValidationError(
                    f"default_currency must be one of {ALLOWED_CURRENCIES}"
                )
            cleaned[key] = val
        elif key == "preferred_sources":
            if not isinstance(val, list) or any(
                not isinstance(s, str) or s not in ALLOWED_PREFERENCE_SOURCES for s in val
            ):
                raise PreferenceValidationError(
                    f"preferred_sources must be a list subset of {ALLOWED_PREFERENCE_SOURCES}"
                )
            # Deduplicate while preserving order.
            cleaned[key] = list(dict.fromkeys(val))
    return cleaned


def _query_matches_history(query: str, company: str, ticker: str | None) -> bool:
    q_low = query.lower()
    if ticker:
        t_low = ticker.strip().lower()
        t_stem = t_low.split(".", 1)[0]
        for candidate in (t_low, t_stem):
            if len(candidate) >= 2 and re.search(rf"\b{re.escape(candidate)}\b", q_low):
                return True
    c_low = (company or "").strip().lower()
    if c_low and c_low != "the uploaded document" and len(c_low) >= 2:
        if re.search(rf"\b{re.escape(c_low)}\b", q_low):
            return True
    return False


class Repository(ABC):
    """User-scoped persistence interface for users, preferences, and research history."""

    @abstractmethod
    def create_user(self, name: str, api_key_hash: str, disabled: bool = False) -> UserRecord:
        """Create and persist a new user."""

    @abstractmethod
    def get_user_by_key_hash(self, api_key_hash: str) -> UserRecord | None:
        """Look up a user by SHA-256 API key hash."""

    @abstractmethod
    def get_user_by_id(self, user_id: str) -> UserRecord | None:
        """Look up a user by id."""

    @abstractmethod
    def disable_user(self, name: str) -> bool:
        """Disable a user by name so their API key is rejected; return True if updated."""

    @abstractmethod
    def consume_daily_quota(self, user_id: str, scope: str, limit: int) -> bool:
        """Atomically increment daily usage for (user_id, scope) if below ``limit``."""

    @abstractmethod
    def get_preferences(self, user_id: str) -> dict[str, Any]:
        """Return validated preferences for ``user_id`` merged with defaults."""

    @abstractmethod
    def set_preferences(self, user_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        """Validate and upsert preferences for ``user_id``."""

    @abstractmethod
    def add_history(self, record: HistoryRecord) -> HistoryRecord:
        """Save a research history row scoped to ``record.user_id``."""

    @abstractmethod
    def list_history(
        self, user_id: str, limit: int = 20, offset: int = 0
    ) -> tuple[list[HistoryRecord], int]:
        """Return paginated newest-first history rows and total count for ``user_id``."""

    @abstractmethod
    def delete_history(self, user_id: str, history_id: str) -> bool:
        """Delete ``history_id`` only if owned by ``user_id``."""

    @abstractmethod
    def find_relevant_history(
        self,
        user_id: str,
        *,
        query: str = "",
        company: str | None = None,
        ticker: str | None = None,
        limit: int = 3,
    ) -> list[HistoryRecord]:
        """Return up to ``limit`` recent runs for ``user_id`` matching company/ticker."""


def _require_user_id(user_id: str) -> str:
    if not user_id or not user_id.strip():
        raise ValueError("user_id is required for all repository operations")
    return user_id


def _as_iso(val: Any) -> str:
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def _as_json_list(val: Any) -> list[str]:
    if isinstance(val, list):
        return [str(x) for x in val]
    if isinstance(val, str):
        return [str(x) for x in json.loads(val)]
    return []


class PostgresRepository(Repository):
    """PostgreSQL implementation backed by a psycopg_pool.ConnectionPool."""

    def __init__(self, pool: Any) -> None:
        self.pool = pool

    def create_user(self, name: str, api_key_hash: str, disabled: bool = False) -> UserRecord:
        user_id = uuid.uuid4().hex[:12]
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO users (id, name, api_key_hash, created_at, disabled)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (user_id, name, api_key_hash, now_iso, disabled),
                )
            conn.commit()
        return UserRecord(
            id=user_id,
            name=name,
            api_key_hash=api_key_hash,
            created_at=now_iso,
            disabled=disabled,
        )

    def get_user_by_key_hash(self, api_key_hash: str) -> UserRecord | None:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, name, api_key_hash, created_at, disabled
                    FROM users WHERE api_key_hash = %s
                    """,
                    (api_key_hash,),
                )
                row = cur.fetchone()
        if row is None:
            return None
        return UserRecord(
            id=row[0],
            name=row[1],
            api_key_hash=row[2],
            created_at=_as_iso(row[3]),
            disabled=bool(row[4]),
        )

    def disable_user(self, name: str) -> bool:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET disabled = TRUE WHERE name = %s",
                    (name,),
                )
                updated = cur.rowcount > 0
            conn.commit()
        return updated

    def consume_daily_quota(self, user_id: str, scope: str, limit: int) -> bool:
        _require_user_id(user_id)
        if limit <= 0:
            return True
        today = datetime.now(timezone.utc).date().isoformat()
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO daily_usage (user_id, scope, usage_date, count)
                    VALUES (%s, %s, %s, 1)
                    ON CONFLICT (user_id, scope, usage_date)
                    DO UPDATE SET count = daily_usage.count + 1
                    WHERE daily_usage.count < %s
                    RETURNING count
                    """,
                    (user_id, scope, today, limit),
                )
                row = cur.fetchone()
            conn.commit()
        return row is not None

    def get_user_by_id(self, user_id: str) -> UserRecord | None:
        _require_user_id(user_id)
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, name, api_key_hash, created_at, disabled
                    FROM users WHERE id = %s
                    """,
                    (user_id,),
                )
                row = cur.fetchone()
        if row is None:
            return None
        return UserRecord(
            id=row[0],
            name=row[1],
            api_key_hash=row[2],
            created_at=_as_iso(row[3]),
            disabled=bool(row[4]),
        )

    def disable_user(self, name: str) -> bool:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET disabled = TRUE WHERE name = %s",
                    (name,),
                )
                updated = cur.rowcount > 0
            conn.commit()
        return updated

    def consume_daily_quota(self, user_id: str, scope: str, limit: int) -> bool:
        _require_user_id(user_id)
        if limit <= 0:
            return True
        today = datetime.now(timezone.utc).date().isoformat()
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO daily_usage (user_id, scope, usage_date, count)
                    VALUES (%s, %s, %s, 1)
                    ON CONFLICT (user_id, scope, usage_date)
                    DO UPDATE SET count = daily_usage.count + 1
                    WHERE daily_usage.count < %s
                    RETURNING count
                    """,
                    (user_id, scope, today, limit),
                )
                row = cur.fetchone()
            conn.commit()
        return row is not None

    def get_preferences(self, user_id: str) -> dict[str, Any]:
        _require_user_id(user_id)
        prefs = dict(DEFAULT_PREFERENCES)
        prefs["preferred_sources"] = []
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT key, value FROM user_preferences WHERE user_id = %s",
                    (user_id,),
                )
                for key, value in cur.fetchall():
                    if key in DEFAULT_PREFERENCES:
                        # psycopg 3 automatically decodes JSONB into Python types.
                        prefs[key] = value
        return prefs

    def set_preferences(self, user_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        _require_user_id(user_id)
        validated = validate_preferences_update(updates)
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                for key, value in validated.items():
                    cur.execute(
                        """
                        INSERT INTO user_preferences (user_id, key, value, updated_at)
                        VALUES (%s, %s, %s::jsonb, %s)
                        ON CONFLICT (user_id, key)
                        DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at
                        """,
                        (user_id, key, json.dumps(value), now_iso),
                    )
            conn.commit()
        return self.get_preferences(user_id)

    def add_history(self, record: HistoryRecord) -> HistoryRecord:
        _require_user_id(record.user_id)
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO research_history (
                        id, user_id, thread_id, query, company, ticker,
                        sources_used, report_summary, document_ids, created_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s::jsonb, %s)
                    """,
                    (
                        record.id,
                        record.user_id,
                        record.thread_id,
                        record.query,
                        record.company,
                        record.ticker,
                        json.dumps(record.sources_used),
                        record.report_summary[:1500],
                        json.dumps(record.document_ids),
                        record.created_at,
                    ),
                )
            conn.commit()
        return record

    def _row_to_history(self, row: Sequence[Any]) -> HistoryRecord:
        return HistoryRecord(
            id=row[0],
            user_id=row[1],
            thread_id=row[2],
            query=row[3],
            company=row[4],
            ticker=row[5],
            sources_used=_as_json_list(row[6]),
            report_summary=row[7],
            document_ids=_as_json_list(row[8]),
            created_at=_as_iso(row[9]),
        )

    def list_history(
        self, user_id: str, limit: int = 20, offset: int = 0
    ) -> tuple[list[HistoryRecord], int]:
        _require_user_id(user_id)
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM research_history WHERE user_id = %s",
                    (user_id,),
                )
                total = int(cur.fetchone()[0])
                cur.execute(
                    """
                    SELECT id, user_id, thread_id, query, company, ticker,
                           sources_used, report_summary, document_ids, created_at
                    FROM research_history
                    WHERE user_id = %s
                    ORDER BY created_at DESC
                    LIMIT %s OFFSET %s
                    """,
                    (user_id, limit, offset),
                )
                rows = [self._row_to_history(r) for r in cur.fetchall()]
        return rows, total

    def delete_history(self, user_id: str, history_id: str) -> bool:
        _require_user_id(user_id)
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM research_history WHERE id = %s AND user_id = %s",
                    (history_id, user_id),
                )
                deleted = cur.rowcount > 0
            conn.commit()
        return deleted

    def find_relevant_history(
        self,
        user_id: str,
        *,
        query: str = "",
        company: str | None = None,
        ticker: str | None = None,
        limit: int = 3,
    ) -> list[HistoryRecord]:
        _require_user_id(user_id)
        if limit <= 0:
            return []
        clean_company = (company or "").strip()
        if clean_company.lower() == "the uploaded document":
            clean_company = ""
        clean_ticker = (ticker or "").strip()

        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                if clean_company or clean_ticker:
                    clauses: list[str] = []
                    params: list[Any] = [user_id]
                    if clean_ticker:
                        clauses.append("LOWER(COALESCE(ticker, '')) = LOWER(%s)")
                        params.append(clean_ticker)
                    if clean_company:
                        clauses.append("LOWER(company) = LOWER(%s)")
                        params.append(clean_company)
                    params.append(limit)
                    cur.execute(
                        f"""
                        SELECT id, user_id, thread_id, query, company, ticker,
                               sources_used, report_summary, document_ids, created_at
                        FROM research_history
                        WHERE user_id = %s AND ({' OR '.join(clauses)})
                        ORDER BY created_at DESC
                        LIMIT %s
                        """,
                        tuple(params),
                    )
                    return [self._row_to_history(r) for r in cur.fetchall()]

                if not query.strip():
                    return []
                cur.execute(
                    """
                    SELECT id, user_id, thread_id, query, company, ticker,
                           sources_used, report_summary, document_ids, created_at
                    FROM research_history
                    WHERE user_id = %s
                    ORDER BY created_at DESC
                    LIMIT 50
                    """,
                    (user_id,),
                )
                candidates = [self._row_to_history(r) for r in cur.fetchall()]
        matched = [
            rec
            for rec in candidates
            if _query_matches_history(query, rec.company, rec.ticker)
        ]
        return matched[:limit]


_SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    api_key_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    disabled INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS user_preferences (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
);

CREATE TABLE IF NOT EXISTS research_history (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    thread_id TEXT NOT NULL,
    query TEXT NOT NULL,
    company TEXT NOT NULL,
    ticker TEXT,
    sources_used TEXT NOT NULL,
    report_summary TEXT NOT NULL,
    document_ids TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_usage (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    scope TEXT NOT NULL,
    usage_date TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, scope, usage_date)
);
"""


class SqliteRepository(Repository):
    """Offline SQLite repository implementing the exact same Repository contract."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self.db_path = db_path
        self._memory_conn: sqlite3.Connection | None = None
        if db_path == ":memory:":
            self._memory_conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._memory_conn.execute("PRAGMA foreign_keys = ON;")
        with self._connect() as conn:
            conn.executescript(_SQLITE_SCHEMA)
            conn.commit()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        if self._memory_conn is not None:
            yield self._memory_conn
            return
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        try:
            conn.execute("PRAGMA foreign_keys = ON;")
            yield conn
        finally:
            conn.close()

    def create_user(self, name: str, api_key_hash: str, disabled: bool = False) -> UserRecord:
        user_id = uuid.uuid4().hex[:12]
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO users (id, name, api_key_hash, created_at, disabled) VALUES (?, ?, ?, ?, ?)",
                (user_id, name, api_key_hash, now_iso, int(disabled)),
            )
            conn.commit()
        return UserRecord(user_id, name, api_key_hash, now_iso, disabled)

    def get_user_by_key_hash(self, api_key_hash: str) -> UserRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, name, api_key_hash, created_at, disabled FROM users WHERE api_key_hash = ?",
                (api_key_hash,),
            ).fetchone()
        if row is None:
            return None
        return UserRecord(row[0], row[1], row[2], row[3], bool(row[4]))

    def disable_user(self, name: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("UPDATE users SET disabled = 1 WHERE name = ?", (name,))
            conn.commit()
            return cur.rowcount > 0

    def consume_daily_quota(self, user_id: str, scope: str, limit: int) -> bool:
        _require_user_id(user_id)
        if limit <= 0:
            return True
        today = datetime.now(timezone.utc).date().isoformat()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT count FROM daily_usage WHERE user_id = ? AND scope = ? AND usage_date = ?",
                (user_id, scope, today),
            ).fetchone()
            current = int(row[0]) if row is not None else 0
            if current >= limit:
                return False
            conn.execute(
                """
                INSERT INTO daily_usage (user_id, scope, usage_date, count)
                VALUES (?, ?, ?, 1)
                ON CONFLICT (user_id, scope, usage_date)
                DO UPDATE SET count = daily_usage.count + 1
                """,
                (user_id, scope, today),
            )
            conn.commit()
        return True

    def get_user_by_id(self, user_id: str) -> UserRecord | None:
        _require_user_id(user_id)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, name, api_key_hash, created_at, disabled FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        if row is None:
            return None
        return UserRecord(row[0], row[1], row[2], row[3], bool(row[4]))

    def disable_user(self, name: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("UPDATE users SET disabled = 1 WHERE name = ?", (name,))
            conn.commit()
            return cur.rowcount > 0

    def consume_daily_quota(self, user_id: str, scope: str, limit: int) -> bool:
        _require_user_id(user_id)
        if limit <= 0:
            return True
        today = datetime.now(timezone.utc).date().isoformat()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT count FROM daily_usage WHERE user_id = ? AND scope = ? AND usage_date = ?",
                (user_id, scope, today),
            ).fetchone()
            current = int(row[0]) if row is not None else 0
            if current >= limit:
                return False
            conn.execute(
                """
                INSERT INTO daily_usage (user_id, scope, usage_date, count)
                VALUES (?, ?, ?, 1)
                ON CONFLICT (user_id, scope, usage_date)
                DO UPDATE SET count = daily_usage.count + 1
                """,
                (user_id, scope, today),
            )
            conn.commit()
        return True

    def get_preferences(self, user_id: str) -> dict[str, Any]:
        _require_user_id(user_id)
        prefs = dict(DEFAULT_PREFERENCES)
        prefs["preferred_sources"] = []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT key, value FROM user_preferences WHERE user_id = ?",
                (user_id,),
            ).fetchall()
        for key, raw_val in rows:
            if key in DEFAULT_PREFERENCES:
                prefs[key] = json.loads(raw_val)
        return prefs

    def set_preferences(self, user_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        _require_user_id(user_id)
        validated = validate_preferences_update(updates)
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            for key, value in validated.items():
                conn.execute(
                    """
                    INSERT INTO user_preferences (user_id, key, value, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT (user_id, key)
                    DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                    """,
                    (user_id, key, json.dumps(value), now_iso),
                )
            conn.commit()
        return self.get_preferences(user_id)

    def add_history(self, record: HistoryRecord) -> HistoryRecord:
        _require_user_id(record.user_id)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO research_history (
                    id, user_id, thread_id, query, company, ticker,
                    sources_used, report_summary, document_ids, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.user_id,
                    record.thread_id,
                    record.query,
                    record.company,
                    record.ticker,
                    json.dumps(record.sources_used),
                    record.report_summary[:1500],
                    json.dumps(record.document_ids),
                    record.created_at,
                ),
            )
            conn.commit()
        return record

    def _row_to_history(self, row: Sequence[Any]) -> HistoryRecord:
        return HistoryRecord(
            id=row[0],
            user_id=row[1],
            thread_id=row[2],
            query=row[3],
            company=row[4],
            ticker=row[5],
            sources_used=_as_json_list(row[6]),
            report_summary=row[7],
            document_ids=_as_json_list(row[8]),
            created_at=str(row[9]),
        )

    def list_history(
        self, user_id: str, limit: int = 20, offset: int = 0
    ) -> tuple[list[HistoryRecord], int]:
        _require_user_id(user_id)
        with self._connect() as conn:
            total = int(
                conn.execute(
                    "SELECT COUNT(*) FROM research_history WHERE user_id = ?",
                    (user_id,),
                ).fetchone()[0]
            )
            rows = conn.execute(
                """
                SELECT id, user_id, thread_id, query, company, ticker,
                       sources_used, report_summary, document_ids, created_at
                FROM research_history
                WHERE user_id = ?
                ORDER BY created_at DESC
                LIMIT ? OFFSET ?
                """,
                (user_id, limit, offset),
            ).fetchall()
        return [self._row_to_history(r) for r in rows], total

    def delete_history(self, user_id: str, history_id: str) -> bool:
        _require_user_id(user_id)
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM research_history WHERE id = ? AND user_id = ?",
                (history_id, user_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def find_relevant_history(
        self,
        user_id: str,
        *,
        query: str = "",
        company: str | None = None,
        ticker: str | None = None,
        limit: int = 3,
    ) -> list[HistoryRecord]:
        _require_user_id(user_id)
        if limit <= 0:
            return []
        clean_company = (company or "").strip()
        if clean_company.lower() == "the uploaded document":
            clean_company = ""
        clean_ticker = (ticker or "").strip()

        with self._connect() as conn:
            if clean_company or clean_ticker:
                clauses: list[str] = []
                params: list[Any] = [user_id]
                if clean_ticker:
                    clauses.append("LOWER(COALESCE(ticker, '')) = LOWER(?)")
                    params.append(clean_ticker)
                if clean_company:
                    clauses.append("LOWER(company) = LOWER(?)")
                    params.append(clean_company)
                params.append(limit)
                rows = conn.execute(
                    f"""
                    SELECT id, user_id, thread_id, query, company, ticker,
                           sources_used, report_summary, document_ids, created_at
                    FROM research_history
                    WHERE user_id = ? AND ({' OR '.join(clauses)})
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    tuple(params),
                ).fetchall()
                return [self._row_to_history(r) for r in rows]

            if not query.strip():
                return []
            rows = conn.execute(
                """
                SELECT id, user_id, thread_id, query, company, ticker,
                       sources_used, report_summary, document_ids, created_at
                FROM research_history
                WHERE user_id = ?
                ORDER BY created_at DESC
                LIMIT 50
                """,
                (user_id,),
            ).fetchall()
        candidates = [self._row_to_history(r) for r in rows]
        return [
            rec for rec in candidates if _query_matches_history(query, rec.company, rec.ticker)
        ][:limit]
