"""
MargDarshak - Edge Storage SQLite Migrations

Defines and applies the local SQLite schema for the durable event outbox queue.
"""

from __future__ import annotations

import sqlite3

OUTBOX_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS events_outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    event_type TEXT NOT NULL,
    payload TEXT NOT NULL,
    state TEXT NOT NULL CHECK (
        state IN ('pending', 'in_flight', 'acknowledged', 'retry', 'dead_letter')
    ),
    retry_count INTEGER NOT NULL DEFAULT 0,
    next_retry_at TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    acknowledged_at TEXT
);
"""

OUTBOX_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_events_outbox_state_retry
ON events_outbox (state, next_retry_at, created_at);
"""


def apply_migrations(conn: sqlite3.Connection) -> None:
    """
    Initialize the SQLite outbox schema and configure durability pragmas.

    Args:
        conn: Active SQLite database connection.
    """
    # Enable Write-Ahead Logging for crash resilience and better concurrency
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")

    with conn:
        conn.execute(OUTBOX_TABLE_SQL)
        conn.execute(OUTBOX_INDEX_SQL)
