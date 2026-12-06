# Compliance gate

This is configuration, not legal advice. The runtime blocks; it does not decide
whether an outreach campaign is lawful.

## What must be on the campaign

| Field | Why it is checked |
|---|---|
| `target_jurisdiction` | The rules you are applying; unknown blocks every send |
| `sender_identity` | A recipient must know who is writing |
| `sender_postal_address` | US CAN-SPAM requires a postal address in commercial mail |
| `opt_out_mechanism` | A working way to say stop |
| `retention_policy` | How long prospect records are kept |
| `follow_up_limit` | Hard cap on sends per day in this runtime |

Set them at creation:

```bash
acq campaign create --niche ... --location ... --jurisdiction PH \
  --sender-identity "..." --sender-address "..." --opt-out "reply STOP" \
  --retention "24 months" --follow-up-limit 2 --json
```

## Behaviour

`compliance_mode` defaults to `block_if_jurisdiction_unknown`:

- missing jurisdiction → blocked in every mode
- missing other fields → blocked
- `warn` → still blocks on missing jurisdiction, warns on the rest

Sending to a suppressed destination is blocked regardless of compliance fields.

## Frameworks that matter

- **US CAN-SPAM**: commercial messages, including B2B; accurate headers, no
  deceptive subjects, postal address, working opt-out.
- **UK PECR / GDPR**: corporate subscribers differ from individuals and sole
  traders; a do-not-contact list is expected once someone objects.
- **EU GDPR**: a lawful basis is required; the right to object to direct
  marketing is absolute once exercised.
- **PH Data Privacy Act / NPC guidance**: consent or another lawful basis, plus
  a working opt-out.

Which one applies depends on where the sender, the recipient and the sending
infrastructure are. Store the jurisdiction per campaign and note the basis in
`lawful_basis_note` rather than asserting a conclusion in the chat.
