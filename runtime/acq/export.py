"""Lead and provenance CSV export.

Provenance is a separate file on purpose: flattening it into one sheet loses the
per-source rights notes that decide whether a row may be reused.
"""

import csv
import os
from datetime import datetime, timezone
from pathlib import Path

LEADS_COLUMNS = [
    "business_id",
    "campaign_id",
    "business_name",
    "domain",
    "city",
    "region",
    "country_code",
    "website",
    "generic_email",
    "phone",
    "contact_name",
    "contact_role",
    "contact_email",
    "contact_verification",
    "pipeline_stage",
    "fit_score",
    "score_confidence",
    "top_observation",
    "top_hypothesis",
    "last_contacted_at",
    "last_reply_at",
    "next_followup_at",
    "suppressed",
    "suppression_reason",
    "source_count",
    "primary_source_url",
    "primary_source_type",
    "source_retrieved_at",
    "created_at",
    "updated_at",
]

PROVENANCE_COLUMNS = [
    "business_id",
    "business_name",
    "source_id",
    "source_type",
    "source_url",
    "provider",
    "license",
    "rights_note",
    "retrieved_at",
    "field_name",
    "value",
    "confidence",
    "observed_at",
]


def _leads(conn, campaign_id):
    rows = conn.execute(
        "SELECT b.*, o.stage, o.id AS opportunity_id, s.score, s.confidence"
        " FROM businesses b"
        " JOIN opportunities o ON o.business_id = b.id"
        " LEFT JOIN lead_scores s ON s.business_id = b.id AND s.campaign_id = o.campaign_id"
        " WHERE o.campaign_id = ?"
        " ORDER BY COALESCE(s.score, 0) DESC, b.canonical_name",
        (campaign_id,),
    ).fetchall()

    leads = []
    for row in rows:
        contacts = conn.execute(
            "SELECT * FROM contacts WHERE business_id = ?"
            " ORDER BY CASE verification_status WHEN 'verified' THEN 0 ELSE 1 END, created_at",
            (row["id"],),
        ).fetchall()
        primary = contacts[0] if contacts else None
        observation = conn.execute(
            "SELECT value_json FROM business_evidence WHERE business_id = ?"
            " AND field_name IN ('observation', 'need') ORDER BY confidence DESC, observed_at DESC LIMIT 1",
            (row["id"],),
        ).fetchone()
        hypothesis = conn.execute(
            "SELECT text FROM hypotheses WHERE business_id = ? ORDER BY confidence DESC LIMIT 1",
            (row["id"],),
        ).fetchone()
        last_contacted = conn.execute(
            "SELECT resolved_at FROM messages WHERE opportunity_id = ? AND direction = 'outbound'"
            " AND status = 'ACCEPTED' ORDER BY resolved_at DESC LIMIT 1",
            (row["opportunity_id"],),
        ).fetchone()
        last_reply = conn.execute(
            "SELECT created_at FROM replies WHERE opportunity_id = ? ORDER BY created_at DESC LIMIT 1",
            (row["opportunity_id"],),
        ).fetchone()
        followup = conn.execute(
            "SELECT due_at FROM followups WHERE opportunity_id = ? AND status = 'pending'"
            " ORDER BY due_at LIMIT 1",
            (row["opportunity_id"],),
        ).fetchone()
        suppression = conn.execute(
            "SELECT reason FROM suppressions WHERE destination IN (?, ?) LIMIT 1",
            (primary["normalized_email"] if primary else None, row["normalized_phone"]),
        ).fetchone()
        source_count = conn.execute(
            "SELECT COUNT(DISTINCT source_id) AS n FROM business_evidence WHERE business_id = ?",
            (row["id"],),
        ).fetchone()["n"]
        primary_source = conn.execute(
            "SELECT s.source_url, s.source_type, s.retrieved_at FROM sources s"
            " JOIN business_evidence e ON e.source_id = s.id WHERE e.business_id = ?"
            " ORDER BY s.retrieved_at LIMIT 1",
            (row["id"],),
        ).fetchone()

        leads.append(
            {
                "business_id": row["id"],
                "campaign_id": campaign_id,
                "business_name": row["canonical_name"],
                "domain": row["domain"] or "",
                "city": row["locality"] or "",
                "region": row["region"] or "",
                "country_code": row["country_code"] or "",
                "website": f"https://{row['normalized_domain']}" if row["normalized_domain"] else "",
                "generic_email": primary["email"] if primary else "",
                "phone": row["phone"] or "",
                "contact_name": (primary["name"] if primary else "") or "",
                "contact_role": (primary["role"] if primary else "") or "",
                "contact_email": primary["email"] if primary else "",
                "contact_verification": primary["verification_status"] if primary else "",
                "pipeline_stage": row["stage"],
                "fit_score": row["score"] if row["score"] is not None else "",
                "score_confidence": row["confidence"] if row["confidence"] is not None else "",
                "top_observation": observation["value_json"].strip('"') if observation else "",
                "top_hypothesis": hypothesis["text"] if hypothesis else "",
                "last_contacted_at": last_contacted["resolved_at"] if last_contacted else "",
                "last_reply_at": last_reply["created_at"] if last_reply else "",
                "next_followup_at": followup["due_at"] if followup else "",
                "suppressed": "yes" if suppression else "no",
                "suppression_reason": suppression["reason"] if suppression else "",
                "source_count": source_count,
                "primary_source_url": (primary_source["source_url"] if primary_source else "") or "",
                "primary_source_type": (primary_source["source_type"] if primary_source else "") or "",
                "source_retrieved_at": (primary_source["retrieved_at"] if primary_source else "") or "",
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
        )
    return leads


def _provenance(conn, campaign_id):
    rows = conn.execute(
        "SELECT b.id AS business_id, b.canonical_name, s.id AS source_id, s.source_type,"
        " s.source_url, s.provider, s.license, s.rights_note, s.retrieved_at,"
        " e.field_name, e.value_json, e.confidence, e.observed_at"
        " FROM businesses b"
        " JOIN opportunities o ON o.business_id = b.id"
        " JOIN business_evidence e ON e.business_id = b.id"
        " JOIN sources s ON s.id = e.source_id"
        " WHERE o.campaign_id = ?"
        " ORDER BY b.canonical_name, s.retrieved_at, e.field_name",
        (campaign_id,),
    ).fetchall()
    return [
        {
            "business_id": row["business_id"],
            "business_name": row["canonical_name"],
            "source_id": row["source_id"],
            "source_type": row["source_type"],
            "source_url": row["source_url"] or "",
            "provider": row["provider"] or "",
            "license": row["license"] or "",
            "rights_note": row["rights_note"] or "",
            "retrieved_at": row["retrieved_at"],
            "field_name": row["field_name"],
            "value": row["value_json"].strip('"'),
            "confidence": row["confidence"],
            "observed_at": row["observed_at"],
        }
        for row in rows
    ]


def _write_csv(path, columns, records):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for record in records:
            writer.writerow(record)
    os.chmod(path, 0o600)
    return path


def export(conn, campaign, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base = f"{campaign['id']}-{stamp}"
    leads_path = _write_csv(out / f"{base}-leads.csv", LEADS_COLUMNS, _leads(conn, campaign["id"]))
    provenance_path = _write_csv(
        out / f"{base}-provenance.csv", PROVENANCE_COLUMNS, _provenance(conn, campaign["id"])
    )
    return {"leads": str(leads_path), "provenance": str(provenance_path)}
