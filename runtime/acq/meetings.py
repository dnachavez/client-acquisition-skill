"""Meetings recorded locally, with a portable .ics rendering.

The row is the record; the file is a rendering of it, never the other way round.
Stored and emitted in UTC: a calendar client's display timezone is its business,
and a stale VTIMEZONE block is worse than an unambiguous Z timestamp.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import audit, followups, ids, state_machine
from .errors import Conflict, NotFound, PreconditionDenied, UsageError

# A meeting needs a qualified lead; a second meeting is a reschedule.
OPEN_STAGES = ("QUALIFIED", "MEETING_BOOKED")


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _zone(name):
    if not name:
        return timezone.utc
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise UsageError(
            f"unknown timezone {name}",
            field="--timezone",
            hint="use an IANA name such as Asia/Manila",
        ) from exc


def _parse(value, timezone_name=None, field="--start"):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise UsageError(
            "meeting time must be ISO 8601",
            field=field,
            hint="e.g. 2026-01-15T09:00:00+08:00",
        ) from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_zone(timezone_name))
    return parsed.astimezone(timezone.utc)


def _stamp(value):
    return value.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _escape(value):
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _fold(line):
    """RFC 5545 folds content lines at 75 octets. This folds by characters: exact
    for ASCII, close enough for names, and never splits a multi-byte sequence."""
    if len(line) <= 75:
        return [line]
    parts = [line[:75]]
    rest = line[75:]
    while rest:
        parts.append(" " + rest[:74])
        rest = rest[74:]
    return parts


def render_ics(meeting):
    attendees = json.loads(meeting["attendees_json"] or "[]")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//client-acquisition//acq//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{meeting['id']}@client-acquisition.local",
        f"DTSTAMP:{_stamp(datetime.now(timezone.utc))}",
        f"DTSTART:{_stamp(_parse(meeting['starts_at']))}",
        f"DTEND:{_stamp(_parse(meeting['ends_at']))}",
        f"SUMMARY:{_escape(meeting['title'] or 'Client call')}",
        "STATUS:CONFIRMED",
    ]
    if meeting["location"]:
        lines.append(f"LOCATION:{_escape(meeting['location'])}")
    if meeting["notes"]:
        lines.append(f"DESCRIPTION:{_escape(meeting['notes'])}")
    for attendee in attendees:
        lines.append(f"ATTENDEE;ROLE=REQ-PARTICIPANT:mailto:{attendee}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    body = "\r\n".join(part for line in lines for part in _fold(line))
    return body + "\r\n"


def _fetch(conn, meeting_id):
    row = conn.execute("SELECT * FROM meetings WHERE id = ?", (meeting_id,)).fetchone()
    if row is None:
        raise NotFound(
            f"meeting not found: {meeting_id}",
            field="--meeting",
            next_command="acq meetings list",
        )
    return row


def create(
    conn,
    opportunity_id,
    workspace_root,
    starts_at,
    ends_at=None,
    duration_minutes=30,
    timezone_name=None,
    attendees=(),
    title=None,
    location=None,
    notes=None,
    evidence_ids=None,
    actor="cli",
):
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
            f"a meeting needs a qualified opportunity; this one is {opportunity['stage']}",
            field="--opportunity",
            hint="qualify the lead first, with the evidence behind the judgment",
            next_command=f"acq opportunities show --id {opportunity_id}",
        )

    start = _parse(starts_at, timezone_name)
    if ends_at:
        end = _parse(ends_at, timezone_name, field="--end")
    else:
        if duration_minutes <= 0:
            raise UsageError("duration must be positive", field="--duration-minutes")
        end = start + timedelta(minutes=duration_minutes)
    if end <= start:
        raise UsageError("a meeting must end after it starts", field="--end")

    people = [str(person).strip() for person in attendees if str(person).strip()]
    for person in people:
        if "@" not in person:
            raise UsageError(
                f"attendee is not an email address: {person}", field="--attendee"
            )

    if opportunity["stage"] == "QUALIFIED":
        if not evidence_ids:
            raise PreconditionDenied(
                "booking a meeting moves the stage, so it needs the evidence that the prospect agreed",
                field="--evidence",
                hint="record the agreement with acq research add, then pass its ev_ id",
            )
        _check_evidence(conn, opportunity, evidence_ids)

    starts_value = start.isoformat(timespec="seconds")
    clash = conn.execute(
        "SELECT id FROM meetings WHERE opportunity_id = ? AND starts_at = ?"
        " AND status = 'scheduled'",
        (opportunity_id, starts_value),
    ).fetchone()
    if clash is not None:
        raise Conflict(
            f"a meeting is already recorded at {starts_value}",
            field="--start",
            hint=f"cancel or reschedule meeting {clash['id']}",
        )

    business = conn.execute(
        "SELECT canonical_name FROM businesses WHERE id = ?", (opportunity["business_id"],)
    ).fetchone()
    campaign = conn.execute(
        "SELECT name FROM campaigns WHERE id = ?", (opportunity["campaign_id"],)
    ).fetchone()
    meeting_id = ids.new_id("mtg")
    stamp = now_iso()
    conn.execute(
        "INSERT INTO meetings (id, opportunity_id, starts_at, ends_at, timezone,"
        " attendees_json, status, title, location, notes, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, 'scheduled', ?, ?, ?, ?)",
        (
            meeting_id,
            opportunity_id,
            starts_value,
            end.isoformat(timespec="seconds"),
            timezone_name or "UTC",
            json.dumps(people),
            title or f"{business['canonical_name']} / {campaign['name']}",
            location,
            notes,
            stamp,
        ),
    )

    meeting = _fetch(conn, meeting_id)
    path = Path(workspace_root) / "meetings" / f"{meeting_id}.ics"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_ics(meeting), encoding="utf-8", newline="")
    conn.execute("UPDATE meetings SET ics_path = ? WHERE id = ?", (str(path), meeting_id))

    if opportunity["stage"] == "QUALIFIED":
        state_machine.transition(
            conn,
            opportunity_id,
            "MEETING_BOOKED",
            reason=f"meeting {meeting_id} recorded",
            evidence_ids=evidence_ids,
            actor=actor,
        )
    followups.cancel_for_opportunity(
        conn, opportunity_id, "meeting scheduled", actor=actor
    )
    audit.record(
        conn,
        "meeting.create",
        "meeting",
        meeting_id,
        {
            "opportunity_id": opportunity_id,
            "starts_at": starts_value,
            "timezone": timezone_name or "UTC",
            "ics": str(path),
        },
        actor=actor,
    )
    return dict(_fetch(conn, meeting_id))


def _check_evidence(conn, opportunity, evidence_ids):
    for evidence_id in evidence_ids:
        row = conn.execute(
            "SELECT id FROM business_evidence WHERE id = ? AND business_id = ?",
            (evidence_id, opportunity["business_id"]),
        ).fetchone()
        if row is None:
            raise NotFound(
                f"evidence {evidence_id} does not belong to this business",
                field="--evidence",
            )


def listing(conn, campaign_id=None, opportunity_id=None, limit=50):
    sql = (
        "SELECT m.id, m.opportunity_id, m.starts_at, m.ends_at, m.timezone,"
        " m.attendees_json, m.status, m.title, m.location, m.ics_path,"
        " b.canonical_name AS business_name, o.campaign_id"
        " FROM meetings m JOIN opportunities o ON o.id = m.opportunity_id"
        " JOIN businesses b ON b.id = o.business_id WHERE 1 = 1"
    )
    params = []
    if campaign_id:
        sql += " AND o.campaign_id = ?"
        params.append(campaign_id)
    if opportunity_id:
        sql += " AND m.opportunity_id = ?"
        params.append(opportunity_id)
    sql += " ORDER BY m.starts_at DESC LIMIT ?"
    params.append(limit)
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def cancel(conn, meeting_id, reason=None, actor="cli"):
    meeting = _fetch(conn, meeting_id)
    if meeting["status"] == "cancelled":
        raise Conflict(
            "meeting is already cancelled",
            field="--meeting",
            hint="record a new meeting instead of cancelling twice",
        )
    conn.execute("UPDATE meetings SET status = 'cancelled' WHERE id = ?", (meeting_id,))
    audit.record(
        conn,
        "meeting.cancel",
        "meeting",
        meeting_id,
        {"reason": reason or "cancelled by operator"},
        actor=actor,
    )
    return dict(_fetch(conn, meeting_id))
