---
name: proposal-close
description: >
  Turn a qualified prospect into a dated meeting, a versioned proposal and a
  recorded win or loss. Use when the user asks to book a call, write or send a
  proposal, revise a quote, or close an opportunity as won or lost.
license: MIT
compatibility: >
  Requires the acq CLI and a workspace with a qualified opportunity. Meetings are
  written as local .ics files and proposals as files in the workspace; nothing
  connects to a calendar server and nothing sends mail.
metadata:
  bundle: client-acquisition
  version: "0.3.0"
  stage: closing
---

# Proposal and close

Closing has three records: the meeting, the proposal version, and the outcome.
Each is a row in the runtime. Nothing here is inferred from the conversation.

## Read the state first

```bash
acq opportunities show --id <opp_id> --json
acq proposals list --opportunity <opp_id> --json
acq meetings list --opportunity <opp_id> --json
```

`show` returns the stage next to the messages and replies it came from. A
proposal written for a lead that is not `QUALIFIED` is a proposal nobody asked
for; check the stage before drafting.

## Book the meeting

```bash
acq meetings create --opportunity <opp_id> \
  --start 2026-01-15T09:00:00+08:00 --duration-minutes 30 \
  --attendee maria@example-dental.test --title "Scoping call" \
  --location "Video call" --notes "Bring the March schedule" \
  --evidence <ev_id> --json
```

- Only a `QUALIFIED` opportunity takes a new meeting. Booking moves the stage to
  `MEETING_BOOKED`, which is a judgment, so it needs `--evidence`: the reply or
  note where the prospect agreed. Record it with `acq research add` first.
- Times without an offset take `--timezone` (an IANA name). Everything is stored
  and emitted in UTC, so check the offset in what you pass.
- The command writes `<workspace>/meetings/<meeting_id>.ics`. Attach that file
  yourself; the runtime does not invite anyone.
- `acq meetings cancel --meeting <id> --reason "..."` records a meeting that
  fell through. It does not move the stage back.

## Write the proposal

```bash
acq proposals create --opportunity <opp_id> --file ./proposal.md \
  --amount 45000 --terms "50% on signature, 50% on delivery" --json
```

- A proposal follows a recorded meeting: the stage must be `MEETING_BOOKED`.
- The body is copied into `<workspace>/proposals/<opp_id>_v1.md`. The row keeps
  the path and the amount, so the file is the record, not a scratch file.
- One proposal per opportunity. A changed scope is a new version:

```bash
acq proposals revise --proposal <prp_id> --file ./proposal-v2.md --json
```

Revision marks the old row `superseded` and writes v2. The old version and the
approval that carried it stay readable. Revise the latest version only.

## Record the send

```bash
acq proposals mark-sent --proposal <prp_id> --message <msg_id> --json
```

`mark-sent` needs the `ACCEPTED` outbound message that carried the proposal, or
the approval behind it (`--approval`). A draft proposal that was emailed outside
the runtime has no accepted message; record the send through `outreach` first,
with an approval, and then point `--message` at it.

## Close it

```bash
acq opportunities win --id <opp_id> --value 45000 \
  --reason "signed the March scope" --evidence <ev_id> --json
acq opportunities lose --id <opp_id> \
  --reason "budget moved to Q3" --evidence <ev_id> --json
```

- Both need evidence ids from the same business: a signed quote, the reply that
  said no, a note you recorded. Without them the transition is refused.
- `win` records `value_estimate`; use the signed number, not the proposal's.
- Closing also marks the latest sent proposal `won` or `lost`.

## Boundaries

- Do not invent an amount, a discount, a deadline or a deliverable to move a
  stage. If the number is not sourced, say so and leave it out.
- Do not mark a proposal sent because the user says they sent it. The runtime
  needs the accepted message or the approval, and that gap is deliberate.
- `.ics` files are UTC. Confirm the local time with the user before they invite
  the client.
- `LOST` is a real outcome, not a failure to avoid. Recorded losses are what
  make the pipeline numbers mean anything.

Read `references/CLOSING_POLICY.md` before pricing a proposal, revising a sent
version, or disagreeing with the user about a close date.
