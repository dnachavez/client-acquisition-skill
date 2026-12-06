"""Suppression list: the single source of truth for do-not-contact."""

import re
from datetime import datetime, timezone

from . import ids


def normalize_email(value):
    if not value:
        return None
    return value.strip().lower()


def normalize_phone(value):
    if not value:
        return None
    digits = re.sub(r"\D+", "", value)
    return digits or None


def destination_for(value, scope="email"):
    if scope in ("email", "all"):
        return normalize_email(value)
    return normalize_phone(value)


def is_suppressed(conn, email=None, phone=None):
    """True when any matching destination is suppressed.

    Called inside the send claim transaction, after the claim is opened but
    before it commits, so a suppression written by another process is visible
    to the linearisation point.
    """
    checks = []
    if email:
        checks.append(normalize_email(email))
    if phone:
        checks.append(normalize_phone(phone))
    for destination in [value for value in checks if value]:
        row = conn.execute(
            "SELECT id, reason, scope FROM suppressions WHERE destination = ?", (destination,)
        ).fetchone()
        if row:
            return {"suppressed": True, "reason": row["reason"], "scope": row["scope"]}
    return {"suppressed": False}


def add(conn, destination, scope="email", reason="manual", source="cli", actor="cli"):
    from . import audit

    normalized = destination_for(destination, scope) or destination.strip().lower()
    existing = conn.execute(
        "SELECT id FROM suppressions WHERE destination = ? AND scope = ?", (normalized, scope)
    ).fetchone()
    if existing:
        return {"id": existing["id"], "created": False, "destination": normalized}
    row_id = ids.new_id("sup")
    conn.execute(
        "INSERT INTO suppressions (id, destination, scope, reason, source, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            row_id,
            normalized,
            scope,
            reason,
            source,
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
        ),
    )
    audit.record(
        conn,
        "suppression.add",
        "suppression",
        row_id,
        {"destination": normalized, "scope": scope, "reason": reason},
        actor=actor,
    )
    return {"id": row_id, "created": True, "destination": normalized}
