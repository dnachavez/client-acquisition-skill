"""Business identity matching.

Order matters: the cheap exact keys run first, and anything weaker than an exact
match lands in the review queue instead of merging two real businesses.
"""

import re

LEGAL_SUFFIXES = {
    "inc",
    "incorporated",
    "corp",
    "corporation",
    "ltd",
    "limited",
    "llc",
    "co",
    "company",
    "pty",
    "gmbh",
    "sa",
}

SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*://")
NON_ALNUM_RE = re.compile(r"[^a-z0-9 ]+")


def normalize_domain(value):
    if not value:
        return None
    text = value.strip().lower()
    text = SCHEME_RE.sub("", text)
    text = text.split("/", 1)[0].split("?", 1)[0]
    text = text.split("@")[-1]
    if text.startswith("www."):
        text = text[4:]
    return text or None


def normalize_phone(value):
    if not value:
        return None
    digits = re.sub(r"\D+", "", value)
    if len(digits) < 6:
        return None
    return digits


def normalize_name(value):
    if not value:
        return ""
    text = value.lower()
    text = text.replace("&", " and ")
    text = NON_ALNUM_RE.sub(" ", text)
    tokens = [token for token in text.split() if token]
    while tokens and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def _trigrams(value):
    padded = f"  {value} "
    return {padded[i : i + 3] for i in range(len(padded) - 2)}


def similarity(left, right):
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    a, b = _trigrams(left), _trigrams(right)
    if not a or not b:
        return 0.0
    return 2 * len(a & b) / (len(a) + len(b))


def match(conn, candidate, threshold=0.86):
    """Return {'business_id', 'method'} or {'needs_review': reason} or None."""
    domain = candidate.get("normalized_domain")
    phone = candidate.get("normalized_phone")
    name = candidate.get("normalized_name") or normalize_name(candidate.get("name") or "")

    if domain:
        row = conn.execute(
            "SELECT id FROM businesses WHERE normalized_domain = ? AND status != 'merged'",
            (domain,),
        ).fetchone()
        if row:
            return {"business_id": row["id"], "method": "domain"}

    if phone:
        row = conn.execute(
            "SELECT id FROM businesses WHERE normalized_phone = ? AND status != 'merged'",
            (phone,),
        ).fetchone()
        if row:
            return {"business_id": row["id"], "method": "phone"}

    external_id = candidate.get("external_id")
    if external_id:
        row = conn.execute(
            "SELECT entity_id FROM external_ids WHERE adapter = ? AND external_id = ?",
            (candidate.get("adapter") or "manual", external_id),
        ).fetchone()
        if row:
            return {"business_id": row["entity_id"], "method": "external_id"}

    address = (candidate.get("street_address") or "").strip().lower()
    locality = (candidate.get("locality") or "").strip().lower()
    if name and address:
        row = conn.execute(
            "SELECT id FROM businesses WHERE normalized_name = ? "
            "AND lower(COALESCE(street_address, '')) = ? AND status != 'merged'",
            (name, address),
        ).fetchone()
        if row:
            return {"business_id": row["id"], "method": "name_address"}

    best = None
    if name:
        rows = conn.execute(
            "SELECT id, normalized_name, locality FROM businesses WHERE status != 'merged' "
            "AND normalized_name != '' LIMIT 5000"
        ).fetchall()
        for row in rows:
            score = similarity(name, row["normalized_name"])
            if locality and (row["locality"] or "").strip().lower() == locality:
                score += 0.02
            if score >= threshold and (best is None or score > best[0]):
                best = (score, row["id"])
    if best:
        return {
            "needs_review": f"probable match to {best[1]} (similarity {best[0]:.2f})",
            "candidate_id": best[1],
        }
    return None
