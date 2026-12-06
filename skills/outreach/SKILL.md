---
name: outreach
description: >
  Draft and record personalized outreach grounded in stored evidence, then send
  only after the user approves the exact draft. Use when the user asks to draft
  emails, write outreach, prepare messages, or send already-approved messages
  to prospects.
license: MIT
compatibility: >
  Requires the acq CLI and a local workspace. The filesystem adapter writes
  .eml files and sends nothing; a mail adapter must be configured to send.
metadata:
  bundle: client-acquisition
  version: "0.3.0"
  stage: outreach
---

# Outreach

Approval is the product, not a formality. The runtime refuses to send without an
approval that matches the draft's current content, and no amount of prompt
instruction changes that.

## Draft

1. Find a lead that is `CONTACTABLE`:
   `acq leads list --campaign <id> --stage CONTACTABLE --json`.
2. Read its evidence before writing: `acq leads list --campaign <id> --business <biz_id> --json`.
3. Write a short message that cites one observed fact and one plausible benefit.
   Use `assets/outreach-template.txt` as a shape, not as filler.
4. Store it:

```bash
acq outreach draft-record --opportunity <opp_id> --contact <con_id> \
  --subject "Booking patients after hours" --body-file ./draft.md \
  --evidence ev_01ABC... --json
```

## Approve

Show the user the exact subject and body, plus the evidence each claim rests on.
Ask for a decision on that draft. Then, only if they said yes:

```bash
acq outreach approve --draft <drf_id> --by "<their name>" --json
```

Editing the draft afterwards (`draft-record --draft <id>`) revokes the approval.
Ask again; do not re-approve on their behalf.

## Send

```bash
acq outreach send --draft <drf_id> --dry-run --json   # every check, no writes
acq outreach send --draft <drf_id> --json             # commits a claim first
```

- Exit 3: a precondition blocked it. Report the reason verbatim.
- `UNKNOWN` status: delivery is ambiguous. Do not retry. Tell the user to check
  their mail client, then resolve with `acq outreach reconcile`.
- `--idempotency-key` makes a retried send safe. Reuse the same key only for the
  same draft and adapter.

## Rules

- No invented facts, no invented rapport ("I loved your recent post" when there
  is no such post), no fake urgency, no false scarcity.
- One ask per message. If the user wants a calendar link, record the meeting
  with the proposal-close skill and attach the `.ics` it writes.
- Respect the follow-up limit on the campaign. It is enforced at send time.
- A bounce or opt-out is a suppression, added immediately, never argued with.

Read `references/MESSAGE_POLICY.md` before writing, and
`references/COMPLIANCE.md` before promising a send will succeed.
