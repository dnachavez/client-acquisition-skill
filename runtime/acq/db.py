"""SQLite connection policy.

WAL lets readers work during a write, but SQLite still allows one writer. Every
write path therefore keeps its transaction short and performs no network I/O
inside it; the send path commits a claim first and talks to the adapter after.
"""

import sqlite3
from contextlib import contextmanager

BUSY_TIMEOUT_MS = 5000


def connect(db_path, readonly=False):
    path = str(db_path)
    if readonly:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=BUSY_TIMEOUT_MS / 1000)
    else:
        conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT_MS / 1000, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    if not readonly:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = FULL")
    return conn


@contextmanager
def transaction(conn):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except Exception:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def schema_version(conn):
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone()
    if row is None:
        return 0
    row = conn.execute("SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations").fetchone()
    return int(row["v"])


def one(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()


def rows(conn, sql, params=()):
    return conn.execute(sql, params).fetchall()
