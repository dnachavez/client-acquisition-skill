"""Outreach compliance gate.

This is configuration, not legal advice. The gate blocks when the campaign is
missing a field the configured mode requires; it does not decide whether the
outreach is lawful.
"""

REQUIRED_FIELDS = (
    "target_jurisdiction",
    "sender_identity",
    "sender_postal_address",
    "opt_out_mechanism",
    "retention_policy",
    "follow_up_limit",
)

FIELD_HINTS = {
    "target_jurisdiction": "the country/region whose marketing rules you are applying",
    "sender_identity": "the name a recipient would recognise as the sender",
    "sender_postal_address": "a postal address; required by CAN-SPAM for US commercial mail",
    "opt_out_mechanism": "how a recipient opts out, e.g. 'reply STOP'",
    "retention_policy": "how long prospect records are kept",
    "follow_up_limit": "maximum follow-ups after the first contact",
}


def check(campaign, config):
    mode = config.get("compliance_mode", "block_if_jurisdiction_unknown")
    missing = [field for field in REQUIRED_FIELDS if not campaign[field] and campaign[field] != 0]
    notes = []

    if not campaign["target_jurisdiction"]:
        notes.append("jurisdiction is unknown; sending is blocked in every compliance mode")

    allowed = True
    if missing:
        allowed = False
        notes.append(
            "campaign is missing: "
            + ", ".join(missing)
            + " (set with acq campaign create or a campaign update)"
        )

    if mode == "warn" and campaign["target_jurisdiction"]:
        allowed = True
    if mode == "block_if_jurisdiction_unknown" and not campaign["target_jurisdiction"]:
        allowed = False

    return {
        "allowed": allowed,
        "missing": missing,
        "notes": notes,
        "mode": mode,
        "hints": {field: FIELD_HINTS[field] for field in missing},
    }
