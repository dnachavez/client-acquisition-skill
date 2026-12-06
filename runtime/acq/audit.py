"""Append-only audit trail for every externally visible state change."""

import json
from datetime import datetime, timezone

from . import ids


def record(conn, action, entity_type, entity_id, detail=None, actor="cli"):
    conn.execute(
        "INSERT INTO audit_log (id, actor, action, entity_type, entity_id, detail_json, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            ids.new_id("aud"),
            actor,
            action,
            entity_type,
            entity_id,
            json.dumps(detail or {}, sort_keys=True, default=str),
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
        ),
    )


def tail(conn, limit=50):
    rows = conn.execute(
        "SELECT id, actor, action, entity_type, entity_id, detail_json, created_at "
        "FROM audit_log ORDER BY created_at DESC, id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [
        {
            "id": row["id"],
            "actor": row["actor"],
            "action": row["action"],
            "entity_type": row["entity_type"],
            "entity_id": row["entity_id"],
            "detail": json.loads(row["detail_json"]),
            "created_at": row["created_at"],
        }
        for row in rows
    ]
