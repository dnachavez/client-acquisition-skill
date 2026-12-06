"""Scheduled work without a daemon.

`jobs run` is the only executor: it claims due rows, runs one handler, and records
the outcome. The claim is a single UPDATE whose rowcount decides the winner, so
two concurrent invocations cannot both run the same job. A crash between claim
and completion leaves the row `running` until its lease expires; `jobs run`
reclaims expired leases, which is why every handler must tolerate running twice.
"""

import json
from datetime import datetime, timedelta, timezone

from . import audit, db, ids
from .errors import UsageError

LEASE_SECONDS = 300

_HANDLERS = {}


def handler(name):
    def register(fn):
        _HANDLERS[name] = fn
        return fn

    return register


def handlers():
    return dict(_HANDLERS)


def _now():
    return datetime.now(timezone.utc)


def _iso(moment):
    return moment.isoformat(timespec="seconds")


def enqueue(conn, job_type, due_at, payload=None, actor="cli"):
    if job_type not in _HANDLERS:
        raise UsageError(
            f"no handler for job type {job_type}",
            field="--type",
            hint=", ".join(sorted(_HANDLERS)) or "none registered",
        )
    job_id = ids.new_id("job")
    conn.execute(
        "INSERT INTO jobs (id, job_type, due_at, payload_json, attempts, status, created_at)"
        " VALUES (?, ?, ?, ?, 0, 'pending', ?)",
        (job_id, job_type, due_at, json.dumps(payload or {}, sort_keys=True), _iso(_now())),
    )
    audit.record(conn, "job.enqueue", "job", job_id, {"job_type": job_type, "due_at": due_at}, actor=actor)
    return job_id


def cancel(conn, job_type, match, reason=None, actor="cli"):
    cancelled = []
    rows = conn.execute(
        "SELECT id, payload_json FROM jobs WHERE job_type = ? AND status = 'pending'", (job_type,)
    ).fetchall()
    for row in rows:
        payload = json.loads(row["payload_json"] or "{}")
        if any(payload.get(key) != value for key, value in match.items()):
            continue
        conn.execute("UPDATE jobs SET status = 'cancelled' WHERE id = ?", (row["id"],))
        audit.record(conn, "job.cancel", "job", row["id"], {"reason": reason}, actor=actor)
        cancelled.append(row["id"])
    return cancelled


def due(conn, limit=100):
    now = _iso(_now())
    rows = conn.execute(
        "SELECT id, job_type, due_at, payload_json, attempts, status, lease_until"
        " FROM jobs WHERE status = 'pending' AND due_at <= ? ORDER BY due_at LIMIT ?",
        (now, limit),
    ).fetchall()
    stalled = conn.execute(
        "SELECT id, job_type, due_at, attempts, lease_until FROM jobs"
        " WHERE status = 'running' AND lease_until IS NOT NULL AND lease_until <= ?"
        " ORDER BY lease_until LIMIT ?",
        (now, limit),
    ).fetchall()
    return {
        "due": [{**dict(row), "payload": json.loads(row["payload_json"] or "{}")} for row in rows],
        "stalled": [dict(row) for row in stalled],
    }


def run(conn, limit=10, job_type=None, dry_run=False, config=None, actor="cli"):
    now = _iso(_now())
    claimable = (
        "(status = 'pending' AND due_at <= ?)"
        " OR (status = 'running' AND lease_until IS NOT NULL AND lease_until <= ?)"
    )
    sql = f"SELECT id FROM jobs WHERE {claimable}"
    params = [now, now]
    if job_type:
        sql += " AND job_type = ?"
        params.append(job_type)
    sql += " ORDER BY due_at LIMIT ?"
    params.append(limit)
    candidates = [row["id"] for row in conn.execute(sql, params).fetchall()]
    if dry_run:
        return {"ok": True, "dry_run": True, "would_run": candidates}

    ran = []
    for job_id in candidates:
        lease = _iso(_now() + timedelta(seconds=LEASE_SECONDS))
        with db.transaction(conn):
            claimed = (
                conn.execute(
                    f"UPDATE jobs SET status = 'running', lease_until = ?,"
                    f" attempts = attempts + 1 WHERE id = ? AND ({claimable})",
                    (lease, job_id, now, now),
                ).rowcount
                == 1
            )
        if not claimed:
            continue

        job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        payload = json.loads(job["payload_json"] or "{}")
        try:
            fn = _HANDLERS.get(job["job_type"])
            if fn is None:
                raise UsageError(f"no handler for job type {job['job_type']}")
            with db.transaction(conn):
                outcome = fn(conn, {**dict(job), "payload": payload}, config or {}) or {}
        except Exception as exc:  # a handler fault is the job's outcome, not the runner's
            outcome = {"status": "failed", "error": str(exc)}

        with db.transaction(conn):
            if outcome.get("status") == "pending":
                conn.execute(
                    "UPDATE jobs SET status = 'pending', due_at = ?, lease_until = NULL,"
                    " last_error = ? WHERE id = ?",
                    (outcome.get("due_at") or now, outcome.get("error"), job_id),
                )
            else:
                status = outcome.get("status")
                if status not in ("done", "failed", "cancelled"):
                    status = "done"
                conn.execute(
                    "UPDATE jobs SET status = ?, lease_until = NULL, last_error = ? WHERE id = ?",
                    (status, outcome.get("error"), job_id),
                )
        ran.append(
            {
                "id": job_id,
                "job_type": job["job_type"],
                "status": outcome.get("status", "done"),
                "attempts": job["attempts"],
                "note": outcome.get("note"),
                "error": outcome.get("error"),
            }
        )
    return {"ok": True, "ran": ran}
