"""Follow-up schedule and the reminder job paired with each follow-up.

A follow-up row is the intent; the job is the reminder. Both are cancelled as
soon as a human reply arrives, so nothing nags about a thread that is alive.
"""

from datetime import datetime, timedelta, timezone

from . import audit, ids, jobs, state_machine, suppressions
from .errors import NotFound, PreconditionDenied, UsageError

OPEN_STAGES = ("CONTACTED", "NO_RESPONSE", "NEEDS_FOLLOWUP")


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse(value, field="--due-at"):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise UsageError(
            "due date must be ISO 8601",
            field=field,
            hint="e.g. 2026-01-15T09:00:00+08:00",
        ) from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _latest_accepted(conn, opportunity_id):
    return conn.execute(
        "SELECT * FROM messages WHERE opportunity_id = ? AND direction = 'outbound'"
        " AND status = 'ACCEPTED' ORDER BY created_at DESC LIMIT 1",
        (opportunity_id,),
    ).fetchone()


def _as_dict(row):
    return dict(row) if row is not None else None


def create(conn, opportunity_id, draft_id=None, delay_hours=None, due_at=None, config=None, actor="cli"):
    config = config or {}
    opportunity = conn.execute(
        "SELECT * FROM opportunities WHERE id = ?", (opportunity_id,)
    ).fetchone()
    if opportunity is None:
        raise NotFound(
            f"opportunity not found: {opportunity_id}",
            field="--opportunity",
            next_command="acq leads list --campaign <id>",
        )
    if opportunity["stage"] not in OPEN_STAGES:
        raise PreconditionDenied(
            f"a follow-up needs an unanswered first contact; this opportunity is {opportunity['stage']}",
            field="--opportunity",
            hint="a reply or a closed stage is never followed up automatically",
        )

    last = _latest_accepted(conn, opportunity_id)
    if last is None:
        raise PreconditionDenied(
            "there is no accepted outbound message to follow up on",
            field="--opportunity",
            hint="send the first message before scheduling a follow-up",
            next_command="acq outreach send --draft <id>",
        )
    answered = conn.execute(
        "SELECT COUNT(*) AS n FROM replies WHERE opportunity_id = ? AND auto_submitted = 0"
        " AND delivery_status IS NULL",
        (opportunity_id,),
    ).fetchone()["n"]
    if answered:
        raise PreconditionDenied(
            "a human reply is already recorded for this opportunity",
            field="--opportunity",
            hint="classify the reply instead of scheduling a follow-up",
            next_command=f"acq replies list --opportunity {opportunity_id}",
        )

    recipient = conn.execute("SELECT * FROM contacts WHERE id = ?", (last["contact_id"],)).fetchone()
    if recipient is not None:
        suppression = suppressions.is_suppressed(conn, recipient["email"], recipient["phone"])
        if suppression["suppressed"]:
            raise PreconditionDenied(
                "the recipient is on the suppression list",
                field="--opportunity",
                detail={"reason": suppression.get("reason"), "scope": suppression.get("scope")},
            )

    if draft_id:
        draft = conn.execute("SELECT * FROM message_drafts WHERE id = ?", (draft_id,)).fetchone()
        if draft is None:
            raise NotFound(f"draft not found: {draft_id}", field="--draft")
        if draft["opportunity_id"] != opportunity_id:
            raise PreconditionDenied(
                "draft belongs to another opportunity", field="--draft"
            )

    scheduled = conn.execute(
        "SELECT COUNT(*) AS n FROM followups WHERE opportunity_id = ? AND status != 'cancelled'",
        (opportunity_id,),
    ).fetchone()["n"]
    limit = int(config.get("max_followups", 2))
    if scheduled >= limit:
        raise PreconditionDenied(
            f"this opportunity already has {scheduled} follow-up(s); max_followups is {limit}",
            field="--opportunity",
            hint="raise max_followups in config.json when a human decides the thread deserves more",
        )
    sequence = scheduled + 1

    if due_at:
        due = _parse(due_at)
    else:
        hours = float(delay_hours if delay_hours is not None else config.get("followup_delay_hours", 72))
        base = max(datetime.now(timezone.utc), _parse(last["created_at"]))
        due = base + timedelta(hours=hours)
    due_value = due.isoformat(timespec="seconds")

    followup_id = ids.new_id("fup")
    conn.execute(
        "INSERT INTO followups (id, opportunity_id, draft_id, due_at, sequence_index, status,"
        " created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?)",
        (followup_id, opportunity_id, draft_id, due_value, sequence, now_iso()),
    )
    jobs.enqueue(
        conn,
        "followup.remind",
        due_value,
        {"followup_id": followup_id, "opportunity_id": opportunity_id},
        actor=actor,
    )
    audit.record(
        conn,
        "followup.create",
        "followup",
        followup_id,
        {"sequence_index": sequence, "due_at": due_value, "draft_id": draft_id},
        actor=actor,
    )
    return _as_dict(
        conn.execute("SELECT * FROM followups WHERE id = ?", (followup_id,)).fetchone()
    )


def due(conn, campaign_id=None, include_future=False, limit=50):
    sql = (
        "SELECT f.id, f.opportunity_id, f.draft_id, f.due_at, f.sequence_index, f.status,"
        " o.stage, o.campaign_id, b.canonical_name AS business_name, c.email AS contact_email"
        " FROM followups f JOIN opportunities o ON o.id = f.opportunity_id"
        " JOIN businesses b ON b.id = o.business_id"
        " LEFT JOIN contacts c ON c.id = (SELECT m.contact_id FROM messages m"
        "   WHERE m.opportunity_id = f.opportunity_id ORDER BY m.created_at DESC LIMIT 1)"
        " WHERE f.status IN ('pending', 'ready')"
    )
    params = []
    if not include_future:
        sql += " AND f.due_at <= ?"
        params.append(now_iso())
    if campaign_id:
        sql += " AND o.campaign_id = ?"
        params.append(campaign_id)
    sql += " ORDER BY f.due_at LIMIT ?"
    params.append(limit)
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def cancel_for_opportunity(conn, opportunity_id, reason, actor="cli"):
    rows = conn.execute(
        "SELECT id FROM followups WHERE opportunity_id = ? AND status IN ('pending', 'ready')",
        (opportunity_id,),
    ).fetchall()
    cancelled = []
    for row in rows:
        conn.execute("UPDATE followups SET status = 'cancelled' WHERE id = ?", (row["id"],))
        jobs.cancel(
            conn,
            "followup.remind",
            {"followup_id": row["id"]},
            reason=reason,
            actor=actor,
        )
        audit.record(conn, "followup.cancel", "followup", row["id"], {"reason": reason}, actor=actor)
        cancelled.append(row["id"])
    return cancelled


@jobs.handler("followup.remind")
def remind(conn, job, config):
    followup_id = job["payload"].get("followup_id")
    followup = conn.execute("SELECT * FROM followups WHERE id = ?", (followup_id,)).fetchone()
    if followup is None:
        return {"status": "done", "note": "follow-up record no longer exists"}
    if followup["status"] != "pending":
        return {"status": "done", "note": f"follow-up is {followup['status']}"}

    opportunity = conn.execute(
        "SELECT * FROM opportunities WHERE id = ?", (followup["opportunity_id"],)
    ).fetchone()
    if opportunity is None or opportunity["stage"] not in OPEN_STAGES:
        conn.execute(
            "UPDATE followups SET status = 'cancelled' WHERE id = ?", (followup_id,)
        )
        audit.record(
            conn,
            "followup.cancel",
            "followup",
            followup_id,
            {"reason": "opportunity left the follow-up window"},
            actor="job",
        )
        stage = opportunity["stage"] if opportunity is not None else "missing"
        return {"status": "done", "note": f"cancelled; opportunity is {stage}"}

    if followup["due_at"] > now_iso():
        return {
            "status": "pending",
            "due_at": followup["due_at"],
            "note": "job fired before the follow-up is due",
        }

    conn.execute("UPDATE followups SET status = 'ready' WHERE id = ?", (followup_id,))
    audit.record(
        conn,
        "followup.ready",
        "followup",
        followup_id,
        {"sequence_index": followup["sequence_index"]},
        actor="job",
    )
    return {"status": "done", "note": "follow-up is ready to draft"}
