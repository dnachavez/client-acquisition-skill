"""Evidence-based lead scoring.

Every component except location and engagement returns the evidence ids that
justify it. A component without evidence contributes zero, so a plausible-sounding
hypothesis cannot raise a score.
"""

from datetime import datetime, timezone

WEIGHTS = {
    "niche_fit": 0.30,
    "location_fit": 0.20,
    "observed_need": 0.20,
    "contactability": 0.15,
    "engagement": 0.15,
}

SOURCE_QUALITY = {
    "official_website": 0.92,
    "government_register": 0.95,
    "user_dataset": 0.85,
    "licensed_directory": 0.8,
    "open_dataset": 0.72,
    "search_result": 0.5,
    "manual": 0.7,
}

VERIFIED_CONTACT = "verified"


def _recency_weight(observed_at, now=None):
    if not observed_at:
        return 0.5
    now = now or datetime.now(timezone.utc)
    try:
        then = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
    except ValueError:
        return 0.5
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    days = (now - then).days
    if days <= 30:
        return 1.0
    if days <= 180:
        return 0.85
    if days <= 365:
        return 0.7
    return 0.5


def _tokens(value):
    return {token for token in (value or "").lower().replace(",", " ").split() if len(token) > 2}


def compute(business, campaign, evidence, contacts, messages):
    components = {}
    evidence_ids = {}

    niche_tokens = _tokens(campaign["niche"])
    category_rows = [row for row in evidence if row["field_name"] in ("category", "niche")]
    niche_ids = [row["id"] for row in category_rows]
    if any(_tokens(row["value_json"]) & niche_tokens for row in category_rows):
        components["niche_fit"] = 1.0
        evidence_ids["niche_fit"] = niche_ids
    elif _tokens(business["canonical_name"]) & niche_tokens:
        components["niche_fit"] = 0.6
        evidence_ids["niche_fit"] = [row["id"] for row in evidence if row["field_name"] == "name"]
    else:
        components["niche_fit"] = 0.0
        evidence_ids["niche_fit"] = []

    location_tokens = _tokens(campaign["location_query"])
    locality = (business["locality"] or "").lower()
    if locality and locality in campaign["location_query"].lower():
        components["location_fit"] = 1.0
    elif location_tokens & _tokens(business["region"]):
        components["location_fit"] = 0.6
    else:
        components["location_fit"] = 0.0
    evidence_ids["location_fit"] = [
        row["id"] for row in evidence if row["field_name"] in ("locality", "region", "address")
    ]

    need_rows = [row for row in evidence if row["field_name"] in ("need", "observation")]
    if need_rows:
        components["observed_need"] = min(1.0, max(float(row["confidence"]) for row in need_rows))
    else:
        components["observed_need"] = 0.0
    evidence_ids["observed_need"] = [row["id"] for row in need_rows]

    verified = [row for row in contacts if row["verification_status"] == VERIFIED_CONTACT]
    if verified:
        components["contactability"] = 1.0
    elif contacts:
        components["contactability"] = 0.4
    else:
        components["contactability"] = 0.0
    evidence_ids["contactability"] = [row["id"] for row in contacts]

    replied = any(row["direction"] == "inbound" for row in messages)
    outbound = [row for row in messages if row["direction"] == "outbound"]
    components["engagement"] = 1.0 if replied else (0.5 if outbound else 0.0)
    evidence_ids["engagement"] = [row["id"] for row in messages]

    score = round(sum(WEIGHTS[key] * components[key] for key in WEIGHTS) * 100, 1)

    source_weights = [
        SOURCE_QUALITY.get(row["source_type"], 0.5) * _recency_weight(row["retrieved_at"])
        for row in evidence
    ]
    if source_weights and any(evidence_ids["observed_need"]):
        quality = sum(source_weights) / len(source_weights)
        count_factor = min(1.0, 0.5 + 0.15 * len(source_weights))
        confidence = round(quality * count_factor, 3)
    elif source_weights:
        quality = sum(source_weights) / len(source_weights)
        confidence = round(quality * 0.5, 3)
    else:
        confidence = 0.0

    return {
        "components": components,
        "evidence_ids": evidence_ids,
        "score": score,
        "confidence": confidence,
    }
