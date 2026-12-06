"""Domain operations shared by the CLI.

This module owns the ordering that the invariants depend on: matching before
inserting a business, approval hashes over the exact draft content, and the send
claim that is committed before any adapter is called.
"""

import json
from datetime import datetime, timezone

from . import audit, dedupe, ids, scoring, state_machine, suppressions
from .errors import Conflict, NotFound, PreconditionDenied, UsageError
from .jsonio import sha256_text


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def as_dict(row):
    return dict(row) if row is not None else None


def fetch(conn, table, row_id, label, field="--id"):
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        raise NotFound(f"{label} not found: {row_id}", field=field)
    return row


def create_campaign(conn, data, actor="cli"):
    niche = (data.get("niche") or "").strip()
    location = (data.get("location") or data.get("location_query") or "").strip()
    if not niche:
        raise UsageError("campaign needs a niche", field="--niche", hint="e.g. --niche 'dental clinic'")
    if not location:
        raise UsageError(
            "campaign needs a location",
            field="--location",
            hint="e.g. --location 'Cebu City'",
        )
    name = (data.get("name") or f"{niche} in {location}").strip()
    campaign_id = ids.new_id("cmp")
    stamp = now_iso()
    conn.execute(
        "INSERT INTO campaigns (id, name, niche, location_query, offer_summary, target_jurisdiction,"
        " sender_identity, sender_postal_address, opt_out_mechanism, lawful_basis_note,"
        " retention_policy, follow_up_limit, status, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
        (
            campaign_id,
            name,
            niche,
            location,
            data.get("offer_summary"),
            data.get("jurisdiction"),
            data.get("sender_identity"),
            data.get("sender_address"),
            data.get("opt_out"),
            data.get("lawful_basis"),
            data.get("retention"),
            data.get("follow_up_limit"),
            stamp,
            stamp,
        ),
    )
    audit.record(conn, "campaign.create", "campaign", campaign_id, {"name": name}, actor=actor)
    return as_dict(fetch(conn, "campaigns", campaign_id, "campaign"))


def add_source(conn, data, default_type="manual"):
    source_id = ids.new_id("src")
    conn.execute(
        "INSERT INTO sources (id, source_type, source_url, provider, license, rights_note,"
        " retrieved_at, content_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            source_id,
            data.get("source_type") or default_type,
            data.get("source_url"),
            data.get("provider"),
            data.get("license"),
            data.get("rights_note"),
            data.get("retrieved_at") or now_iso(),
            data.get("content_hash"),
        ),
    )
    return source_id


def _business_fields(lead):
    return {
        "name": lead.get("name") or lead.get("business_name"),
        "domain": lead.get("domain") or lead.get("website"),
        "phone": lead.get("phone"),
        "street_address": lead.get("street_address") or lead.get("address"),
        "locality": lead.get("locality") or lead.get("city"),
        "region": lead.get("region"),
        "country_code": lead.get("country_code"),
    }


def upsert_business(conn, lead, source_id, actor="cli", campaign_id=None):
    fields = _business_fields(lead)
    if not fields["name"]:
        raise UsageError("lead needs a name", field="name", hint="business_name or name")
    candidate = {
        "name": fields["name"],
        "normalized_name": dedupe.normalize_name(fields["name"]),
        "normalized_domain": dedupe.normalize_domain(fields["domain"]),
        "normalized_phone": dedupe.normalize_phone(fields["phone"]),
        "street_address": fields["street_address"],
        "locality": fields["locality"],
        "external_id": lead.get("external_id"),
        "adapter": lead.get("adapter") or "manual",
    }
    matched = dedupe.match(conn, candidate)

    if matched and matched.get("business_id"):
        business_id = matched["business_id"]
        outcome = "existing"
        alias = fields["name"].strip()
        conn.execute(
            "INSERT OR IGNORE INTO business_aliases (business_id, alias, source_id) VALUES (?, ?, ?)",
            (business_id, alias, source_id),
        )
    else:
        business_id = ids.new_id("biz")
        status = "needs_review" if matched and matched.get("needs_review") else "active"
        review_reason = matched.get("needs_review") if matched else None
        stamp = now_iso()
        conn.execute(
            "INSERT INTO businesses (id, canonical_name, normalized_name, domain, normalized_domain,"
            " phone, normalized_phone, street_address, locality, region, country_code, status,"
            " review_reason, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                business_id,
                fields["name"].strip(),
                candidate["normalized_name"],
                fields["domain"],
                candidate["normalized_domain"],
                fields["phone"],
                candidate["normalized_phone"],
                fields["street_address"],
                fields["locality"],
                fields["region"],
                fields["country_code"],
                status,
                review_reason,
                stamp,
                stamp,
            ),
        )
        outcome = "needs_review" if status == "needs_review" else "created"
        audit.record(
            conn,
            "business.create",
            "business",
            business_id,
            {"name": fields["name"], "outcome": outcome, "review_reason": review_reason},
            actor=actor,
        )

    for field_name, value in (
        ("name", fields["name"]),
        ("domain", candidate["normalized_domain"]),
        ("phone", fields["phone"]),
        ("address", fields["street_address"]),
        ("locality", fields["locality"]),
        ("region", fields["region"]),
    ):
        if not value:
            continue
        conn.execute(
            "INSERT INTO business_evidence (id, business_id, source_id, field_name, value_json,"
            " confidence, observed_at, created_at) VALUES (?, ?, ?, ?, ?, 1.0, ?, ?)",
            (
                ids.new_id("ev"),
                business_id,
                source_id,
                field_name,
                json.dumps(value),
                now_iso(),
                now_iso(),
            ),
        )

    if lead.get("external_id"):
        conn.execute(
            "INSERT OR IGNORE INTO external_ids (entity_type, entity_id, adapter, external_id)"
            " VALUES ('business', ?, ?, ?)",
            (business_id, lead.get("adapter") or "manual", lead["external_id"]),
        )

    contact = None
    if lead.get("email"):
        contact = add_contact(
            conn,
            business_id,
            {
                "email": lead["email"],
                "name": lead.get("contact_name"),
                "role": lead.get("contact_role"),
                "verification_status": lead.get("contact_verification") or "verified",
            },
            source_id,
            actor=actor,
        )

    opportunity = None
    if campaign_id:
        opportunity = ensure_opportunity(conn, business_id, campaign_id, actor=actor)
        if contact:
            state_machine.advance_if_ahead(
                conn, opportunity["id"], "CONTACTABLE", reason="verified contact on file", actor=actor
            )

    return {
        "business_id": business_id,
        "outcome": outcome,
        "review_reason": matched.get("needs_review") if matched else None,
        "contact_id": contact["id"] if contact else None,
        "opportunity_id": opportunity["id"] if opportunity else None,
    }


def add_contact(conn, business_id, data, source_id, actor="cli"):
    fetch(conn, "businesses", business_id, "business", field="--business")
    email = suppressions.normalize_email(data.get("email"))
    if not email:
        raise UsageError("contact needs an email", field="--email")
    status = data.get("verification_status") or "verified"
    if status not in ("verified", "unverified_inference"):
        raise UsageError(
            "verification_status must be verified or unverified_inference",
            field="--verification",
            next_command="acq contact add --help",
        )
    if status == "unverified_inference" and not data.get("pattern_note"):
        raise UsageError(
            "an inferred address must record the pattern it came from",
            field="--pattern-note",
            hint="e.g. --pattern-note 'site lists firstname@domain pattern'",
        )
    existing = conn.execute(
        "SELECT * FROM contacts WHERE normalized_email = ?", (email,)
    ).fetchone()
    if existing is not None:
        if existing["business_id"] != business_id:
            raise PreconditionDenied(
                f"{email} is already recorded against another business",
                field="--email",
                hint="check the existing contact before adding a second business for it",
            )
        conn.execute(
            "UPDATE contacts SET name = COALESCE(?, name), role = COALESCE(?, role),"
            " verification_status = ?, source_id = ? WHERE id = ?",
            (data.get("name"), data.get("role"), status, source_id, existing["id"]),
        )
        return as_dict(fetch(conn, "contacts", existing["id"], "contact"))

    contact_id = ids.new_id("con")
    conn.execute(
        "INSERT INTO contacts (id, business_id, name, role, email, normalized_email, phone,"
        " channel, verification_status, source_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, 'email', ?, ?, ?)",
        (
            contact_id,
            business_id,
            data.get("name"),
            data.get("role"),
            email,
            email,
            data.get("phone"),
            status,
            source_id,
            now_iso(),
        ),
    )
    audit.record(
        conn,
        "contact.add",
        "contact",
        contact_id,
        {"business_id": business_id, "verification_status": status},
        actor=actor,
    )
    return as_dict(fetch(conn, "contacts", contact_id, "contact"))


def ensure_opportunity(conn, business_id, campaign_id, actor="cli"):
    existing = conn.execute(
        "SELECT * FROM opportunities WHERE business_id = ? AND campaign_id = ?",
        (business_id, campaign_id),
    ).fetchone()
    if existing:
        return as_dict(existing)
    opportunity_id = ids.new_id("opp")
    stamp = now_iso()
    conn.execute(
        "INSERT INTO opportunities (id, business_id, campaign_id, stage, stage_reason,"
        " created_at, updated_at) VALUES (?, ?, ?, 'DISCOVERED', 'created by discovery', ?, ?)",
        (opportunity_id, business_id, campaign_id, stamp, stamp),
    )
    audit.record(
        conn,
        "opportunity.create",
        "opportunity",
        opportunity_id,
        {"business_id": business_id, "campaign_id": campaign_id},
        actor=actor,
    )
    return as_dict(fetch(conn, "opportunities", opportunity_id, "opportunity"))


def add_evidence(conn, business_id, data, actor="cli"):
    business = fetch(conn, "businesses", business_id, "business", field="--business")
    claim = (data.get("claim") or "").strip()
    if not claim:
        raise UsageError("research needs a claim", field="--claim")
    source_id = data.get("source_id")
    if not source_id:
        source_id = add_source(
            conn,
            {
                "source_type": data.get("source_type") or "official_website",
                "source_url": data.get("source_url"),
                "provider": data.get("provider"),
                "license": data.get("license"),
                "rights_note": data.get("rights_note"),
            },
        )
    kind = data.get("type") or "fact"
    if kind == "hypothesis":
        basis = data.get("basis") or []
        if not basis:
            raise UsageError(
                "a hypothesis needs the evidence ids it rests on",
                field="--basis",
                hint="pass at least one ev_ id from acq leads list --json",
            )
        for evidence_id in basis:
            row = conn.execute(
                "SELECT id FROM business_evidence WHERE id = ? AND business_id = ?",
                (evidence_id, business_id),
            ).fetchone()
            if row is None:
                raise NotFound(
                    f"evidence {evidence_id} does not belong to this business",
                    field="--basis",
                )
        row_id = ids.new_id("hyp")
        conn.execute(
            "INSERT INTO hypotheses (id, business_id, text, basis_json, confidence, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                row_id,
                business_id,
                claim,
                json.dumps(basis),
                float(data.get("confidence", 0.5)),
                now_iso(),
            ),
        )
        audit.record(
            conn,
            "hypothesis.add",
            "business",
            business_id,
            {"hypothesis_id": row_id, "basis": basis},
            actor=actor,
        )
        return {"id": row_id, "type": "hypothesis", "business_id": business_id}

    row_id = ids.new_id("ev")
    conn.execute(
        "INSERT INTO business_evidence (id, business_id, source_id, field_name, value_json,"
        " confidence, observed_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            row_id,
            business_id,
            source_id,
            data.get("field") or "observation",
            json.dumps(claim),
            float(data.get("confidence", 1.0)),
            data.get("observed_at") or now_iso(),
            now_iso(),
        ),
    )
    audit.record(
        conn,
        "evidence.add",
        "business",
        business_id,
        {"evidence_id": row_id, "source_id": source_id},
        actor=actor,
    )
    opportunity = conn.execute(
        "SELECT id FROM opportunities WHERE business_id = ? ORDER BY created_at LIMIT 1",
        (business_id,),
    ).fetchone()
    if opportunity:
        state_machine.advance_if_ahead(
            conn, opportunity["id"], "RESEARCHED", reason="evidence recorded", actor=actor
        )
    return {
        "id": row_id,
        "type": "fact",
        "business_id": business["id"],
        "source_id": source_id,
    }


def draft_hash(subject, body, contact_id):
    return sha256_text(f"{contact_id}\n{subject}\n{body}")


def record_draft(conn, data, actor="cli"):
    opportunity_id = data.get("opportunity_id")
    contact_id = data.get("contact_id")
    if not opportunity_id:
        raise UsageError("draft needs an opportunity", field="--opportunity")
    if not contact_id:
        raise UsageError("draft needs a contact", field="--contact")
    subject = (data.get("subject") or "").strip()
    body = (data.get("body") or "").strip()
    if not subject or not body:
        raise UsageError("draft needs a subject and a body", field="--body")
    opportunity = fetch(conn, "opportunities", opportunity_id, "opportunity", field="--opportunity")
    contact = fetch(conn, "contacts", contact_id, "contact", field="--contact")
    if contact["business_id"] != opportunity["business_id"]:
        raise PreconditionDenied(
            "contact does not belong to this opportunity's business",
            field="--contact",
            hint="use a contact from the same business",
        )
    evidence_ids = data.get("evidence_ids") or []
    for evidence_id in evidence_ids:
        row = conn.execute(
            "SELECT id FROM business_evidence WHERE id = ? AND business_id = ?",
            (evidence_id, opportunity["business_id"]),
        ).fetchone()
        if row is None:
            raise NotFound(f"evidence {evidence_id} does not belong to this business", field="--evidence")

    content_hash = draft_hash(subject, body, contact_id)
    draft_id = data.get("draft_id")
    if draft_id:
        existing = fetch(conn, "message_drafts", draft_id, "draft", field="--draft")
        conn.execute(
            "UPDATE message_drafts SET subject = ?, body = ?, body_hash = ?, evidence_json = ?,"
            " updated_at = ? WHERE id = ?",
            (subject, body, content_hash, json.dumps(evidence_ids), now_iso(), draft_id),
        )
        conn.execute(
            "UPDATE approvals SET revoked_at = ? WHERE draft_id = ? AND revoked_at IS NULL",
            (now_iso(), draft_id),
        )
        audit.record(
            conn,
            "draft.update",
            "draft",
            draft_id,
            {"body_hash": content_hash, "previous_hash": existing["body_hash"]},
            actor=actor,
        )
        state_machine.advance_if_ahead(
            conn, opportunity_id, "DRAFT_READY", reason="draft edited", actor=actor
        )
    else:
        draft_id = ids.new_id("drf")
        stamp = now_iso()
        conn.execute(
            "INSERT INTO message_drafts (id, opportunity_id, contact_id, channel, subject, body,"
            " body_hash, evidence_json, created_at, updated_at)"
            " VALUES (?, ?, ?, 'email', ?, ?, ?, ?, ?, ?)",
            (
                draft_id,
                opportunity_id,
                contact_id,
                subject,
                body,
                content_hash,
                json.dumps(evidence_ids),
                stamp,
                stamp,
            ),
        )
        audit.record(
            conn,
            "draft.create",
            "draft",
            draft_id,
            {"opportunity_id": opportunity_id, "body_hash": content_hash},
            actor=actor,
        )
        state_machine.advance_if_ahead(
            conn, opportunity_id, "DRAFT_READY", reason="draft recorded", actor=actor
        )
    return as_dict(fetch(conn, "message_drafts", draft_id, "draft"))


def approve_draft(conn, draft, approved_by, accept_inferred=False, config=None, actor="cli"):
    config = config or {}
    contact = fetch(conn, "contacts", draft["contact_id"], "contact")
    if suppressions.is_suppressed(conn, contact["email"], contact["phone"])["suppressed"]:
        raise PreconditionDenied(
            "contact is on the suppression list; approval is pointless",
            field="--draft",
            hint="acq suppress lists suppressed destinations; do not contact this prospect",
        )
    if contact["verification_status"] == "unverified_inference":
        if not (accept_inferred and config.get("allow_guessed_contacts")):
            raise PreconditionDenied(
                "contact is an inferred address, not a verified one",
                field="--accept-inferred",
                hint="verify the address from a source, or pass --accept-inferred with "
                "allow_guessed_contacts enabled in config.json",
            )
    elif contact["verification_status"] != "verified":
        raise PreconditionDenied(
            f"contact verification state {contact['verification_status']} cannot be approved",
            field="--draft",
        )

    approval_id = ids.new_id("apr")
    conn.execute(
        "INSERT INTO approvals (id, draft_id, draft_hash, approved_by, accepted_inferred, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (
            approval_id,
            draft["id"],
            draft["body_hash"],
            approved_by,
            1 if accept_inferred else 0,
            now_iso(),
        ),
    )
    conn.execute(
        "UPDATE approvals SET revoked_at = ? WHERE draft_id = ? AND id != ? AND revoked_at IS NULL",
        (now_iso(), draft["id"], approval_id),
    )
    audit.record(
        conn,
        "draft.approve",
        "draft",
        draft["id"],
        {"approval_id": approval_id, "body_hash": draft["body_hash"], "by": approved_by},
        actor=actor,
    )
    state_machine.advance_if_ahead(
        conn, draft["opportunity_id"], "APPROVED_TO_SEND", reason="draft approved", actor=actor
    )
    return as_dict(fetch(conn, "approvals", approval_id, "approval"))


def build_payload(draft, contact, campaign):
    return {
        "from": campaign["sender_identity"],
        "to": contact["email"],
        "subject": draft["subject"],
        "body": draft["body"],
        "reply_to": campaign["opt_out_mechanism"],
        "campaign_id": campaign["id"],
        "draft_id": draft["id"],
        "contact_id": contact["id"],
        "body_hash": draft["body_hash"],
    }


def preflight(conn, draft_id, config):
    """Every blocking check, in order, with no writes."""
    from . import compliance

    draft = fetch(conn, "message_drafts", draft_id, "draft", field="--draft")
    contact = fetch(conn, "contacts", draft["contact_id"], "contact")
    opportunity = fetch(conn, "opportunities", draft["opportunity_id"], "opportunity")
    campaign = fetch(conn, "campaigns", opportunity["campaign_id"], "campaign")

    suppression = suppressions.is_suppressed(conn, contact["email"], contact["phone"])
    if suppression["suppressed"]:
        raise PreconditionDenied(
            "destination is suppressed",
            field="--draft",
            detail={"reason": suppression["reason"], "scope": suppression["scope"]},
            hint="remove the prospect from this campaign; do not send",
        )

    if not contact["source_id"]:
        raise PreconditionDenied(
            "contact has no source; provenance is required before outreach", field="--draft"
        )
    if contact["verification_status"] == "unverified_inference":
        inferred_ok = conn.execute(
            "SELECT id FROM approvals WHERE draft_id = ? AND draft_hash = ?"
            " AND accepted_inferred = 1 AND revoked_at IS NULL",
            (draft["id"], draft["body_hash"]),
        ).fetchone()
        if inferred_ok is None:
            raise PreconditionDenied(
                "inferred contact address was never accepted for this draft",
                field="--draft",
                hint="re-approve with --accept-inferred after verifying, or find a verified address",
            )
    elif contact["verification_status"] != "verified":
        raise PreconditionDenied(
            f"contact verification state {contact['verification_status']} cannot be sent to",
            field="--draft",
        )

    approval = conn.execute(
        "SELECT * FROM approvals WHERE draft_id = ? AND draft_hash = ? AND revoked_at IS NULL"
        " ORDER BY created_at DESC LIMIT 1",
        (draft["id"], draft["body_hash"]),
    ).fetchone()
    if approval is None:
        raise PreconditionDenied(
            "no approval matches this draft's current content",
            field="--draft",
            hint="run acq outreach approve, or re-approve after editing",
            next_command=f"acq outreach approve --draft {draft['id']}",
        )

    gate = compliance.check(campaign, config)
    if not gate["allowed"]:
        raise PreconditionDenied(
            "campaign is not send-ready",
            field="--campaign",
            hint="; ".join(gate["notes"]) or "fill the missing campaign fields",
            next_command=f"acq campaign show --id {campaign['id']}",
            detail=gate,
        )

    limit = campaign["follow_up_limit"]
    if limit is not None:
        sent_today = conn.execute(
            "SELECT COUNT(*) AS n FROM messages WHERE direction = 'outbound'"
            " AND status IN ('QUEUED', 'ACCEPTED') AND substr(created_at, 1, 10) = ?",
            (now_iso()[:10],),
        ).fetchone()["n"]
        if sent_today >= int(limit):
            raise PreconditionDenied(
                f"follow-up limit of {limit} sends per day reached",
                field="--campaign",
                hint="wait until tomorrow or raise follow_up_limit deliberately",
            )

    return {
        "draft": as_dict(draft),
        "contact": as_dict(contact),
        "opportunity": as_dict(opportunity),
        "campaign": as_dict(campaign),
        "approval": as_dict(approval),
        "payload": build_payload(draft, contact, campaign),
        "checks": [
            "suppression: clear",
            "contact verification: " + contact["verification_status"],
            "approval: matches draft hash",
            "compliance: campaign fields present",
            "follow-up limit: within budget",
        ],
    }


def send_fingerprint(draft, adapter_name):
    return sha256_text(f"{draft['id']}:{draft['body_hash']}:{adapter_name}")


def claim_send(conn, draft_id, adapter_name, idempotency_key, config, actor="cli"):
    """Transaction body. Commits a QUEUED message; the adapter runs after commit."""
    pre = preflight(conn, draft_id, config)
    draft = pre["draft"]
    fingerprint = send_fingerprint(draft, adapter_name)

    if idempotency_key:
        existing = conn.execute(
            "SELECT * FROM idempotency WHERE key = ?", (idempotency_key,)
        ).fetchone()
        if existing:
            if existing["fingerprint"] != fingerprint:
                raise Conflict(
                    "idempotency key reused for a different request",
                    field="--idempotency-key",
                    hint="use a new key per intended send",
                )
            if existing["outcome_json"]:
                return {"replay": True, "outcome": json.loads(existing["outcome_json"])}
            raise Conflict(
                "this send is already in flight",
                field="--idempotency-key",
                hint="wait for the in-flight attempt, then reconcile if it did not resolve",
                next_command="acq outreach reconcile --list",
            )
        conn.execute(
            "INSERT INTO idempotency (key, command, fingerprint, outcome_json, created_at)"
            " VALUES (?, 'outreach.send', ?, NULL, ?)",
            (idempotency_key, fingerprint, now_iso()),
        )

    message_id = ids.new_id("msg")
    send_token = ids.new_id("tok")
    conn.execute(
        "INSERT INTO messages (id, opportunity_id, draft_id, contact_id, channel, direction,"
        " subject, body_hash, status, send_token, queued_at, created_at)"
        " VALUES (?, ?, ?, ?, 'email', 'outbound', ?, ?, 'QUEUED', ?, ?, ?)",
        (
            message_id,
            draft["opportunity_id"],
            draft["id"],
            draft["contact_id"],
            draft["subject"],
            draft["body_hash"],
            send_token,
            now_iso(),
            now_iso(),
        ),
    )
    audit.record(
        conn,
        "message.queued",
        "message",
        message_id,
        {"draft_id": draft["id"], "adapter": adapter_name, "send_token": send_token},
        actor=actor,
    )
    return {
        "replay": False,
        "message_id": message_id,
        "send_token": send_token,
        "payload": pre["payload"],
        "contact": pre["contact"],
        "opportunity": pre["opportunity"],
        "checks": pre["checks"],
    }


def finalize_send(conn, message_id, idempotency_key, result, actor="cli"):
    """Second transaction: record the adapter outcome."""
    message = fetch(conn, "messages", message_id, "message")
    status = result.get("status") or "failed"
    conn.execute(
        "UPDATE messages SET status = ?, provider_id = ?, error = ?, resolved_at = ? WHERE id = ?",
        (
            status,
            result.get("provider_id"),
            result.get("error"),
            now_iso(),
            message_id,
        ),
    )
    outcome = {
        "message_id": message_id,
        "status": status,
        "provider_id": result.get("provider_id"),
        "detail": result.get("detail") or {},
    }
    if idempotency_key:
        conn.execute(
            "UPDATE idempotency SET outcome_json = ? WHERE key = ?",
            (json.dumps(outcome, sort_keys=True), idempotency_key),
        )
    audit.record(
        conn,
        "message.sent" if status == "ACCEPTED" else "message.failed",
        "message",
        message_id,
        outcome,
        actor=actor,
    )
    if status == "ACCEPTED":
        state_machine.advance_if_ahead(
            conn,
            message["opportunity_id"],
            "CONTACTED",
            reason="message accepted by adapter",
            actor=actor,
        )
    return outcome


def opportunity_detail(conn, opportunity_id):
    opportunity = fetch(conn, "opportunities", opportunity_id, "opportunity")
    business = fetch(conn, "businesses", opportunity["business_id"], "business")
    campaign = fetch(conn, "campaigns", opportunity["campaign_id"], "campaign")
    score = conn.execute(
        "SELECT score, confidence, components_json, computed_at FROM lead_scores"
        " WHERE business_id = ? AND campaign_id = ?",
        (business["id"], campaign["id"]),
    ).fetchone()
    return {
        "opportunity": as_dict(opportunity),
        "business": as_dict(business),
        "campaign": {
            key: campaign[key]
            for key in ("id", "name", "niche", "location_query", "follow_up_limit", "status")
        },
        "score": as_dict(score),
        "contacts": [
            dict(row)
            for row in conn.execute(
                "SELECT id, name, role, email, verification_status FROM contacts"
                " WHERE business_id = ? ORDER BY created_at",
                (business["id"],),
            ).fetchall()
        ],
        "drafts": [
            dict(row)
            for row in conn.execute(
                "SELECT id, subject, body_hash, created_at, updated_at FROM message_drafts"
                " WHERE opportunity_id = ? ORDER BY created_at",
                (opportunity["id"],),
            ).fetchall()
        ],
        "messages": [
            dict(row)
            for row in conn.execute(
                "SELECT id, subject, status, provider_id, queued_at, resolved_at FROM messages"
                " WHERE opportunity_id = ? ORDER BY created_at",
                (opportunity["id"],),
            ).fetchall()
        ],
        "replies": [
            dict(row)
            for row in conn.execute(
                "SELECT r.id, r.classification, r.confidence, r.auto_submitted,"
                " r.delivery_status, r.created_at, i.from_email, i.subject"
                " FROM replies r LEFT JOIN inbox_messages i ON i.reply_id = r.id"
                " WHERE r.opportunity_id = ? ORDER BY r.created_at",
                (opportunity["id"],),
            ).fetchall()
        ],
        "followups": [
            dict(row)
            for row in conn.execute(
                "SELECT id, draft_id, due_at, sequence_index, status FROM followups"
                " WHERE opportunity_id = ? ORDER BY sequence_index",
                (opportunity["id"],),
            ).fetchall()
        ],
    }


def recalc_scores(conn, campaign):
    businesses = conn.execute(
        "SELECT b.* FROM businesses b JOIN opportunities o ON o.business_id = b.id"
        " WHERE o.campaign_id = ? ORDER BY b.created_at",
        (campaign["id"],),
    ).fetchall()
    results = []
    for business in businesses:
        evidence = conn.execute(
            "SELECT e.*, s.source_type, s.retrieved_at FROM business_evidence e"
            " LEFT JOIN sources s ON s.id = e.source_id WHERE e.business_id = ?",
            (business["id"],),
        ).fetchall()
        contacts = conn.execute(
            "SELECT * FROM contacts WHERE business_id = ?", (business["id"],)
        ).fetchall()
        messages = conn.execute(
            "SELECT m.* FROM messages m JOIN opportunities o ON o.id = m.opportunity_id"
            " WHERE o.business_id = ? AND o.campaign_id = ?",
            (business["id"], campaign["id"]),
        ).fetchall()
        computed = scoring.compute(business, campaign, evidence, contacts, messages)
        conn.execute(
            "INSERT INTO lead_scores (id, business_id, campaign_id, components_json, evidence_json,"
            " score, confidence, computed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (business_id, campaign_id) DO UPDATE SET"
            " components_json = excluded.components_json,"
            " evidence_json = excluded.evidence_json, score = excluded.score,"
            " confidence = excluded.confidence, computed_at = excluded.computed_at",
            (
                ids.new_id("scr"),
                business["id"],
                campaign["id"],
                json.dumps(computed["components"], sort_keys=True),
                json.dumps(computed["evidence_ids"], sort_keys=True),
                computed["score"],
                computed["confidence"],
                now_iso(),
            ),
        )
        results.append(
            {
                "business_id": business["id"],
                "business_name": business["canonical_name"],
                "score": computed["score"],
                "confidence": computed["confidence"],
                "components": computed["components"],
            }
        )
    results.sort(key=lambda item: (-item["score"], item["business_name"]))
    return results
