"""Versioned proposals stored as files next to the database.

A revision supersedes the previous row instead of overwriting it, so what was
actually sent stays recoverable and the approval that carried it still points at
the content it approved.
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

from . import audit, followups, ids, state_machine
from .errors import Conflict, NotFound, PreconditionDenied, UsageError

SENDABLE_STAGES = ("MEETING_BOOKED",)


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read(source):
    if source in (None, "-"):
        text = sys.stdin.read()
    else:
        try:
            text = Path(source).read_text(encoding="utf-8")
        except OSError as exc:
            raise UsageError(
                f"cannot read {source}: {exc}",
                field="--file",
                hint="pass a readable file or '-' to read stdin",
            ) from exc
    if not text.strip():
        raise UsageError(
            "the proposal file is empty", field="--file", hint="nothing to version"
        )
    return text


def _fetch(conn, proposal_id):
    row = conn.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
    if row is None:
        raise NotFound(
            f"proposal not found: {proposal_id}",
            field="--proposal",
            next_command="acq proposals list --opportunity <id>",
        )
    return row


def _opportunity(conn, opportunity_id):
    row = conn.execute(
        "SELECT * FROM opportunities WHERE id = ?", (opportunity_id,)
    ).fetchone()
    if row is None:
        raise NotFound(
            f"opportunity not found: {opportunity_id}",
            field="--opportunity",
            next_command="acq leads list --campaign <id>",
        )
    return row


def _write_artifact(workspace_root, opportunity_id, version, content):
    path = Path(workspace_root) / "proposals" / f"{opportunity_id}_v{version}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _insert(conn, opportunity_id, version, path, amount, terms_summary):
    proposal_id = ids.new_id("prp")
    conn.execute(
        "INSERT INTO proposals (id, opportunity_id, version, artifact_path, amount,"
        " terms_summary, status, created_at) VALUES (?, ?, ?, ?, ?, ?, 'draft', ?)",
        (proposal_id, opportunity_id, version, str(path), amount, terms_summary, now_iso()),
    )
    return proposal_id


def create(conn, opportunity_id, source, workspace_root, amount=None, terms_summary=None, actor="cli"):
    opportunity = _opportunity(conn, opportunity_id)
    existing = conn.execute(
        "SELECT id FROM proposals WHERE opportunity_id = ? ORDER BY version DESC LIMIT 1",
        (opportunity_id,),
    ).fetchone()
    if existing is not None:
        raise PreconditionDenied(
            "this opportunity already has a proposal",
            field="--opportunity",
            hint="a changed scope is a new version, not a second proposal",
            next_command=f"acq proposals revise --proposal {existing['id']} --file <path>",
        )
    if opportunity["stage"] not in SENDABLE_STAGES:
        raise PreconditionDenied(
            f"a proposal follows a meeting; this opportunity is {opportunity['stage']}",
            field="--opportunity",
            hint="record the meeting first: acq meetings create --opportunity <id> --start ...",
            next_command=f"acq opportunities show --id {opportunity_id}",
        )

    content = _read(source)
    path = _write_artifact(workspace_root, opportunity_id, 1, content)
    proposal_id = _insert(conn, opportunity_id, 1, path, amount, terms_summary)
    state_machine.advance_if_ahead(
        conn, opportunity_id, "PROPOSAL_DRAFT", reason="proposal drafted", actor=actor
    )
    followups.cancel_for_opportunity(conn, opportunity_id, "proposal drafted", actor=actor)
    audit.record(
        conn,
        "proposal.create",
        "proposal",
        proposal_id,
        {"version": 1, "amount": amount, "artifact": str(path)},
        actor=actor,
    )
    return dict(_fetch(conn, proposal_id))


def revise(conn, proposal_id, source, workspace_root, amount=None, terms_summary=None, actor="cli"):
    previous = _fetch(conn, proposal_id)
    latest = conn.execute(
        "SELECT * FROM proposals WHERE opportunity_id = ? ORDER BY version DESC LIMIT 1",
        (previous["opportunity_id"],),
    ).fetchone()
    if latest["id"] != previous["id"]:
        raise Conflict(
            f"proposal {proposal_id} is not the latest version (v{latest['version']})",
            field="--proposal",
            hint="revise the latest version so the history stays linear",
            next_command=f"acq proposals revise --proposal {latest['id']} --file <path>",
        )
    if previous["status"] in ("won", "lost"):
        raise PreconditionDenied(
            f"this proposal is closed as {previous['status']}",
            field="--proposal",
            hint="a closed opportunity is not re-opened by a new version",
        )

    content = _read(source)
    version = int(latest["version"]) + 1
    path = _write_artifact(workspace_root, previous["opportunity_id"], version, content)
    conn.execute(
        "UPDATE proposals SET status = 'superseded', superseded_at = ? WHERE id = ?",
        (now_iso(), proposal_id),
    )
    new_id = _insert(
        conn,
        previous["opportunity_id"],
        version,
        path,
        amount if amount is not None else previous["amount"],
        terms_summary if terms_summary is not None else previous["terms_summary"],
    )
    state_machine.advance_if_ahead(
        conn,
        previous["opportunity_id"],
        "PROPOSAL_DRAFT",
        reason=f"proposal revised to v{version}",
        actor=actor,
    )
    audit.record(
        conn,
        "proposal.revise",
        "proposal",
        new_id,
        {"version": version, "supersedes": proposal_id, "artifact": str(path)},
        actor=actor,
    )
    return dict(_fetch(conn, new_id))


def mark_sent(conn, proposal_id, approval_id=None, message_id=None, actor="cli"):
    proposal = _fetch(conn, proposal_id)
    if proposal["status"] != "draft":
        raise Conflict(
            f"proposal is {proposal['status']}, not a draft",
            field="--proposal",
            hint="only a draft is marked sent; a revision starts a new draft",
        )
    if not approval_id and not message_id:
        raise PreconditionDenied(
            "a proposal is not sent until the runtime holds the message or approval that carried it",
            field="--message",
            hint="pass --message <msg_id> for the accepted send, or --approval <approval_id>",
        )

    if message_id:
        message = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
        if message is None:
            raise NotFound(f"message not found: {message_id}", field="--message")
        if message["opportunity_id"] != proposal["opportunity_id"]:
            raise PreconditionDenied(
                "message belongs to another opportunity", field="--message"
            )
        if message["status"] != "ACCEPTED":
            raise PreconditionDenied(
                f"message status is {message['status']}, not ACCEPTED",
                field="--message",
                hint="a queued, failed or unknown send is not proof the client has the proposal",
            )

    if approval_id:
        approval = conn.execute(
            "SELECT * FROM approvals WHERE id = ?", (approval_id,)
        ).fetchone()
        if approval is None:
            raise NotFound(f"approval not found: {approval_id}", field="--approval")
        if approval["revoked_at"]:
            raise PreconditionDenied(
                "that approval was revoked", field="--approval", hint="re-approve the proposal message"
            )
        draft = conn.execute(
            "SELECT opportunity_id FROM message_drafts WHERE id = ?", (approval["draft_id"],)
        ).fetchone()
        if draft is None or draft["opportunity_id"] != proposal["opportunity_id"]:
            raise PreconditionDenied(
                "approval belongs to another opportunity", field="--approval"
            )

    conn.execute(
        "UPDATE proposals SET status = 'sent', sent_at = ?, approval_id = ? WHERE id = ?",
        (now_iso(), approval_id, proposal_id),
    )
    state_machine.advance_if_ahead(
        conn,
        proposal["opportunity_id"],
        "PROPOSAL_SENT",
        reason=f"proposal v{proposal['version']} sent",
        actor=actor,
    )
    audit.record(
        conn,
        "proposal.sent",
        "proposal",
        proposal_id,
        {"version": proposal["version"], "message_id": message_id, "approval_id": approval_id},
        actor=actor,
    )
    return dict(_fetch(conn, proposal_id))


def close(conn, opportunity_id, outcome, actor="cli"):
    status = "won" if outcome == "WON" else "lost"
    rows = conn.execute(
        "SELECT id FROM proposals WHERE opportunity_id = ? AND status = 'sent'",
        (opportunity_id,),
    ).fetchall()
    for row in rows:
        conn.execute("UPDATE proposals SET status = ? WHERE id = ?", (status, row["id"]))
        audit.record(
            conn,
            "proposal.close",
            "proposal",
            row["id"],
            {"status": status, "outcome": outcome},
            actor=actor,
        )
    return [row["id"] for row in rows]


def listing(conn, opportunity_id=None, campaign_id=None, limit=50):
    sql = (
        "SELECT p.id, p.opportunity_id, p.version, p.artifact_path, p.amount,"
        " p.terms_summary, p.approval_id, p.status, p.created_at, p.sent_at,"
        " p.superseded_at, b.canonical_name AS business_name, o.campaign_id"
        " FROM proposals p JOIN opportunities o ON o.id = p.opportunity_id"
        " JOIN businesses b ON b.id = o.business_id WHERE 1 = 1"
    )
    params = []
    if opportunity_id:
        sql += " AND p.opportunity_id = ?"
        params.append(opportunity_id)
    if campaign_id:
        sql += " AND o.campaign_id = ?"
        params.append(campaign_id)
    sql += " ORDER BY p.created_at DESC, p.version DESC LIMIT ?"
    params.append(limit)
    return [dict(row) for row in conn.execute(sql, params).fetchall()]
