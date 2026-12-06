"""Test helpers: temp workspace, CLI invocation, spy adapters."""

import io
import json
import sys
import mailbox
from email.message import EmailMessage
from email.utils import formatdate
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "runtime") not in sys.path:
    sys.path.insert(0, str(ROOT / "runtime"))

from acq import cli, db  # noqa: E402
from acq.adapters.base import EmailAdapter, SendResult, register  # noqa: E402


class SpyAdapter(EmailAdapter):
    name = "spy"
    calls = []

    def send(self, payload):
        type(self).calls.append(payload)
        return SendResult(
            status="ACCEPTED", provider_id=f"spy:{len(type(self).calls)}", detail={"spy": True}
        )


class FailingAdapter(EmailAdapter):
    name = "failing"
    calls = 0

    def send(self, payload):
        type(self).calls += 1
        raise RuntimeError("transport timed out after accepting the message")


register(SpyAdapter)
register(FailingAdapter)


def run(argv, home, json_mode=True, stdin=None):
    args = ["--home", str(home)]
    if json_mode:
        args.append("--json")
    args.extend(argv)
    out, err = io.StringIO(), io.StringIO()
    previous = sys.stdin
    if stdin is not None:
        sys.stdin = io.StringIO(stdin)
    try:
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(args)
    finally:
        sys.stdin = previous
    data = None
    if json_mode and out.getvalue().strip():
        data = json.loads(out.getvalue())
    return SimpleNamespace(code=code, out=out.getvalue(), err=err.getvalue(), data=data)


def connect(home):
    return db.connect(Path(home) / "client-acquisition.db")


def init(home):
    result = run(["init"], home)
    assert result.code == 0, result.out + result.err
    return result


def campaign(home, **overrides):
    argv = [
        "campaign",
        "create",
        "--niche",
        overrides.get("niche", "dental clinic"),
        "--location",
        overrides.get("location", "Cebu City"),
        "--jurisdiction",
        overrides.get("jurisdiction", "PH"),
        "--sender-identity",
        overrides.get("sender_identity", "Dana of Studio North"),
        "--sender-address",
        overrides.get("sender_address", "12 Gorordo Ave, Cebu City"),
        "--opt-out",
        overrides.get("opt_out", "reply STOP"),
        "--retention",
        overrides.get("retention", "24 months"),
        "--follow-up-limit",
        str(overrides.get("follow_up_limit", 2)),
    ]
    for flag, key in (
        ("--name", "name"),
        ("--offer", "offer"),
    ):
        if overrides.get(key):
            argv.extend([flag, overrides[key]])
    if overrides.get("omit_jurisdiction"):
        index = argv.index("--jurisdiction")
        del argv[index : index + 2]
    result = run(argv, home)
    assert result.code == 0, result.out + result.err
    return result.data["campaign"]


def lead(home, campaign_id, record, key=None):
    argv = ["leads", "add", "--campaign", campaign_id, "--json-file", "-"]
    if key:
        argv.extend(["--idempotency-key", key])
    result = run(argv, home, stdin=json.dumps(record))
    return result


def contact(home, business_id, email="hello@example-dental.test", verification="verified"):
    return run(
        [
            "contact",
            "add",
            "--business",
            business_id,
            "--email",
            email,
            "--name",
            "Maria Santos",
            "--role",
            "Clinic manager",
            "--verification",
            verification,
            "--source-url",
            "https://example-dental.test/contact",
        ],
        home,
    )


def draft(home, opportunity_id, contact_id, subject="Quick question about booking", body="Hi there,\n"):
    return run(
        [
            "outreach",
            "draft-record",
            "--opportunity",
            opportunity_id,
            "--contact",
            contact_id,
            "--subject",
            subject,
            "--body-file",
            "-",
        ],
        home,
        stdin=body,
    )


def write_mbox(path, messages):
    """Minimal mbox writer; each entry carries the headers a test needs."""
    path = Path(path)
    if path.exists():
        path.unlink()
    box = mailbox.mbox(str(path), create=True)
    try:
        for item in messages:
            message = EmailMessage()
            message["Date"] = item.get("date") or formatdate(localtime=False)
            message["From"] = item["from"]
            message["To"] = item["to"]
            message["Subject"] = item.get("subject", "")
            if item.get("message_id"):
                message["Message-ID"] = item["message_id"]
            if item.get("in_reply_to"):
                message["In-Reply-To"] = item["in_reply_to"]
            for key, value in (item.get("headers") or {}).items():
                message[key] = value
            message.set_content(item.get("body", ""))
            box.add(message)
        box.flush()
    finally:
        box.close()
    return Path(path)


def receive(home, campaign_id, messages, name="received.mbox"):
    path = write_mbox(Path(home).parent / name, messages)
    result = run(["inbox", "sync", "--mbox", str(path), "--campaign", campaign_id], home)
    assert result.code == 0, result.out + result.err
    return result.data


def reply_message(
    body="Yes, interested. Can you call this week?",
    subject="Re: Quick question about booking",
    from_email="hello@example-dental.test",
    message_id="<in-1@example-dental.test>",
    in_reply_to=None,
    headers=None,
):
    return {
        "from": from_email,
        "to": "dana@studio.test",
        "subject": subject,
        "body": body,
        "message_id": message_id,
        "in_reply_to": in_reply_to,
        "headers": headers or {},
    }


def sent_thread(home, provider_id="<out-1@studio.test>"):
    """Approved fixture plus one accepted send that carries a real Message-ID."""
    fixture = approved_setup(home)
    sent = run(["outreach", "send", "--draft", fixture.draft_id, "--adapter", "spy"], home)
    assert sent.code == 0, sent.out + sent.err
    conn = connect(home)
    conn.execute(
        "UPDATE messages SET provider_id = ? WHERE id = ?",
        (provider_id, sent.data["message_id"]),
    )
    conn.close()
    fixture.message_id = sent.data["message_id"]
    fixture.provider_id = provider_id
    return fixture


def force_due(home, table="followups"):
    conn = connect(home)
    conn.execute(
        f"UPDATE {table} SET due_at = ? WHERE status = 'pending'",
        ("2000-01-01T00:00:00+00:00",),
    )
    conn.close()


def qualified(home):
    """An accepted send, an interested reply, and a QUALIFIED transition."""
    fixture = sent_thread(home)
    data = receive(
        home,
        fixture.campaign["id"],
        [reply_message(in_reply_to=fixture.provider_id)],
    )
    classified = run(
        ["replies", "classify", "--reply", data["replies"][0], "--class", "POSITIVE_INTEREST"],
        home,
    )
    assert classified.code == 0, classified.out + classified.err
    conn = connect(home)
    evidence_id = conn.execute("SELECT id FROM business_evidence LIMIT 1").fetchone()["id"]
    conn.close()
    result = run(
        [
            "opportunities",
            "transition",
            "--id",
            fixture.opportunity_id,
            "--stage",
            "QUALIFIED",
            "--reason",
            "asked for a fixed-price proposal",
            "--evidence",
            evidence_id,
        ],
        home,
    )
    assert result.code == 0, result.out + result.err
    fixture.evidence_id = evidence_id
    return fixture


def booked(home, **overrides):
    fixture = qualified(home)
    result = run(
        [
            "meetings",
            "create",
            "--opportunity",
            fixture.opportunity_id,
            "--start",
            overrides.get("start", "2026-01-15T09:00:00+08:00"),
            "--timezone",
            overrides.get("timezone", "Asia/Manila"),
            "--attendee",
            overrides.get("attendee", "maria@example-dental.test"),
            "--evidence",
            fixture.evidence_id,
        ],
        home,
    )
    assert result.code == 0, result.out + result.err
    fixture.meeting_id = result.data["meeting"]["id"]
    fixture.ics_path = result.data["meeting"]["ics_path"]
    return fixture


def approved_setup(home, lead_record=None):
    """Workspace, campaign, lead with a verified contact, draft, approval."""
    init(home)
    cmp = campaign(home)
    record = lead_record or {
        "name": "Example Dental Studio",
        "domain": "example-dental.test",
        "email": "hello@example-dental.test",
        "city": "Cebu City",
        "country_code": "PH",
    }
    added = lead(home, cmp["id"], record)
    assert added.code == 0, added.out + added.err
    business_id = added.data["results"][0]["business_id"]
    opportunity_id = added.data["results"][0]["opportunity_id"]
    contact_id = added.data["results"][0]["contact_id"]
    created = draft(home, opportunity_id, contact_id)
    assert created.code == 0, created.out + created.err
    draft_id = created.data["draft"]["id"]
    approval = run(["outreach", "approve", "--draft", draft_id, "--by", "tester"], home)
    assert approval.code == 0, approval.out + approval.err
    return SimpleNamespace(
        campaign=cmp,
        business_id=business_id,
        opportunity_id=opportunity_id,
        contact_id=contact_id,
        draft_id=draft_id,
    )
