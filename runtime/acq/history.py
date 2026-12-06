"""Import of a sent folder into the pipeline.

These messages were sent by a mail client, not by this runtime, so they carry no
approval. The send-path invariant is unchanged: nothing here can be sent again.
The rows exist so replies thread against real provider ids and so the pipeline
knows these prospects were already contacted.
"""

from pathlib import Path

from . import audit, ids, inbox, models, state_machine

CONTACT_CHAIN = ("CONTACTABLE", "DRAFT_READY", "APPROVED_TO_SEND", "CONTACTED")


def _advance(conn, opportunity_id, actor):
    for step in CONTACT_CHAIN:
        state_machine.advance_if_ahead(
            conn,
            opportunity_id,
            step,
            reason="imported sent history",
            actor=actor,
        )


def import_sent(conn, mbox_path, campaign, limit=None, actor="cli"):
    described_all = inbox.read_mbox(mbox_path)
    summary = {
        "ok": True,
        "mailbox": str(Path(mbox_path).resolve()),
        "campaign_id": campaign["id"],
        "scanned": 0,
        "imported": 0,
        "duplicates": 0,
        "skipped": [],
    }

    for described in described_all:
        summary["scanned"] += 1
        if limit is not None and summary["imported"] >= int(limit):
            break

        contact = None
        for address in described["to_emails"]:
            contact = conn.execute(
                "SELECT * FROM contacts WHERE normalized_email = ?", (address,)
            ).fetchone()
            if contact is not None:
                break
        if contact is None:
            summary["skipped"].append(
                {
                    "message_key": described["message_key"],
                    "subject": described["subject"],
                    "reason": "recipient is not a known contact",
                }
            )
            continue

        subject = described["subject"]
        body = described["body"].strip()
        body_hash = models.draft_hash(subject, body, contact["id"])
        provider_id = None if described["message_key"].startswith("sha256:") else described["message_key"]

        if provider_id:
            existing = conn.execute(
                "SELECT id FROM messages WHERE provider_id = ?", (provider_id,)
            ).fetchone()
        else:
            existing = conn.execute(
                "SELECT id FROM messages WHERE contact_id = ? AND body_hash = ?"
                " AND substr(created_at, 1, 10) = substr(?, 1, 10)",
                (contact["id"], body_hash, described["received_at"]),
            ).fetchone()
        if existing is not None:
            summary["duplicates"] += 1
            continue

        opportunity = models.ensure_opportunity(
            conn, contact["business_id"], campaign["id"], actor=actor
        )
        draft_id = ids.new_id("drf")
        conn.execute(
            "INSERT INTO message_drafts (id, opportunity_id, contact_id, channel, subject, body,"
            " body_hash, evidence_json, created_at, updated_at)"
            " VALUES (?, ?, ?, 'email', ?, ?, ?, '[]', ?, ?)",
            (
                draft_id,
                opportunity["id"],
                contact["id"],
                subject,
                body,
                body_hash,
                described["received_at"],
                described["received_at"],
            ),
        )
        message_id = ids.new_id("msg")
        conn.execute(
            "INSERT INTO messages (id, opportunity_id, draft_id, contact_id, channel, direction,"
            " subject, body_hash, provider_id, status, send_token, error, queued_at,"
            " resolved_at, created_at)"
            " VALUES (?, ?, ?, ?, 'email', 'outbound', ?, ?, ?, 'ACCEPTED', NULL, NULL, ?, ?, ?)",
            (
                message_id,
                opportunity["id"],
                draft_id,
                contact["id"],
                subject,
                body_hash,
                provider_id,
                described["received_at"],
                described["received_at"],
                described["received_at"],
            ),
        )
        _advance(conn, opportunity["id"], actor)
        summary["imported"] += 1

    audit.record(
        conn,
        "history.import",
        "campaign",
        campaign["id"],
        {
            "mailbox": summary["mailbox"],
            "imported": summary["imported"],
            "duplicates": summary["duplicates"],
            "skipped": len(summary["skipped"]),
        },
        actor=actor,
    )
    return summary
