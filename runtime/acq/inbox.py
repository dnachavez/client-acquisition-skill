"""Inbound mail: mbox parsing, message semantics, and reply matching.

No network access. `sync` reads an mbox file the host already has, records every
message it has not seen before, and creates a `replies` row only when the mail
can be tied to an outbound message this workspace knows about. Unmatched mail is
still stored, with the reason it did not match, instead of being dropped.
"""

import hashlib
import mailbox
import os
import re
from datetime import datetime, timezone
from email import message_from_bytes, policy
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

from . import audit, followups, ids, state_machine
from .errors import UsageError

READ_ADAPTERS = ("mbox",)

_AUTO_LOCAL_PARTS = {"mailer-daemon", "postmaster"}
_BOUNCE_SUBJECTS = (
    "undeliverable",
    "delivery status notification",
    "mail delivery failed",
    "returned mail",
    "failure notice",
)
_MESSAGE_ID = re.compile(r"<([^<>@\s]+@[^<>\s]+)>")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PERMANENT = re.compile(r"^\s*(Status:\s*5\.|Action:\s*failed)", re.MULTILINE | re.IGNORECASE)
_PERMANENT_BODY = re.compile(r"^\s*(Status:\s*5\.\d+\.\d+|Action:\s*failed)\s*$", re.MULTILINE | re.IGNORECASE)


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _iso_date(value):
    if not value:
        return now_iso()
    try:
        parsed = parsedate_to_datetime(str(value))
    except (TypeError, ValueError):
        return now_iso()
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")


def _email(value):
    return (parseaddr(str(value or ""))[1] or "").strip().lower()


def _thread_ids(*values):
    found = []
    for value in values:
        if not value:
            continue
        for token in _MESSAGE_ID.findall(str(value)):
            if token not in found:
                found.append(token)
        stripped = str(value).strip().strip("<>")
        if "@" in stripped and stripped not in found:
            found.append(stripped)
    return found


def is_auto_submitted(message):
    """RFC 3834, plus the older headers that carry the same meaning."""
    declared = str(message.get("Auto-Submitted") or "").strip().lower()
    if declared and declared != "no":
        return True
    if message.get("X-Autoreply") or message.get("X-Autorespond"):
        return True
    return str(message.get("Precedence") or "").strip().lower() == "auto_reply"


def delivery_status(message):
    """A delivery failure is permanent only when the report says so.

    A 4.x delay notice is recorded as `delayed` and never bounces the
    opportunity; a transient shortage of mailbox space is not an opt-out.
    """
    if message.get("X-Failed-Recipients"):
        return "failed"
    try:
        content_type = message.get_content_type()
    except AttributeError:
        content_type = ""
    if content_type == "multipart/report":
        reports = [part for part in message.walk() if part.get_content_type() == "message/delivery-status"]
        if reports:
            for part in reports:
                text = part.as_string()
                if _PERMANENT.search(text) and _PERMANENT_BODY.search(text):
                    return "failed"
            return "delayed"
    if _email(message.get("From")).split("@")[0] in _AUTO_LOCAL_PARTS:
        return "failed"
    subject = str(message.get("Subject") or "").lower()
    if any(marker in subject for marker in _BOUNCE_SUBJECTS):
        return "failed"
    return None


def _text_body(message):
    try:
        part = message.get_body(preferencelist=("plain",))
    except (AttributeError, KeyError):
        part = None
    if part is None:
        return ""
    try:
        content = part.get_content()
    except Exception:
        return ""
    return content if isinstance(content, str) else ""


def _describe(raw, position=0):
    message = message_from_bytes(raw, policy=policy.default)
    digest = hashlib.sha256(raw).hexdigest()
    message_id = str(message.get("Message-ID") or "").strip()
    recipients = []
    for value in message.get_all("To", []) or []:
        _, address = parseaddr(str(value))
        if address:
            recipients.append(address.strip().lower())
    return {
        "position": position,
        "message_key": message_id or f"sha256:{digest}",
        "content_hash": digest,
        "from_email": _email(message.get("From")),
        "to_emails": recipients,
        "subject": str(message.get("Subject") or ""),
        "received_at": _iso_date(message.get("Date")),
        "thread_ids": _thread_ids(message.get("In-Reply-To"), message.get("References")),
        "auto_submitted": is_auto_submitted(message),
        "delivery_status": delivery_status(message),
        "body": _text_body(message),
        "raw": raw,
    }


def read_mbox(path):
    path = Path(path)
    if not path.exists():
        raise UsageError(
            f"mailbox not found: {path}",
            field="--mbox",
            hint="pass an mbox file the host can read",
        )
    try:
        box = mailbox.mbox(str(path))
    except (OSError, mailbox.Error) as exc:
        raise UsageError(f"cannot open {path}: {exc}", field="--mbox") from exc
    described = []
    try:
        for position, (_key, message) in enumerate(box.iteritems()):
            described.append(_describe(message.as_bytes(policy=policy.default), position))
    except (OSError, mailbox.Error) as exc:
        raise UsageError(f"cannot parse {path}: {exc}", field="--mbox") from exc
    finally:
        box.close()
    return described


def _match(conn, described, campaign_id):
    for token in described["thread_ids"]:
        # Adapters differ on whether a provider id keeps the angle brackets from
        # the Message-ID header, so both forms are tried.
        row = conn.execute(
            "SELECT m.*, o.campaign_id FROM messages m"
            " JOIN opportunities o ON o.id = m.opportunity_id"
            " WHERE m.provider_id IN (?, ?) ORDER BY m.created_at DESC LIMIT 1",
            (token, f"<{token}>"),
        ).fetchone()
        if row is None:
            continue
        if campaign_id and row["campaign_id"] != campaign_id:
            return {"message": None, "reason": "the thread belongs to another campaign"}
        return {"message": row, "reason": None}

    if not described["from_email"]:
        return {"message": None, "reason": "message has no sender address"}
    contact = conn.execute(
        "SELECT * FROM contacts WHERE normalized_email = ?", (described["from_email"],)
    ).fetchone()
    if contact is None:
        return {"message": None, "reason": "sender is not a known contact"}

    sql = (
        "SELECT m.*, o.campaign_id FROM messages m"
        " JOIN opportunities o ON o.id = m.opportunity_id"
        " WHERE m.contact_id = ? AND m.direction = 'outbound' AND m.status = 'ACCEPTED'"
    )
    params = [contact["id"]]
    if campaign_id:
        sql += " AND o.campaign_id = ?"
        params.append(campaign_id)
    row = conn.execute(sql + " ORDER BY m.created_at DESC LIMIT 1", params).fetchone()
    if row is not None:
        return {"message": row, "reason": None}
    if campaign_id:
        elsewhere = conn.execute(
            "SELECT 1 FROM messages m JOIN opportunities o ON o.id = m.opportunity_id"
            " WHERE m.contact_id = ? AND o.campaign_id != ? LIMIT 1",
            (contact["id"], campaign_id),
        ).fetchone()
        if elsewhere is not None:
            return {"message": None, "reason": "the outbound message belongs to another campaign"}
    return {"message": None, "reason": "no accepted outbound message to this contact"}


def _store_raw(workspace, described):
    directory = Path(workspace) / "inbox"
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    path = directory / f"{stamp}-{described['content_hash'][:12]}.eml"
    path.write_bytes(described["raw"])
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def _record_reply(conn, described, message, raw_path, actor="cli"):
    reply_id = ids.new_id("rep")
    conn.execute(
        "INSERT INTO replies (id, message_id, opportunity_id, raw_path, classification,"
        " confidence, auto_submitted, delivery_status, reviewed_at, created_at)"
        " VALUES (?, ?, ?, ?, NULL, NULL, ?, ?, NULL, ?)",
        (
            reply_id,
            message["id"],
            message["opportunity_id"],
            str(raw_path),
            1 if described["auto_submitted"] else 0,
            described["delivery_status"],
            now_iso(),
        ),
    )
    audit.record(
        conn,
        "reply.received",
        "reply",
        reply_id,
        {
            "message_id": message["id"],
            "auto_submitted": described["auto_submitted"],
            "delivery_status": described["delivery_status"],
        },
        actor=actor,
    )

    # Machine mail never counts as the recipient answering: an out-of-office
    # reply must not cancel a follow-up, and a delay notice must not close a
    # thread that is still open.
    if described["auto_submitted"]:
        return reply_id
    if described["delivery_status"] == "failed":
        state_machine.advance_if_ahead(
            conn, message["opportunity_id"], "BOUNCED", reason="delivery failure received", actor=actor
        )
    elif described["delivery_status"] == "delayed":
        return reply_id
    else:
        followups.cancel_for_opportunity(
            conn, message["opportunity_id"], "reply received", actor=actor
        )
        state_machine.advance_if_ahead(
            conn, message["opportunity_id"], "REPLIED", reason="reply received", actor=actor
        )
    return reply_id


def sync(conn, mbox_path, workspace, campaign=None, actor="cli"):
    described_all = read_mbox(mbox_path)
    mailbox_name = str(Path(mbox_path).resolve())
    summary = {
        "ok": True,
        "mailbox": mailbox_name,
        "scanned": 0,
        "new": 0,
        "duplicates": 0,
        "matched": 0,
        "unmatched": 0,
        "auto_submitted": 0,
        "bounces": 0,
        "delayed": 0,
        "own_messages": 0,
        "replies": [],
        "unmatched_messages": [],
    }
    if campaign is not None:
        summary["campaign_id"] = campaign["id"]

    own_addresses = set()
    if campaign is not None:
        for value in (campaign["sender_identity"], campaign["opt_out_mechanism"]):
            own_addresses.update(address.lower() for address in _EMAIL.findall(str(value or "")))

    campaign_id = campaign["id"] if campaign is not None else None
    for described in described_all:
        summary["scanned"] += 1
        if described["from_email"] and described["from_email"] in own_addresses:
            summary["own_messages"] += 1
            continue
        seen = conn.execute(
            "SELECT id, reply_id, raw_path FROM inbox_messages WHERE mailbox = ? AND message_key = ?",
            (mailbox_name, described["message_key"]),
        ).fetchone()
        if seen is not None:
            summary["duplicates"] += 1
            # Mail that arrived before its sender was a known contact gets a
            # second chance: adding the contact and syncing again threads it
            # instead of leaving it in the unmatched pile forever.
            if seen["reply_id"] is None:
                matched = _match(conn, described, campaign_id)
                if matched["message"] is not None:
                    reply_id = _record_reply(
                        conn, described, matched["message"], seen["raw_path"], actor=actor
                    )
                    conn.execute(
                        "UPDATE inbox_messages SET reply_id = ?, unmatched_reason = NULL"
                        " WHERE id = ?",
                        (reply_id, seen["id"]),
                    )
                    summary["matched"] += 1
                    summary["replies"].append(reply_id)
                    if described["auto_submitted"]:
                        summary["auto_submitted"] += 1
                    if described["delivery_status"] == "failed":
                        summary["bounces"] += 1
                    elif described["delivery_status"] == "delayed":
                        summary["delayed"] += 1
            continue
        summary["new"] += 1

        raw_path = _store_raw(workspace, described)
        matched = _match(conn, described, campaign_id)
        reply_id = None
        if matched["message"] is not None:
            reply_id = _record_reply(conn, described, matched["message"], raw_path, actor=actor)
            summary["matched"] += 1
            summary["replies"].append(reply_id)
            if described["auto_submitted"]:
                summary["auto_submitted"] += 1
            if described["delivery_status"] == "failed":
                summary["bounces"] += 1
            elif described["delivery_status"] == "delayed":
                summary["delayed"] += 1
        else:
            summary["unmatched"] += 1
            if len(summary["unmatched_messages"]) < 20:
                summary["unmatched_messages"].append(
                    {
                        "message_key": described["message_key"],
                        "from": described["from_email"],
                        "subject": described["subject"],
                        "reason": matched["reason"],
                    }
                )

        conn.execute(
            "INSERT INTO inbox_messages (id, mailbox, message_key, from_email, subject,"
            " received_at, raw_path, auto_submitted, delivery_status, reply_id,"
            " unmatched_reason, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ids.new_id("inb"),
                mailbox_name,
                described["message_key"],
                described["from_email"] or None,
                described["subject"] or None,
                described["received_at"],
                str(raw_path),
                1 if described["auto_submitted"] else 0,
                described["delivery_status"],
                reply_id,
                matched["reason"],
                now_iso(),
            ),
        )

    audit.record(
        conn,
        "inbox.sync",
        "mailbox",
        mailbox_name,
        {key: summary[key] for key in ("scanned", "new", "matched", "unmatched")},
        actor=actor,
    )
    return summary
