"""Opportunity stages and the transitions the runtime allows."""

from datetime import datetime, timezone

from . import ids
from .errors import Conflict, PreconditionDenied

STAGES = [
    "DISCOVERED",
    "RESEARCHED",
    "CONTACTABLE",
    "DRAFT_READY",
    "APPROVED_TO_SEND",
    "CONTACTED",
    "NO_RESPONSE",
    "BOUNCED",
    "OPTED_OUT",
    "REPLIED",
    "NOT_INTERESTED",
    "NEEDS_FOLLOWUP",
    "INTERESTED",
    "QUALIFIED",
    "MEETING_BOOKED",
    "PROPOSAL_DRAFT",
    "PROPOSAL_SENT",
    "LOST",
    "WON",
]

ALLOWED = {
    "DISCOVERED": {"RESEARCHED", "CONTACTABLE"},
    "RESEARCHED": {"CONTACTABLE", "RESEARCHED"},
    "CONTACTABLE": {"DRAFT_READY", "RESEARCHED"},
    "DRAFT_READY": {"APPROVED_TO_SEND", "DRAFT_READY"},
    "APPROVED_TO_SEND": {"CONTACTED", "DRAFT_READY", "QUEUED"},
    "CONTACTED": {"NO_RESPONSE", "BOUNCED", "OPTED_OUT", "REPLIED"},
    "NO_RESPONSE": {"REPLIED", "OPTED_OUT", "LOST"},
    "REPLIED": {"NOT_INTERESTED", "NEEDS_FOLLOWUP", "INTERESTED", "OPTED_OUT"},
    "NEEDS_FOLLOWUP": {"REPLIED", "NO_RESPONSE", "OPTED_OUT"},
    "INTERESTED": {"QUALIFIED", "NOT_INTERESTED", "OPTED_OUT"},
    "QUALIFIED": {"MEETING_BOOKED", "LOST", "OPTED_OUT"},
    "MEETING_BOOKED": {"PROPOSAL_DRAFT", "LOST"},
    "PROPOSAL_DRAFT": {"PROPOSAL_SENT", "LOST"},
    "PROPOSAL_SENT": {"WON", "LOST", "PROPOSAL_DRAFT"},
    "BOUNCED": set(),
    "OPTED_OUT": set(),
    "NOT_INTERESTED": set(),
    "WON": set(),
    "LOST": set(),
}

# Moves that record a judgment rather than an objective event need evidence.
JUDGMENT_TRANSITIONS = {
    ("INTERESTED", "QUALIFIED"),
    ("QUALIFIED", "MEETING_BOOKED"),
    ("PROPOSAL_SENT", "WON"),
    ("PROPOSAL_SENT", "LOST"),
}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def transition(conn, opportunity_id, to_stage, reason=None, evidence_ids=None, actor="cli"):
    from . import audit

    row = conn.execute("SELECT * FROM opportunities WHERE id = ?", (opportunity_id,)).fetchone()
    if row is None:
        from .errors import NotFound

        raise NotFound("opportunity not found", field="--opportunity", next_command="acq leads list")
    if to_stage not in STAGES:
        raise PreconditionDenied(
            f"unknown stage {to_stage}", field="--stage", hint=", ".join(STAGES)
        )
    if row["stage"] == to_stage:
        return row["stage"]
    if to_stage not in ALLOWED.get(row["stage"], set()):
        raise Conflict(
            f"illegal transition {row['stage']} -> {to_stage}",
            field="--stage",
            hint=f"allowed from {row['stage']}: {sorted(ALLOWED.get(row['stage'], set())) or 'none'}",
            detail={"from": row["stage"], "to": to_stage},
        )
    if (row["stage"], to_stage) in JUDGMENT_TRANSITIONS and not evidence_ids:
        raise PreconditionDenied(
            "this transition records a judgment and needs evidence ids",
            field="--evidence",
            hint="pass one or more evidence ids from acq leads list --json",
        )
    conn.execute(
        "UPDATE opportunities SET stage = ?, stage_reason = ?, updated_at = ? WHERE id = ?",
        (to_stage, reason, _now(), opportunity_id),
    )
    audit.record(
        conn,
        "opportunity.transition",
        "opportunity",
        opportunity_id,
        {"from": row["stage"], "to": to_stage, "reason": reason, "evidence": evidence_ids or []},
        actor=actor,
    )
    return to_stage


def advance_if_ahead(conn, opportunity_id, to_stage, reason=None, actor="cli"):
    """Move forward when the current stage allows it; stay put otherwise."""
    row = conn.execute("SELECT stage FROM opportunities WHERE id = ?", (opportunity_id,)).fetchone()
    if row is None or row["stage"] == to_stage:
        return row["stage"] if row else None
    if to_stage in ALLOWED.get(row["stage"], set()):
        return transition(conn, opportunity_id, to_stage, reason=reason, actor=actor)
    return row["stage"]
