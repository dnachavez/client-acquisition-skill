"""Versioned schema migrations from sql/*.sql shipped inside the package."""

import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from . import db
from .errors import AcqError


def migrations_dir():
    # Package data, not a repository directory: an installed wheel has no repo
    # root, and a schema-0 database that reports ok is worse than a hard error.
    return Path(__file__).resolve().parent / "sql"


def discovered(directory=None):
    directory = Path(directory) if directory else migrations_dir()
    if not directory.is_dir():
        raise AcqError(
            f"migration files are missing at {directory}",
            hint="the package is incomplete; reinstall the bundle from a clean checkout",
        )
    found = []
    for path in sorted(directory.glob("*.sql")):
        try:
            version = int(path.name.split("_", 1)[0])
        except ValueError:
            continue
        found.append((version, path))
    return found


def snapshot(db_path, backup_dir, prefix="pre-migration"):
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = backup_dir / f"{prefix}-{stamp}.db"
    src = db.connect(db_path)
    try:
        dst = sqlite3.connect(str(target))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    return target


def pending(conn):
    has_table = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone()
    applied = set()
    if has_table:
        applied = {
            int(row["version"])
            for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
        }
    return [(version, path) for version, path in discovered() if version not in applied]


def _statements(sql):
    """Split a migration file on statement terminators.

    sqlite3.executescript() commits any open transaction before it runs, which
    would defeat the per-file rollback; so statements run one at a time inside
    the transaction this function's caller opened.
    """
    buffer = []
    for line in sql.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        buffer.append(line)
        if stripped.endswith(";"):
            yield "\n".join(buffer)
            buffer = []
    if "".join(buffer).strip():
        yield "\n".join(buffer)


def apply_pending(conn, db_path=None, backup_dir=None):
    """Apply each migration in its own transaction.

    A failure rolls back only that file, so the database stays on the last
    version that fully applied.
    """
    applied = []
    todo = pending(conn)
    if todo and db_path is not None and backup_dir is not None:
        snapshot(db_path, backup_dir)
    for version, path in todo:
        sql = path.read_text(encoding="utf-8")
        conn.execute("BEGIN")
        try:
            for statement in _statements(sql):
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (version, datetime.now(timezone.utc).isoformat(timespec="seconds")),
            )
            conn.execute("COMMIT")
        except Exception as exc:
            conn.execute("ROLLBACK")
            raise AcqError(
                f"migration {path.name} failed: {exc}",
                hint="fix the migration; the database is unchanged at the previous version",
                next_command="acq migrate",
            ) from exc
        applied.append(version)
    return applied


def check_backup(path):
    import hashlib

    path = Path(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    sidecar = path.with_suffix(path.suffix + ".sha256")
    if sidecar.exists():
        expected = sidecar.read_text(encoding="utf-8").split()[0]
        if expected != digest:
            raise AcqError(
                "backup checksum mismatch",
                field="--from",
                hint="the backup file changed after it was written",
            )
    return digest


def copy_backup(path, target):
    path = Path(path)
    if not path.exists():
        raise AcqError("backup file not found", field="--from", hint="pass an existing .db backup")
    conn = db.connect(path, readonly=True)
    try:
        conn.execute("SELECT 1 FROM schema_migrations LIMIT 1").fetchone()
    except Exception as exc:
        raise AcqError(f"backup is not a valid workspace database: {exc}", field="--from") from exc
    finally:
        conn.close()
    for suffix in ("-wal", "-shm"):
        stale = Path(str(target) + suffix)
        if stale.exists():
            stale.unlink()
    shutil.copy2(path, target)


def ensure_schema(conn):
    from . import db as dbmod

    if dbmod.schema_version(conn) == 0:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
        ).fetchone()
        if row is None:
            raise AcqError(
                "workspace is not initialised",
                hint="run the init command",
                next_command="acq init",
            )
