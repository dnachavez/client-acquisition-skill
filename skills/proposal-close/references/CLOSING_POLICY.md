# Closing policy

## Proposal document

A proposal version is a file plus a row. The row carries the version number,
amount, terms summary and status; the file carries what the client reads. The
runtime copies the source into the workspace so a later edit of the source does
not silently change what the row points at.

Requirements before drafting:

- a recorded meeting, stage `MEETING_BOOKED`
- a qualified lead, with the evidence behind the qualification
- an amount you can source from the conversation or the user's instruction

## Version history

| Status | Meaning |
|---|---|
| `draft` | written, not yet given to the client |
| `sent` | an accepted message or an approval is recorded against it |
| `superseded` | a later version replaced it |
| `won` | the deal closed in our favour |
| `lost` | the deal closed against us |

`revise` supersedes the latest version and inserts the next one. The previous
file stays on disk: a client dispute is an argument about v2, and v1 is the
receipt.

Do not revise a `won` or `lost` proposal. A reopened deal is a new opportunity,
because the history of a closed one should not change.

## Approvals

A proposal is not approved by writing it. `mark-sent` accepts either:

- `--message <msg_id>`: the outbound message, `ACCEPTED` by the adapter, that
  carried the file, or
- `--approval <approval_id>`: the approval that preceded that message.

Both are checked against the same opportunity. A revoked approval is refused.
This is the same rule as outreach: what the client received must be what a human
approved, and the runtime should be able to prove which.

## Meetings

- Stage `QUALIFIED` or `MEETING_BOOKED` only. A meeting row is not a way to skip
  qualification.
- Times are stored and emitted in UTC. The IANA `timezone` column records what
  the user meant; calendar clients render it in their own display timezone.
- The `.ics` uses `METHOD:PUBLISH` and `STATUS:CONFIRMED`: it describes a
  meeting both sides already agreed to. It is not an invitation protocol, and
  the runtime never emails it.
- A cancelled meeting keeps its row and its file. Delete neither; the audit trail
  already references them.

## Closing

`win` and `lose` are judgment transitions, so they need evidence ids that belong
to the business. Good evidence: a signed quote, the reply that declined, a call
note recorded with `research add`.

Bad evidence: the stage you think it is at, a verbal yes nobody wrote down, a
deal value copied from the proposal.

A proposal that is sent and never answered stays `sent`. It is not lost until
someone says so; the follow-up schedule and `status` counts are what make that
visible.
