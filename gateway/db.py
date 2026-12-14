"""SQLite WAL storage layer for the Smart Workspace PC Gateway.

Strictly follows the locked table schemas in PROJECT_SPEC.md:
- telemetry
- events
- command_queue
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT_DIR / "gateway" / "data" / "iot_local.db"


def resolve_db_path(db_path: str | Path | None = None) -> Path:
    """Resolve a database path relative to the repository root when not absolute."""
    if db_path is None:
        return DEFAULT_DB_PATH
    path = Path(db_path)
    if not path.is_absolute():
        return ROOT_DIR / path
    return path


@contextmanager
def get_connection(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection configured for concurrent WAL access and close it safely."""
    resolved = resolve_db_path(db_path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(resolved), timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        with conn:
            yield conn
    finally:
        conn.close()


def init_db(db_path: str | Path | None = None) -> str:
    """Initialize SQLite WAL database and create the 3 locked tables if missing.

    Returns the active SQLite journal_mode (expected: 'wal').
    """
    with get_connection(db_path) as conn:
        journal_mode = conn.execute("PRAGMA journal_mode=WAL;").fetchone()[0]
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=5000;")

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS telemetry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_ms INTEGER,
                seq INTEGER,
                temperature REAL,
                humidity REAL,
                led_state INTEGER,
                ai_label TEXT,
                ai_confidence REAL,
                device_ip TEXT,
                e2e_latency_ms REAL
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_ms INTEGER,
                event_type TEXT,
                severity TEXT,
                temperature REAL,
                humidity REAL,
                ai_label TEXT,
                message TEXT
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS command_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_ms INTEGER,
                source TEXT,
                method TEXT,
                value INTEGER,
                status TEXT,
                rpc_req_id INTEGER,
                latency_ms REAL
            );
            """
        )

        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_telemetry_ts_ms ON telemetry (ts_ms DESC);"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_events_ts_ms ON events (ts_ms DESC);"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_command_queue_status ON command_queue (status, id ASC);"
        )

    return str(journal_mode).lower()


def insert_telemetry(
    db_path: str | Path | None,
    ts_ms: int,
    seq: int,
    temperature: float,
    humidity: float,
    led_state: int,
    ai_label: str,
    ai_confidence: float,
    device_ip: str,
    e2e_latency_ms: float | None = None,
) -> int:
    """Insert one telemetry record and return its autoincremented row ID."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO telemetry (
                ts_ms, seq, temperature, humidity, led_state,
                ai_label, ai_confidence, device_ip, e2e_latency_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                int(ts_ms),
                int(seq),
                float(temperature),
                float(humidity),
                int(led_state),
                str(ai_label),
                float(ai_confidence),
                str(device_ip),
                None if e2e_latency_ms is None else float(e2e_latency_ms),
            ),
        )
        return int(cur.lastrowid)


def insert_event(
    db_path: str | Path | None,
    ts_ms: int,
    event_type: str,
    severity: str,
    temperature: float,
    humidity: float,
    ai_label: str,
    message: str,
) -> int:
    """Insert one alert/anomaly event record and return its row ID."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO events (
                ts_ms, event_type, severity, temperature, humidity, ai_label, message
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                int(ts_ms),
                str(event_type),
                str(severity),
                float(temperature),
                float(humidity),
                str(ai_label),
                str(message),
            ),
        )
        return int(cur.lastrowid)


def enqueue_command(
    db_path: str | Path | None,
    ts_ms: int,
    source: str,
    method: str,
    value: int,
    status: str = "PENDING",
    rpc_req_id: int | None = None,
    latency_ms: float | None = None,
) -> int:
    """Insert a control command into command_queue and return its row ID."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO command_queue (
                ts_ms, source, method, value, status, rpc_req_id, latency_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                int(ts_ms),
                str(source),
                str(method),
                int(value),
                str(status),
                None if rpc_req_id is None else int(rpc_req_id),
                None if latency_ms is None else float(latency_ms),
            ),
        )
        return int(cur.lastrowid)


def fetch_pending_commands(
    db_path: str | Path | None, limit: int = 20
) -> list[dict[str, Any]]:
    """Fetch oldest PENDING commands from command_queue."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, ts_ms, source, method, value, status, rpc_req_id, latency_ms
            FROM command_queue
            WHERE status = 'PENDING'
            ORDER BY id ASC
            LIMIT ?;
            """,
            (int(limit),),
        ).fetchall()
        return [dict(row) for row in rows]


def mark_command_done(
    db_path: str | Path | None,
    command_id: int,
    latency_ms: float | None,
    status: str = "DONE",
) -> bool:
    """Update a command status (default: DONE) and record execution latency."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE command_queue
            SET status = ?, latency_ms = ?
            WHERE id = ?;
            """,
            (
                str(status),
                None if latency_ms is None else float(latency_ms),
                int(command_id),
            ),
        )
        return cur.rowcount > 0


def get_recent_telemetry(
    db_path: str | Path | None, limit: int = 100
) -> list[dict[str, Any]]:
    """Return the most recent telemetry rows (ordered newest first)."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, ts_ms, seq, temperature, humidity, led_state,
                   ai_label, ai_confidence, device_ip, e2e_latency_ms
            FROM telemetry
            ORDER BY id DESC
            LIMIT ?;
            """,
            (int(limit),),
        ).fetchall()
        return [dict(row) for row in rows]


def get_recent_events(
    db_path: str | Path | None,
    limit: int = 100,
    ai_label: str | None = None,
) -> list[dict[str, Any]]:
    """Return recent events, optionally filtered by ai_label ('Warning'/'Anomaly')."""
    with get_connection(db_path) as conn:
        if ai_label and ai_label != "All":
            rows = conn.execute(
                """
                SELECT id, ts_ms, event_type, severity, temperature,
                       humidity, ai_label, message
                FROM events
                WHERE ai_label = ?
                ORDER BY id DESC
                LIMIT ?;
                """,
                (str(ai_label), int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, ts_ms, event_type, severity, temperature,
                       humidity, ai_label, message
                FROM events
                ORDER BY id DESC
                LIMIT ?;
                """,
                (int(limit),),
            ).fetchall()
        return [dict(row) for row in rows]


def get_latest_telemetry(db_path: str | Path | None) -> dict[str, Any] | None:
    """Return the single most recent telemetry row, or None if table is empty."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, ts_ms, seq, temperature, humidity, led_state,
                   ai_label, ai_confidence, device_ip, e2e_latency_ms
            FROM telemetry
            ORDER BY id DESC
            LIMIT 1;
            """
        ).fetchone()
        return dict(row) if row is not None else None


def get_recent_commands(
    db_path: str | Path | None, limit: int = 5
) -> list[dict[str, Any]]:
    """Return the most recent rows from command_queue (ordered newest first)."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, ts_ms, source, method, value, status, rpc_req_id, latency_ms
            FROM command_queue
            ORDER BY id DESC
            LIMIT ?;
            """,
            (int(limit),),
        ).fetchall()
        return [dict(row) for row in rows]
