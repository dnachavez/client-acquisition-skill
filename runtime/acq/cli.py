"""Command-line interface.

Contract: stdout carries exactly one JSON object in --json mode (including the
error object), diagnostics go to stderr, and the exit status carries the class of
failure. Codes: 0 ok, 2 usage, 3 precondition, 4 not found, 5 needs review or
reconcile, 6 conflict.
"""

import argparse
import json
import os
import platform
import sqlite3
import sys
from types import SimpleNamespace

from . import __version__
from . import adapters as adapter_registry
from . import (
    audit,
    config,
    db,
    export,
    followups,
    history,
    importers,
    inbox,
    jobs,
    jsonio,
    meetings,
    migrations,
    models,
    proposals,
    replies,
    state_machine,
    suppressions,
)
from .errors import AcqError, Conflict, NotFound, PreconditionDenied, UsageError

NEEDS_DB = {
    "status",
    "migrate",
    "backup",
    "export",
    "audit",
    "campaign",
    "leads",
    "research",
    "contact",
    "outreach",
    "inbox",
    "replies",
    "followups",
    "jobs",
    "opportunities",
    "meetings",
    "proposals",
    "suppress",
}


def _common():
    # SUPPRESS so a flag passed before the subcommand is not overwritten by the
    # subparser's default.
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument(
        "--json", action="store_true", default=argparse.SUPPRESS,
        help="emit one JSON object on stdout",
    )
    parser.add_argument(
        "--home", default=argparse.SUPPRESS, help="workspace directory (overrides ACQ_HOME)"
    )
    return parser


def build_parser():
    common = _common()
    parser = argparse.ArgumentParser(
        prog="acq",
        description="Local client-acquisition runtime. State lives in SQLite, never in the model.",
        parents=[common],
    )
    parser.add_argument("--version", action="version", version=f"acq {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("doctor", parents=[common], help="report runtime and adapter capabilities")
    subparsers.add_parser("init", parents=[common], help="create the workspace and database")
    subparsers.add_parser("status", parents=[common], help="pipeline counts and last activity")
    subparsers.add_parser("migrate", parents=[common], help="apply pending schema migrations")

    backup = subparsers.add_parser("backup", parents=[common], help="write a consistent snapshot")
    backup.add_argument("--out", help="directory for the snapshot")

    restore = subparsers.add_parser("restore", parents=[common], help="restore a snapshot")
    restore.add_argument("--from", dest="source", required=True, help="backup .db path")

    export_cmd = subparsers.add_parser(
        "export", parents=[common], help="export leads and provenance CSV"
    )
    export_cmd.add_argument("--campaign", required=True)
    export_cmd.add_argument("--out", help="output directory (default: workspace/exports)")

    audit_cmd = subparsers.add_parser("audit", parents=[common], help="recent audit events")
    audit_cmd.add_argument("--limit", type=int, default=50)

    campaign = subparsers.add_parser("campaign", parents=[common], help="campaign records")
    campaign_sub = campaign.add_subparsers(dest="action", required=True)
    create = campaign_sub.add_parser("create", parents=[common], help="create a campaign")
    create.add_argument("--niche", required=True)
    create.add_argument("--location", required=True)
    create.add_argument("--name")
    create.add_argument("--offer", dest="offer_summary")
    create.add_argument("--jurisdiction", help="target jurisdiction, e.g. PH")
    create.add_argument("--sender-identity")
    create.add_argument("--sender-address")
    create.add_argument("--opt-out", help="opt-out mechanism shown to the recipient")
    create.add_argument("--lawful-basis")
    create.add_argument("--retention")
    create.add_argument("--follow-up-limit", type=int, default=2)
    create.add_argument("--idempotency-key")
    campaign_sub.add_parser("list", parents=[common], help="list campaigns")
    show = campaign_sub.add_parser("show", parents=[common], help="show one campaign")
    show.add_argument("--id", required=True)

    leads = subparsers.add_parser("leads", parents=[common], help="lead records")
    leads_sub = leads.add_subparsers(dest="action", required=True)

    add = leads_sub.add_parser("add", parents=[common], help="add one lead record from JSON")
    add.add_argument("--campaign", required=True)
    add.add_argument("--json-file", required=True, help="path to a JSON record, or - for stdin")
    add.add_argument("--idempotency-key")

    import_csv = leads_sub.add_parser("import-csv", parents=[common], help="import a CSV file")
    import_csv.add_argument("--campaign", required=True)
    import_csv.add_argument("path")
    import_csv.add_argument("--source-type", default="user_dataset")
    import_csv.add_argument("--source-url")
    import_csv.add_argument("--provider")
    import_csv.add_argument("--license")
    import_csv.add_argument("--idempotency-key")

    import_json = leads_sub.add_parser("import-json", parents=[common], help="import a JSON file")
    import_json.add_argument("--campaign", required=True)
    import_json.add_argument("path")
    import_json.add_argument("--source-type", default="user_dataset")
    import_json.add_argument("--source-url")
    import_json.add_argument("--idempotency-key")

    import_sent = leads_sub.add_parser(
        "import-sent-history", parents=[common], help="import a sent mbox into the pipeline"
    )
    import_sent.add_argument("--campaign", required=True)
    import_sent.add_argument("--mbox", required=True)
    import_sent.add_argument("--limit", type=int)
    import_sent.add_argument("--idempotency-key")

    list_cmd = leads_sub.add_parser("list", parents=[common], help="list leads for a campaign")
    list_cmd.add_argument("--campaign", required=True)
    list_cmd.add_argument("--stage")
    list_cmd.add_argument("--business", help="include evidence and hypotheses for one business")
    list_cmd.add_argument("--limit", type=int, default=50)

    leads_sub.add_parser(
        "dedupe", parents=[common], help="report duplicate candidates awaiting review"
    )

    score = leads_sub.add_parser("score", parents=[common], help="recompute evidence-based scores")
    score.add_argument("--campaign", required=True)

    research = subparsers.add_parser("research", parents=[common], help="record research")
    research_sub = research.add_subparsers(dest="action", required=True)
    research_add = research_sub.add_parser("add", parents=[common], help="record evidence or a hypothesis")
    research_add.add_argument("--business", required=True)
    research_add.add_argument("--claim", required=True)
    research_add.add_argument("--type", choices=["fact", "hypothesis"], default="fact")
    research_add.add_argument("--field", default="observation")
    research_add.add_argument("--basis", action="append", default=[], help="evidence ids")
    research_add.add_argument("--confidence", type=float, default=1.0)
    research_add.add_argument("--source-url")
    research_add.add_argument("--source-type", default="official_website")
    research_add.add_argument("--observed-at")
    research_add.add_argument("--idempotency-key")

    contact = subparsers.add_parser("contact", parents=[common], help="contact records")
    contact_sub = contact.add_subparsers(dest="action", required=True)
    contact_add = contact_sub.add_parser("add", parents=[common], help="record a contact")
    contact_add.add_argument("--business", required=True)
    contact_add.add_argument("--email", required=True)
    contact_add.add_argument("--name")
    contact_add.add_argument("--role")
    contact_add.add_argument(
        "--verification", choices=["verified", "unverified_inference"], default="verified"
    )
    contact_add.add_argument("--pattern-note", help="how an inferred address was derived")
    contact_add.add_argument("--source-url", required=True)
    contact_add.add_argument("--source-type", default="official_website")
    contact_add.add_argument("--idempotency-key")

    outreach = subparsers.add_parser("outreach", parents=[common], help="drafts and sending")
    outreach_sub = outreach.add_subparsers(dest="action", required=True)
    record = outreach_sub.add_parser("draft-record", parents=[common], help="store a draft")
    record.add_argument("--opportunity", required=True)
    record.add_argument("--contact", required=True)
    record.add_argument("--subject", required=True)
    record.add_argument("--body-file", required=True, help="path to the body, or - for stdin")
    record.add_argument("--evidence", action="append", default=[], help="evidence id cited")
    record.add_argument("--draft", help="update this draft, invalidating its approval")

    approve = outreach_sub.add_parser("approve", parents=[common], help="approve exact draft content")
    approve.add_argument("--draft", required=True)
    approve.add_argument("--by", default=os.environ.get("ACQ_APPROVER") or os.environ.get("USER"))
    approve.add_argument("--accept-inferred", action="store_true")

    send = outreach_sub.add_parser("send", parents=[common], help="guarded send")
    send.add_argument("--draft", required=True)
    send.add_argument("--adapter", default=None)
    send.add_argument("--dry-run", action="store_true")
    send.add_argument("--idempotency-key")

    reconcile = outreach_sub.add_parser(
        "reconcile", parents=[common], help="resolve ambiguous sends; never sends"
    )
    reconcile.add_argument("--list", action="store_true", help="list unresolved sends")
    reconcile.add_argument("--message")
    reconcile.add_argument("--outcome", choices=["accepted", "failed"])
    reconcile.add_argument("--note")

    inbox_cmd = subparsers.add_parser("inbox", parents=[common], help="read a mailbox for replies")
    inbox_sub = inbox_cmd.add_subparsers(dest="action", required=True)
    inbox_sync = inbox_sub.add_parser("sync", parents=[common], help="ingest an mbox file")
    inbox_sync.add_argument("--mbox", required=True, help="path to an mbox file of received mail")
    inbox_sync.add_argument("--campaign", help="only accept replies for this campaign")

    replies_cmd = subparsers.add_parser(
        "replies", parents=[common], help="replies and their classification"
    )
    replies_sub = replies_cmd.add_subparsers(dest="action", required=True)
    replies_list = replies_sub.add_parser("list", parents=[common], help="list replies")
    replies_list.add_argument("--campaign")
    replies_list.add_argument("--opportunity")
    replies_list.add_argument("--classification", choices=replies.CLASSIFICATIONS)
    replies_list.add_argument("--unclassified", action="store_true")
    replies_list.add_argument(
        "--unmatched", action="store_true", help="also list mail that matched no opportunity"
    )
    replies_list.add_argument("--limit", type=int, default=50)
    classify = replies_sub.add_parser(
        "classify", parents=[common], help="record what one reply means"
    )
    classify.add_argument("--reply", required=True)
    classify.add_argument(
        "--class", dest="classification", required=True, choices=replies.CLASSIFICATIONS
    )
    classify.add_argument("--note")
    classify.add_argument("--confidence", type=float)
    classify.add_argument("--reclassify", action="store_true")

    followups_cmd = subparsers.add_parser(
        "followups", parents=[common], help="follow-up schedule"
    )
    followups_sub = followups_cmd.add_subparsers(dest="action", required=True)
    followup_create = followups_sub.add_parser(
        "create", parents=[common], help="schedule a follow-up"
    )
    followup_create.add_argument("--opportunity", required=True)
    followup_create.add_argument("--draft", help="link the follow-up message early")
    followup_create.add_argument("--delay-hours", type=float)
    followup_create.add_argument("--due-at", help="explicit ISO 8601 due time")
    followup_due = followups_sub.add_parser(
        "due", parents=[common], help="follow-ups that are due"
    )
    followup_due.add_argument("--campaign")
    followup_due.add_argument(
        "--all", action="store_true", help="include follow-ups that are not due yet"
    )
    followup_due.add_argument("--limit", type=int, default=50)

    jobs_cmd = subparsers.add_parser("jobs", parents=[common], help="scheduled work")
    jobs_sub = jobs_cmd.add_subparsers(dest="action", required=True)
    jobs_sub.add_parser("due", parents=[common], help="list due and stalled jobs")
    jobs_run = jobs_sub.add_parser("run", parents=[common], help="run due jobs")
    jobs_run.add_argument("--limit", type=int, default=10)
    jobs_run.add_argument("--type")
    jobs_run.add_argument("--dry-run", action="store_true")

    opportunities = subparsers.add_parser(
        "opportunities", parents=[common], help="opportunity detail and stages"
    )
    opportunities_sub = opportunities.add_subparsers(dest="action", required=True)
    opportunity_show = opportunities_sub.add_parser(
        "show", parents=[common], help="everything known about one opportunity"
    )
    opportunity_show.add_argument("--id", required=True)
    opportunity_transition = opportunities_sub.add_parser(
        "transition", parents=[common], help="move an opportunity stage"
    )
    opportunity_transition.add_argument("--id", required=True)
    opportunity_transition.add_argument("--stage", required=True, choices=state_machine.STAGES)
    opportunity_transition.add_argument("--reason")
    opportunity_transition.add_argument("--evidence", action="append", default=[])

    win = opportunities_sub.add_parser("win", parents=[common], help="close a sent proposal as won")
    win.add_argument("--id", required=True)
    win.add_argument("--reason")
    win.add_argument("--value", type=float, help="final deal value to record")
    win.add_argument("--evidence", action="append", default=[])

    lose = opportunities_sub.add_parser(
        "lose", parents=[common], help="close a sent proposal as lost"
    )
    lose.add_argument("--id", required=True)
    lose.add_argument("--reason")
    lose.add_argument("--evidence", action="append", default=[])

    meetings_cmd = subparsers.add_parser("meetings", parents=[common], help="meetings and .ics files")
    meetings_sub = meetings_cmd.add_subparsers(dest="action", required=True)
    meeting_create = meetings_sub.add_parser(
        "create", parents=[common], help="record a meeting and write its .ics"
    )
    meeting_create.add_argument("--opportunity", required=True)
    meeting_create.add_argument(
        "--start", required=True, help="ISO 8601, e.g. 2026-01-15T09:00:00+08:00"
    )
    meeting_create.add_argument("--end", help="explicit ISO 8601 end time")
    meeting_create.add_argument("--duration-minutes", type=int, default=30)
    meeting_create.add_argument(
        "--timezone", help="IANA name applied to a naive time and stored with the meeting"
    )
    meeting_create.add_argument("--attendee", action="append", default=[])
    meeting_create.add_argument("--title")
    meeting_create.add_argument("--location")
    meeting_create.add_argument("--notes")
    meeting_create.add_argument("--evidence", action="append", default=[])
    meeting_list = meetings_sub.add_parser("list", parents=[common], help="list meetings")
    meeting_list.add_argument("--campaign")
    meeting_list.add_argument("--opportunity")
    meeting_list.add_argument("--limit", type=int, default=50)
    meeting_cancel = meetings_sub.add_parser("cancel", parents=[common], help="cancel a meeting")
    meeting_cancel.add_argument("--meeting", required=True)
    meeting_cancel.add_argument("--reason")

    proposals_cmd = subparsers.add_parser(
        "proposals", parents=[common], help="versioned proposals"
    )
    proposals_sub = proposals_cmd.add_subparsers(dest="action", required=True)
    proposal_create = proposals_sub.add_parser(
        "create", parents=[common], help="record the first version of a proposal"
    )
    proposal_create.add_argument("--opportunity", required=True)
    proposal_create.add_argument("--file", required=True, help="proposal body, or - for stdin")
    proposal_create.add_argument("--amount", type=float)
    proposal_create.add_argument("--terms", dest="terms_summary")
    proposal_revise = proposals_sub.add_parser(
        "revise", parents=[common], help="record a new version and supersede the old one"
    )
    proposal_revise.add_argument("--proposal", required=True)
    proposal_revise.add_argument("--file", required=True, help="proposal body, or - for stdin")
    proposal_revise.add_argument("--amount", type=float)
    proposal_revise.add_argument("--terms", dest="terms_summary")
    proposal_sent = proposals_sub.add_parser(
        "mark-sent", parents=[common], help="record that the client has this version"
    )
    proposal_sent.add_argument("--proposal", required=True)
    proposal_sent.add_argument("--message", help="accepted outbound message that carried it")
    proposal_sent.add_argument("--approval", help="approval behind that message")
    proposal_list = proposals_sub.add_parser("list", parents=[common], help="list proposals")
    proposal_list.add_argument("--opportunity")
    proposal_list.add_argument("--campaign")
    proposal_list.add_argument("--limit", type=int, default=50)

    suppress = subparsers.add_parser("suppress", parents=[common], help="add a suppression")
    suppress.add_argument("--destination", required=True)
    suppress.add_argument("--scope", choices=["email", "phone"], default="email")
    suppress.add_argument("--reason", default="manual")
    suppress.add_argument("--source", default="cli")

    return parser


def _body(args):
    if args.body_file == "-":
        return sys.stdin.read()
    try:
        with open(args.body_file, "r", encoding="utf-8") as handle:
            return handle.read()
    except OSError as exc:
        raise UsageError(f"cannot read {args.body_file}: {exc}", field="--body-file") from exc


def _idempotent(conn, key, command, fingerprint, action):
    if not key:
        return action()
    existing = conn.execute("SELECT * FROM idempotency WHERE key = ?", (key,)).fetchone()
    if existing:
        if existing["fingerprint"] != fingerprint:
            raise Conflict(
                "idempotency key reused for a different request",
                field="--idempotency-key",
                hint="use a new key per intended change",
            )
        if existing["outcome_json"]:
            stored = json.loads(existing["outcome_json"])
            stored["replay"] = True
            return stored
        raise Conflict(
            "this request is already in flight",
            field="--idempotency-key",
            hint="retry after the first attempt records its outcome",
        )
    conn.execute(
        "INSERT INTO idempotency (key, command, fingerprint, outcome_json, created_at)"
        " VALUES (?, ?, ?, NULL, ?)",
        (key, command, fingerprint, models.now_iso()),
    )
    result = action()
    conn.execute(
        "UPDATE idempotency SET outcome_json = ? WHERE key = ?",
        (json.dumps(result, sort_keys=True, default=str), key),
    )
    return result


def cmd_doctor(ctx):
    warnings = []
    root = ctx.ws.root
    exists = ctx.ws.exists()
    writable = False
    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / ".write-probe"
        probe.write_text("", encoding="utf-8")
        probe.unlink()
        writable = True
    except OSError as exc:
        warnings.append(f"workspace is not writable: {exc}")

    version = sys.version_info
    if version < (3, 11):
        warnings.append(
            f"python {platform.python_version()} is below the supported 3.11 minimum; "
            "the runtime may fail on this interpreter"
        )

    schema = 0
    if exists:
        conn = db.connect(ctx.ws.db_path)
        try:
            schema = db.schema_version(conn)
            try:
                pending = len(migrations.pending(conn))
            except AcqError:
                pending = 0
                warnings.append(
                    f"migration files are missing from this install ({migrations.migrations_dir()})"
                )
        finally:
            conn.close()
        if pending:
            warnings.append(f"{pending} migration(s) pending; run acq migrate")
        if schema == 0:
            warnings.append("schema is empty; run acq init")
    else:
        warnings.append("workspace is not initialised; run acq init")

    registered = adapter_registry.registry()
    return {
        "ok": True,
        "acq": __version__,
        "runtime": {
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "supported_python": ">=3.11",
        },
        "workspace": {
            "root": str(root),
            "exists": exists,
            "writable": writable,
            "db": str(ctx.ws.db_path),
            "schema_version": schema,
        },
        "capabilities": {
            "network": "host-dependent",
            "host_support": "unverified",
            "email_send": sorted(registered),
            "email_read": list(inbox.READ_ADAPTERS),
            "calendar": ["ics"],
            "adapters": {
                name: {"registered": True, "network": getattr(cls, "requires_network", False)}
                for name, cls in sorted(registered.items())
            },
            "google_maps_adapter": "google_maps" in registered,
        },
        "config": ctx.ws.load_config(),
        "warnings": warnings,
    }


def cmd_init(ctx):
    existed = ctx.ws.exists()
    ctx.ws.ensure_dirs()
    if not ctx.ws.config_path.exists():
        ctx.ws.write_config(config.DEFAULT_CONFIG)
    conn = db.connect(ctx.ws.db_path)
    try:
        applied = migrations.apply_pending(conn, ctx.ws.db_path, ctx.ws.root / "backups")
        schema = db.schema_version(conn)
    finally:
        conn.close()
    try:
        os.chmod(ctx.ws.db_path, 0o600)
    except OSError:
        pass
    return {
        "ok": True,
        "created": not existed,
        "root": str(ctx.ws.root),
        "db": str(ctx.ws.db_path),
        "schema_version": schema,
        "migrations_applied": applied,
    }


def cmd_status(ctx):
    conn = ctx.conn
    stages = conn.execute(
        "SELECT stage, COUNT(*) AS n FROM opportunities GROUP BY stage ORDER BY stage"
    ).fetchall()
    messages = conn.execute(
        "SELECT status, COUNT(*) AS n FROM messages GROUP BY status ORDER BY status"
    ).fetchall()
    last = conn.execute(
        "SELECT action, created_at FROM audit_log ORDER BY created_at DESC, id DESC LIMIT 1"
    ).fetchone()
    return {
        "ok": True,
        "workspace": str(ctx.ws.root),
        "schema_version": db.schema_version(conn),
        "campaigns": conn.execute("SELECT COUNT(*) AS n FROM campaigns").fetchone()["n"],
        "businesses": conn.execute("SELECT COUNT(*) AS n FROM businesses").fetchone()["n"],
        "needs_review": conn.execute(
            "SELECT COUNT(*) AS n FROM businesses WHERE status = 'needs_review'"
        ).fetchone()["n"],
        "stages": {row["stage"]: row["n"] for row in stages},
        "messages": {row["status"]: row["n"] for row in messages},
        "unresolved_sends": conn.execute(
            "SELECT COUNT(*) AS n FROM messages WHERE status IN ('QUEUED', 'UNKNOWN')"
        ).fetchone()["n"],
        "suppressions": conn.execute("SELECT COUNT(*) AS n FROM suppressions").fetchone()["n"],
        "replies_unclassified": conn.execute(
            "SELECT COUNT(*) AS n FROM replies WHERE classification IS NULL"
        ).fetchone()["n"],
        "inbox_unmatched": conn.execute(
            "SELECT COUNT(*) AS n FROM inbox_messages WHERE reply_id IS NULL"
        ).fetchone()["n"],
        "followups_due": conn.execute(
            "SELECT COUNT(*) AS n FROM followups WHERE status IN ('pending', 'ready')"
            " AND due_at <= ?",
            (models.now_iso(),),
        ).fetchone()["n"],
        "jobs_due": conn.execute(
            "SELECT COUNT(*) AS n FROM jobs WHERE status = 'pending' AND due_at <= ?",
            (models.now_iso(),),
        ).fetchone()["n"],
        "last_audit": (dict(last) if last else None),
    }


def cmd_migrate(ctx):
    applied = migrations.apply_pending(ctx.conn, ctx.ws.db_path, ctx.ws.root / "backups")
    return {
        "ok": True,
        "applied": applied,
        "schema_version": db.schema_version(ctx.conn),
    }


def cmd_backup(ctx):
    out_dir = ctx.args.out or str(ctx.ws.root / "backups")
    path = migrations.snapshot(ctx.ws.db_path, out_dir, prefix="backup")
    digest = migrations.check_backup(path)
    sidecar = path.with_suffix(path.suffix + ".sha256")
    sidecar.write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    return {"ok": True, "path": str(path), "sha256": digest}


def cmd_restore(ctx):
    target = ctx.ws.db_path
    migrations.check_backup(ctx.args.source)
    migrations.copy_backup(ctx.args.source, target)
    conn = db.connect(target)
    try:
        version = db.schema_version(conn)
    finally:
        conn.close()
    return {"ok": True, "restored_from": ctx.args.source, "db": str(target), "schema_version": version}


def cmd_export(ctx):
    campaign = models.fetch(ctx.conn, "campaigns", ctx.args.campaign, "campaign", field="--campaign")
    out_dir = ctx.args.out or str(ctx.ws.root / "exports")
    paths = export.export(ctx.conn, campaign, out_dir)
    audit.record(
        ctx.conn,
        "export.write",
        "campaign",
        campaign["id"],
        {"leads": paths["leads"], "provenance": paths["provenance"]},
    )
    return {"ok": True, "campaign_id": campaign["id"], **paths}


def cmd_audit(ctx):
    return {"ok": True, "events": audit.tail(ctx.conn, ctx.args.limit)}


def cmd_campaign(ctx):
    conn = ctx.conn
    if ctx.args.action == "create":
        data = {
            "niche": ctx.args.niche,
            "location": ctx.args.location,
            "name": ctx.args.name,
            "offer_summary": ctx.args.offer_summary,
            "jurisdiction": ctx.args.jurisdiction,
            "sender_identity": ctx.args.sender_identity,
            "sender_address": ctx.args.sender_address,
            "opt_out": ctx.args.opt_out,
            "lawful_basis": ctx.args.lawful_basis,
            "retention": ctx.args.retention,
            "follow_up_limit": ctx.args.follow_up_limit,
        }
        fingerprint = jsonio.sha256_text(json.dumps(data, sort_keys=True))
        with db.transaction(conn):
            campaign = _idempotent(
                conn,
                getattr(ctx.args, "idempotency_key", None),
                "campaign.create",
                fingerprint,
                lambda: models.create_campaign(conn, data),
            )
        return {"ok": True, "campaign": campaign}

    if ctx.args.action == "list":
        rows = conn.execute("SELECT * FROM campaigns ORDER BY created_at DESC").fetchall()
        return {"ok": True, "campaigns": [dict(row) for row in rows]}

    campaign = models.fetch(conn, "campaigns", ctx.args.id, "campaign", field="--id")
    return {"ok": True, "campaign": dict(campaign)}


def _import_records(ctx, records):
    conn = ctx.conn
    campaign = models.fetch(conn, "campaigns", ctx.args.campaign, "campaign", field="--campaign")
    source_id = models.add_source(
        conn,
        {
            "source_type": getattr(ctx.args, "source_type", None) or "user_dataset",
            "source_url": getattr(ctx.args, "source_url", None),
            "provider": getattr(ctx.args, "provider", None),
            "license": getattr(ctx.args, "license", None),
        },
    )
    summary = {"created": 0, "existing": 0, "needs_review": 0, "results": []}
    for record in records:
        normalized = importers.normalize_record(record)
        result = models.upsert_business(conn, normalized, source_id, campaign_id=campaign["id"])
        summary[result["outcome"]] += 1
        summary["results"].append(result)
    audit.record(
        conn,
        "leads.import",
        "campaign",
        campaign["id"],
        {key: summary[key] for key in ("created", "existing", "needs_review")},
    )
    return {"ok": True, "campaign_id": campaign["id"], "source_id": source_id, **summary}


def cmd_leads(ctx):
    conn = ctx.conn
    action = ctx.args.action

    if action == "add":
        record = jsonio.load_record(ctx.args.json_file)
        with db.transaction(conn):
            result = _idempotent(
                conn,
                ctx.args.idempotency_key,
                "leads.add",
                jsonio.sha256_text(json.dumps(record, sort_keys=True)),
                lambda: _import_records(ctx, [record]),
            )
        return result

    if action in ("import-csv", "import-json"):
        if action == "import-csv":
            records = importers.parse_csv(ctx.args.path)
        else:
            records = jsonio.load_records(ctx.args.path)
        with db.transaction(conn):
            result = _idempotent(
                conn,
                getattr(ctx.args, "idempotency_key", None),
                "leads." + action,
                jsonio.sha256_text(
                    json.dumps(
                        {"path": ctx.args.path, "campaign": ctx.args.campaign}, sort_keys=True
                    )
                ),
                lambda: _import_records(ctx, records),
            )
        return result

    if action == "import-sent-history":
        campaign = models.fetch(conn, "campaigns", ctx.args.campaign, "campaign", field="--campaign")
        fingerprint = jsonio.sha256_text(
            json.dumps({"mbox": ctx.args.mbox, "campaign": campaign["id"]}, sort_keys=True)
        )
        with db.transaction(conn):
            return _idempotent(
                conn,
                ctx.args.idempotency_key,
                "leads.import-sent-history",
                fingerprint,
                lambda: history.import_sent(
                    conn, ctx.args.mbox, campaign, limit=ctx.args.limit
                ),
            )

    if action == "list":
        campaign = models.fetch(conn, "campaigns", ctx.args.campaign, "campaign", field="--campaign")
        query = (
            "SELECT b.id AS business_id, b.canonical_name AS business_name, b.locality, b.status,"
            " o.id AS opportunity_id, o.stage, s.score, s.confidence"
            " FROM businesses b JOIN opportunities o ON o.business_id = b.id"
            " LEFT JOIN lead_scores s ON s.business_id = b.id AND s.campaign_id = o.campaign_id"
            " WHERE o.campaign_id = ?"
        )
        params = [campaign["id"]]
        if ctx.args.stage:
            query += " AND o.stage = ?"
            params.append(ctx.args.stage)
        query += " ORDER BY COALESCE(s.score, 0) DESC, b.canonical_name LIMIT ?"
        params.append(ctx.args.limit)
        rows = [dict(row) for row in conn.execute(query, params).fetchall()]

        detail = None
        if ctx.args.business:
            business = models.fetch(
                conn, "businesses", ctx.args.business, "business", field="--business"
            )
            evidence = conn.execute(
                "SELECT id, field_name, value_json, confidence, observed_at, source_id"
                " FROM business_evidence WHERE business_id = ? ORDER BY observed_at",
                (business["id"],),
            ).fetchall()
            hypotheses = conn.execute(
                "SELECT id, text, basis_json, confidence FROM hypotheses WHERE business_id = ?",
                (business["id"],),
            ).fetchall()
            detail = {
                "business": dict(business),
                "evidence": [dict(row) for row in evidence],
                "hypotheses": [dict(row) for row in hypotheses],
            }
        return {"ok": True, "campaign_id": campaign["id"], "leads": rows, "detail": detail}

    if action == "dedupe":
        review = conn.execute(
            "SELECT id AS business_id, canonical_name AS business_name, review_reason"
            " FROM businesses WHERE status = 'needs_review'"
        ).fetchall()
        return {
            "ok": True,
            "needs_review": [dict(row) for row in review],
            "note": "probable matches are never merged automatically",
        }

    if action == "score":
        campaign = models.fetch(conn, "campaigns", ctx.args.campaign, "campaign", field="--campaign")
        with db.transaction(conn):
            results = models.recalc_scores(conn, campaign)
            audit.record(
                conn,
                "leads.score",
                "campaign",
                campaign["id"],
                {"scored": len(results)},
            )
        return {"ok": True, "campaign_id": campaign["id"], "leads": results}

    raise UsageError("unknown leads action")


def cmd_research(ctx):
    conn = ctx.conn
    data = {
        "claim": ctx.args.claim,
        "type": ctx.args.type,
        "field": ctx.args.field,
        "basis": ctx.args.basis,
        "confidence": ctx.args.confidence,
        "source_url": ctx.args.source_url,
        "source_type": ctx.args.source_type,
        "observed_at": ctx.args.observed_at,
    }
    with db.transaction(conn):
        result = _idempotent(
            conn,
            ctx.args.idempotency_key,
            "research.add",
            jsonio.sha256_text(json.dumps({"business": ctx.args.business, **data}, sort_keys=True)),
            lambda: models.add_evidence(conn, ctx.args.business, data),
        )
    return {"ok": True, **result}


def cmd_contact(ctx):
    conn = ctx.conn
    source_id = models.add_source(
        conn,
        {
            "source_type": ctx.args.source_type,
            "source_url": ctx.args.source_url,
        },
    )
    data = {
        "email": ctx.args.email,
        "name": ctx.args.name,
        "role": ctx.args.role,
        "verification_status": ctx.args.verification,
        "pattern_note": ctx.args.pattern_note,
    }
    with db.transaction(conn):
        result = _idempotent(
            conn,
            ctx.args.idempotency_key,
            "contact.add",
            jsonio.sha256_text(
                json.dumps(
                    {"business": ctx.args.business, **data, "source_id": source_id}, sort_keys=True
                )
            ),
            lambda: models.add_contact(conn, ctx.args.business, data, source_id),
        )
    return {"ok": True, "contact": result}


def cmd_outreach(ctx):
    conn = ctx.conn
    action = ctx.args.action

    if action == "draft-record":
        data = {
            "opportunity_id": ctx.args.opportunity,
            "contact_id": ctx.args.contact,
            "subject": ctx.args.subject,
            "body": _body(ctx.args),
            "evidence_ids": ctx.args.evidence,
            "draft_id": ctx.args.draft,
        }
        with db.transaction(conn):
            draft = models.record_draft(conn, data)
        return {"ok": True, "draft": draft}

    if action == "approve":
        draft = models.fetch(conn, "message_drafts", ctx.args.draft, "draft", field="--draft")
        with db.transaction(conn):
            approval = models.approve_draft(
                conn,
                draft,
                ctx.args.by or "unknown",
                accept_inferred=ctx.args.accept_inferred,
                config=ctx.config,
            )
        return {"ok": True, "approval": approval}

    if action == "send":
        adapter_name = ctx.args.adapter or ctx.config.get("email_send_adapter") or "filesystem"
        if ctx.args.dry_run:
            pre = models.preflight(conn, ctx.args.draft, ctx.config)
            return {
                "ok": True,
                "dry_run": True,
                "would_send": {key: pre["payload"][key] for key in ("to", "subject", "from")},
                "checks": pre["checks"],
                "note": "dry run performed every check and wrote nothing",
            }
        adapter = adapter_registry.get(adapter_name, ctx.ws.root)
        with db.transaction(conn):
            claim = models.claim_send(
                conn,
                ctx.args.draft,
                adapter_name,
                ctx.args.idempotency_key,
                ctx.config,
            )
        if claim.get("replay"):
            return {"ok": True, **claim["outcome"], "replay": True}

        try:
            result = adapter.send(claim["payload"]).as_dict()
        except Exception as exc:  # adapter boundary: record, never re-send
            result = {"status": "UNKNOWN", "error": str(exc), "detail": {}}

        with db.transaction(conn):
            outcome = models.finalize_send(
                conn, claim["message_id"], ctx.args.idempotency_key, result
            )
        return {"ok": True, "checks": claim["checks"], **outcome}

    if action == "reconcile":
        if ctx.args.message:
            if not ctx.args.outcome:
                raise UsageError(
                    "reconcile needs --outcome accepted or failed",
                    field="--outcome",
                    hint="only you can decide what happened to an ambiguous send",
                )
            if not ctx.args.note:
                raise UsageError(
                    "reconcile needs --note explaining how you verified the outcome",
                    field="--note",
                )
            message = models.fetch(conn, "messages", ctx.args.message, "message", field="--message")
            if message["status"] not in ("QUEUED", "UNKNOWN"):
                raise Conflict(
                    f"message is already resolved as {message['status']}",
                    field="--message",
                    hint="reconcile only touches QUEUED or UNKNOWN sends",
                )
            status = "ACCEPTED" if ctx.args.outcome == "accepted" else "FAILED"
            with db.transaction(conn):
                audit.record(
                    conn,
                    "message.reconcile",
                    "message",
                    message["id"],
                    {"status": status, "note": ctx.args.note},
                )
                conn.execute(
                    "UPDATE messages SET status = ?, resolved_at = ? WHERE id = ?",
                    (status, models.now_iso(), message["id"]),
                )
                if status == "ACCEPTED":
                    from . import state_machine

                    state_machine.advance_if_ahead(
                        conn, message["opportunity_id"], "CONTACTED", reason="reconciled by operator"
                    )
            return {"ok": True, "message_id": message["id"], "status": status}

        rows = conn.execute(
            "SELECT id, draft_id, status, queued_at, error FROM messages"
            " WHERE status IN ('QUEUED', 'UNKNOWN') ORDER BY queued_at"
        ).fetchall()
        return {
            "ok": True,
            "unresolved": [dict(row) for row in rows],
            "note": "resolve each with --message and --outcome; reconcile never sends",
        }

    raise UsageError("unknown outreach action")


def cmd_inbox(ctx):
    campaign = None
    if ctx.args.campaign:
        campaign = models.fetch(
            ctx.conn, "campaigns", ctx.args.campaign, "campaign", field="--campaign"
        )
    with db.transaction(ctx.conn):
        return inbox.sync(ctx.conn, ctx.args.mbox, ctx.ws.root, campaign=campaign)


def cmd_replies(ctx):
    conn = ctx.conn
    if ctx.args.action == "classify":
        with db.transaction(conn):
            result = replies.classify(
                conn,
                ctx.args.reply,
                ctx.args.classification,
                note=ctx.args.note,
                confidence=ctx.args.confidence,
                reclassify=ctx.args.reclassify,
            )
        return {"ok": True, **result}

    campaign_id = None
    if ctx.args.campaign:
        campaign_id = models.fetch(
            conn, "campaigns", ctx.args.campaign, "campaign", field="--campaign"
        )["id"]
    if ctx.args.opportunity:
        models.fetch(conn, "opportunities", ctx.args.opportunity, "opportunity", field="--opportunity")
    result = replies.listing(
        conn,
        campaign_id=campaign_id,
        opportunity_id=ctx.args.opportunity,
        classification=ctx.args.classification,
        unclassified=ctx.args.unclassified,
        include_unmatched=ctx.args.unmatched,
        limit=ctx.args.limit,
    )
    return {"ok": True, **result}


def cmd_followups(ctx):
    conn = ctx.conn
    if ctx.args.action == "create":
        with db.transaction(conn):
            followup = followups.create(
                conn,
                ctx.args.opportunity,
                draft_id=ctx.args.draft,
                delay_hours=ctx.args.delay_hours,
                due_at=ctx.args.due_at,
                config=ctx.config,
            )
        return {"ok": True, "followup": followup}

    campaign_id = None
    if ctx.args.campaign:
        campaign_id = models.fetch(
            conn, "campaigns", ctx.args.campaign, "campaign", field="--campaign"
        )["id"]
    rows = followups.due(
        conn,
        campaign_id=campaign_id,
        include_future=ctx.args.all,
        limit=ctx.args.limit,
    )
    return {"ok": True, "count": len(rows), "followups": rows}


def cmd_jobs(ctx):
    if ctx.args.action == "due":
        return {"ok": True, **jobs.due(ctx.conn)}
    return jobs.run(
        ctx.conn,
        limit=ctx.args.limit,
        job_type=ctx.args.type,
        dry_run=ctx.args.dry_run,
        config=ctx.config,
    )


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


def cmd_opportunities(ctx):
    conn = ctx.conn
    if ctx.args.action == "show":
        return {"ok": True, **models.opportunity_detail(conn, ctx.args.id)}

    opportunity = models.fetch(conn, "opportunities", ctx.args.id, "opportunity", field="--id")
    evidence = list(ctx.args.evidence or [])
    _check_evidence(conn, opportunity, evidence)

    if ctx.args.action in ("win", "lose"):
        outcome = "WON" if ctx.args.action == "win" else "LOST"
        with db.transaction(conn):
            stage = state_machine.transition(
                conn,
                opportunity["id"],
                outcome,
                reason=ctx.args.reason,
                evidence_ids=evidence or None,
            )
            if outcome == "WON" and getattr(ctx.args, "value", None) is not None:
                conn.execute(
                    "UPDATE opportunities SET value_estimate = ?, updated_at = ? WHERE id = ?",
                    (ctx.args.value, models.now_iso(), opportunity["id"]),
                )
            closed = proposals.close(conn, opportunity["id"], outcome)
        return {
            "ok": True,
            "opportunity_id": opportunity["id"],
            "stage": stage,
            "value_estimate": getattr(ctx.args, "value", None),
            "proposals_closed": closed,
        }

    with db.transaction(conn):
        stage = state_machine.transition(
            conn,
            opportunity["id"],
            ctx.args.stage,
            reason=ctx.args.reason,
            evidence_ids=evidence or None,
        )
    return {"ok": True, "opportunity_id": opportunity["id"], "stage": stage}


def cmd_meetings(ctx):
    conn = ctx.conn
    if ctx.args.action == "create":
        with db.transaction(conn):
            meeting = meetings.create(
                conn,
                ctx.args.opportunity,
                ctx.ws.root,
                ctx.args.start,
                ends_at=ctx.args.end,
                duration_minutes=ctx.args.duration_minutes,
                timezone_name=ctx.args.timezone,
                attendees=ctx.args.attendee,
                title=ctx.args.title,
                location=ctx.args.location,
                notes=ctx.args.notes,
                evidence_ids=ctx.args.evidence or None,
            )
        return {"ok": True, "meeting": meeting}

    if ctx.args.action == "cancel":
        with db.transaction(conn):
            meeting = meetings.cancel(conn, ctx.args.meeting, reason=ctx.args.reason)
        return {"ok": True, "meeting": meeting}

    campaign_id = None
    if ctx.args.campaign:
        campaign_id = models.fetch(
            conn, "campaigns", ctx.args.campaign, "campaign", field="--campaign"
        )["id"]
    if ctx.args.opportunity:
        models.fetch(conn, "opportunities", ctx.args.opportunity, "opportunity", field="--opportunity")
    rows = meetings.listing(
        conn,
        campaign_id=campaign_id,
        opportunity_id=ctx.args.opportunity,
        limit=ctx.args.limit,
    )
    return {"ok": True, "count": len(rows), "meetings": rows}


def cmd_proposals(ctx):
    conn = ctx.conn
    action = ctx.args.action
    if action in ("create", "revise"):
        with db.transaction(conn):
            if action == "create":
                proposal = proposals.create(
                    conn,
                    ctx.args.opportunity,
                    ctx.args.file,
                    ctx.ws.root,
                    amount=ctx.args.amount,
                    terms_summary=ctx.args.terms_summary,
                )
            else:
                proposal = proposals.revise(
                    conn,
                    ctx.args.proposal,
                    ctx.args.file,
                    ctx.ws.root,
                    amount=ctx.args.amount,
                    terms_summary=ctx.args.terms_summary,
                )
        return {"ok": True, "proposal": proposal}

    if action == "mark-sent":
        with db.transaction(conn):
            proposal = proposals.mark_sent(
                conn, ctx.args.proposal, approval_id=ctx.args.approval, message_id=ctx.args.message
            )
        return {"ok": True, "proposal": proposal}

    campaign_id = None
    if ctx.args.campaign:
        campaign_id = models.fetch(
            conn, "campaigns", ctx.args.campaign, "campaign", field="--campaign"
        )["id"]
    if ctx.args.opportunity:
        models.fetch(conn, "opportunities", ctx.args.opportunity, "opportunity", field="--opportunity")
    rows = proposals.listing(
        conn,
        opportunity_id=ctx.args.opportunity,
        campaign_id=campaign_id,
        limit=ctx.args.limit,
    )
    return {"ok": True, "count": len(rows), "proposals": rows}


def cmd_suppress(ctx):
    with db.transaction(ctx.conn):
        result = suppressions.add(
            ctx.conn,
            ctx.args.destination,
            scope=ctx.args.scope,
            reason=ctx.args.reason,
            source=ctx.args.source,
        )
    return {"ok": True, "suppression": result}


HANDLERS = {
    "doctor": cmd_doctor,
    "init": cmd_init,
    "status": cmd_status,
    "migrate": cmd_migrate,
    "backup": cmd_backup,
    "restore": cmd_restore,
    "export": cmd_export,
    "audit": cmd_audit,
    "campaign": cmd_campaign,
    "leads": cmd_leads,
    "research": cmd_research,
    "contact": cmd_contact,
    "outreach": cmd_outreach,
    "inbox": cmd_inbox,
    "replies": cmd_replies,
    "followups": cmd_followups,
    "jobs": cmd_jobs,
    "opportunities": cmd_opportunities,
    "meetings": cmd_meetings,
    "proposals": cmd_proposals,
    "suppress": cmd_suppress,
}


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    ws = config.Workspace(getattr(args, "home", None))
    json_mode = bool(getattr(args, "json", False))
    conn = None
    try:
        if args.command in NEEDS_DB:
            if not ws.exists():
                raise PreconditionDenied(
                    "workspace is not initialised",
                    hint=f"no database at {ws.db_path}",
                    next_command="acq init",
                )
            conn = db.connect(ws.db_path)
        ctx = SimpleNamespace(
            args=args,
            ws=ws,
            conn=conn,
            config=ws.load_config(),
            json_mode=json_mode,
        )
        result = HANDLERS[args.command](ctx)
        jsonio.emit(result, json_mode)
        return 0
    except AcqError as exc:
        payload = exc.to_dict()
        if json_mode:
            jsonio.emit(payload, True)
        else:
            jsonio.write_err(f"error: {exc.message}")
            if exc.field:
                jsonio.write_err(f"  field: {exc.field}")
            if exc.hint:
                jsonio.write_err(f"  hint: {exc.hint}")
            if exc.next_command:
                jsonio.write_err(f"  next: {exc.next_command}")
        return exc.exit_code
    except sqlite3.Error as exc:
        payload = AcqError(f"database error: {exc}", hint="run acq doctor").to_dict()
        payload["error"]["code"] = "internal"
        if json_mode:
            jsonio.emit(payload, True)
        else:
            jsonio.write_err(f"error: database error: {exc}")
        return 70
    except Exception as exc:  # keep the CLI contract even for unexpected faults
        payload = AcqError(str(exc)).to_dict()
        if json_mode:
            jsonio.emit(payload, True)
        else:
            jsonio.write_err(f"error: {exc}")
        return 70
    finally:
        if conn is not None:
            conn.close()
