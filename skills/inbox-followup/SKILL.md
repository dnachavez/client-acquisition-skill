---
name: inbox-followup
description: >
  Read replies from an mbox mailbox, classify what each one means, and schedule
  or cancel follow-ups inside the campaign's limits. Use when the user asks
  about replies, their inbox, who responded, bounces, opt-outs, who has not
  answered, or when to follow up with already-contacted prospects.
license: MIT
compatibility: >
  Requires the acq CLI and mail exported as an mbox file. The runtime reads
  local files only: it never connects to a mail server and never sends.
metadata:
  bundle: client-acquisition
  version: "0.2.0"
  stage: inbox
---

# Inbox and follow-up

A reply is the only evidence that outreach worked. Read replies from the
runtime, never from memory, and classify only what the message actually says.

## Sync a mailbox

```bash
acq inbox sync --mbox ./Received.mbox --campaign <cmp_id> --json
```

Point `--mbox` at mail you received, not at your sent folder. Set
`--campaign` to keep one campaign's inbox separate; without it a reply can
match any campaign.

Read the counts before acting:

| Field | Meaning |
|---|---|
| `matched` | tied to an outbound message; a `replies` row exists |
| `unmatched` | stored with a reason; no stage change |
| `duplicates` | already seen by this mailbox path and message id |
| `own_messages` | sent by the campaign's own sender address; skipped |
| `bounces`, `delayed` | delivery reports, permanent and transient |

Unmatched mail is not lost: every sync retries it. Fixing the campaign scope, or
recording the contact whose accepted message it answers, threads the stored
message on the next run without a new export.

## Triage

```bash
acq replies list --unclassified --json
acq replies list --opportunity <opp_id> --json
acq replies list --unmatched --json
```

Read the message body in the stored `.eml` (`inbox_messages.raw_path`) before
deciding. Then record the judgment:

```bash
acq replies classify --reply <rep_id> --class POSITIVE_INTEREST \
  --confidence 0.8 --note "asked for a call this week" --json
```

The runtime refuses classifications the headers contradict: an auto-reply
cannot be called positive interest, a human message cannot be called an
auto-reply, and a delivery report is never human intent. `OPT_OUT` and `BOUNCE`
write a suppression in the same transaction.

Use `--reclassify` only when you have read the message again and disagree with
the earlier call; the previous value stays in the audit trail.

`UNKNOWN` means a human must look. Never guess a category to empty the queue.

## Follow-ups

```bash
acq followups create --opportunity <opp_id> --delay-hours 72 --json
acq followups due --json
acq jobs due --json
acq jobs run --json
```

- A follow-up needs an `ACCEPTED` first message and an unanswered thread.
- `max_followups` in `config.json` caps the sequence; the campaign's
  `follow_up_limit` caps sends per day at send time.
- A human reply cancels every pending follow-up and its reminder job. An
  auto-reply does not.
- `jobs run` only turns the follow-up `ready`. Drafting still goes through the
  outreach skill and a fresh approval.

Do not send a follow-up yourself because a job fired. It is a prompt to write
one, and the send guard still applies.

Read `references/CLASSIFICATION.md` for the decision table and
`references/FOLLOWUP_POLICY.md` before promising cadence or writing a
follow-up.
