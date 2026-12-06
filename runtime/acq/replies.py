"""Reply classification.

A classification is a judgment, so it is stored with who and when, and the stage
moves only along transitions the state machine already allows. Machine mail
(RFC 3834 auto-replies, delivery reports) cannot be classified as a human
response, and a human message cannot be classified as machine mail.
"""

from . import audit, models, state_machine, suppressions
from .errors import NotFound, PreconditionDenied, UsageError

CLASSIFICATIONS = (
    "POSITIVE_INTEREST",
    "QUESTION",
    "REFERRAL",
    "NOT_NOW",
    "NOT_INTERESTED",
    "OPT_OUT",
    "BOUNCE",
    "AUTO_REPLY",
    "UNKNOWN",
)

HUMAN = {
    "POSITIVE_INTEREST",
    "QUESTION",
    "REFERRAL",
    "NOT_NOW",
    "NOT_INTERESTED",
    "OPT_OUT",
}

STAGE_FOR = {
    "POSITIVE_INTEREST": "INTERESTED",
    "QUESTION": "NEEDS_FOLLOWUP",
    "NOT_NOW": "NEEDS_FOLLOWUP",
    "NOT_INTERESTED": "NOT_INTERESTED",
    "OPT_OUT": "OPTED_OUT",
    "BOUNCE": "BOUNCED",
}

PATHS = {
    "INTERESTED": ("REPLIED", "INTERESTED"),
    "NEEDS_FOLLOWUP": ("REPLIED", "NEEDS_FOLLOWUP"),
    "NOT_INTERESTED": ("REPLIED", "NOT_INTERESTED"),
    "OPTED_OUT": ("REPLIED", "OPTED_OUT"),
    "BOUNCED": ("BOUNCED",),
}


def fetch_reply(conn, reply_id):
    row = conn.execute("SELECT * FROM replies WHERE id = ?", (reply_id,)).fetchone()
    if row is None:
        raise NotFound(
            f"reply not found: {reply_id}",
            field="--reply",
            next_command="acq replies list",
        )
    return row


def _advance_to(conn, opportunity_id, target, reason, actor):
    reached = None
    for step in PATHS.get(target, (target,)):
        reached = state_machine.advance_if_ahead(
            conn, opportunity_id, step, reason=reason, actor=actor
        )
    return reached


def classify(
    conn,
    reply_id,
    classification,
    note=None,
    confidence=None,
    reclassify=False,
    actor="cli",
):
    reply = fetch_reply(conn, reply_id)
    if classification not in CLASSIFICATIONS:
        raise UsageError(
            "unknown classification",
            field="--class",
            hint=", ".join(CLASSIFICATIONS),
        )
    if reply["auto_submitted"] and classification in HUMAN:
        raise PreconditionDenied(
            "this message declares itself automatic (Auto-Submitted); it is not a reply from a person",
            field="--class",
            hint="classify it AUTO_REPLY, or find the human message in the thread",
            detail={"auto_submitted": True},
        )
    if classification == "AUTO_REPLY" and not reply["auto_submitted"]:
        raise PreconditionDenied(
            "this message carries no Auto-Submitted header, so AUTO_REPLY is unsupported",
            field="--class",
            hint="a human message is classified by what it asks, not by how it looks",
        )
    if reply["delivery_status"] and classification in HUMAN:
        raise PreconditionDenied(
            f"this message is a delivery report ({reply['delivery_status']}), not a human reply",
            field="--class",
            hint="classify it BOUNCE when the failure is permanent",
        )
    if classification == "BOUNCE" and reply["delivery_status"] != "failed":
        raise PreconditionDenied(
            "this message is not a permanent delivery failure",
            field="--class",
            hint="a 4.x delay notice is not a bounce; leave it unclassified or UNKNOWN",
        )
    if reply["classification"] and not reclassify:
        raise PreconditionDenied(
            f"reply is already classified as {reply['classification']}",
            field="--reclassify",
            hint="pass --reclassify to replace the classification deliberately",
        )
    if confidence is not None and not 0.0 <= float(confidence) <= 1.0:
        raise UsageError("confidence must be between 0 and 1", field="--confidence")

    conn.execute(
        "UPDATE replies SET classification = ?, confidence = ?, reviewed_at = ? WHERE id = ?",
        (classification, confidence, models.now_iso(), reply_id),
    )
    audit.record(
        conn,
        "reply.classify",
        "reply",
        reply_id,
        {
            "classification": classification,
            "previous": reply["classification"],
            "confidence": confidence,
            "note": note,
        },
        actor=actor,
    )

    suppressed = None
    if classification in ("OPT_OUT", "BOUNCE") and reply["message_id"]:
        contact = conn.execute(
            "SELECT c.* FROM contacts c JOIN messages m ON m.contact_id = c.id WHERE m.id = ?",
            (reply["message_id"],),
        ).fetchone()
        if contact is not None and contact["email"]:
            suppressed = suppressions.add(
                conn,
                contact["email"],
                scope="email",
                reason="opt-out reply" if classification == "OPT_OUT" else "hard bounce",
                source="inbox",
                actor=actor,
            )

    stage = None
    target = STAGE_FOR.get(classification)
    if target:
        stage = _advance_to(
            conn,
            reply["opportunity_id"],
            target,
            f"reply classified {classification}",
            actor,
        )
    return {
        "reply_id": reply_id,
        "classification": classification,
        "stage": stage,
        "suppression": suppressed,
    }


def listing(
    conn,
    campaign_id=None,
    opportunity_id=None,
    classification=None,
    unclassified=False,
    include_unmatched=False,
    limit=50,
):
    sql = (
        "SELECT r.id, r.opportunity_id, r.message_id, r.classification, r.confidence,"
        " r.auto_submitted, r.delivery_status, r.reviewed_at, r.created_at,"
        " i.from_email, i.subject, i.received_at, o.stage, o.campaign_id,"
        " b.canonical_name AS business_name"
        " FROM replies r JOIN opportunities o ON o.id = r.opportunity_id"
        " JOIN businesses b ON b.id = o.business_id"
        " LEFT JOIN inbox_messages i ON i.reply_id = r.id WHERE 1 = 1"
    )
    params = []
    if campaign_id:
        sql += " AND o.campaign_id = ?"
        params.append(campaign_id)
    if opportunity_id:
        sql += " AND r.opportunity_id = ?"
        params.append(opportunity_id)
    if classification:
        sql += " AND r.classification = ?"
        params.append(classification)
    if unclassified:
        sql += " AND r.classification IS NULL"
    sql += " ORDER BY COALESCE(i.received_at, r.created_at) DESC LIMIT ?"
    params.append(limit)
    rows = [dict(row) for row in conn.execute(sql, params).fetchall()]

    unmatched = []
    if include_unmatched:
        unmatched = [
            dict(row)
            for row in conn.execute(
                "SELECT id, from_email, subject, received_at, unmatched_reason"
                " FROM inbox_messages WHERE reply_id IS NULL"
                " ORDER BY received_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        ]
    return {"replies": rows, "unmatched": unmatched}
