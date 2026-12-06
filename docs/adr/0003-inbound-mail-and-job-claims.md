# 3. Inbound mail is stored, and jobs are claimed by lease

Status: accepted

## Context

M1 could not see a reply. Every downstream decision (follow-up, qualification,
opt-out) needs the reply to exist as a fact before the model reasons about it,
and the model's reasoning must not be the only record that a message arrived.

The bundle still has no daemon, no server, and no network adapter for reading
mail. Whatever runs, a human or an agent has to start it.

## Decision

**Inbound mail is two records.** `inbox_messages` holds every message the
mailbox path produced, keyed by `(mailbox, message-key)`, with the raw `.eml`
kept under the workspace. `replies` holds the classification layer and exists
only when the message matched an outbound message. Unmatched mail keeps its
`unmatched_reason`, and a later sync retries matching, so adding a missing
contact fixes the history instead of leaving a hole.

Matching prefers the thread (`In-Reply-To` and `References` against stored
provider ids) and falls back to the sender's address against known contacts.
Provider ids are compared with and without angle brackets because adapters
differ.

An RFC 3834 auto-reply is recorded with `auto_submitted = 1`. It is not allowed
to move a stage, cancel a follow-up, or be classified as a human reply. The
reverse is also refused: a message with no such header cannot be called
`AUTO_REPLY`. A delivery report is `failed` only for `5.x` or `Action: failed`;
a `4.x` notice is `delayed` and changes nothing.

**Follow-ups are scheduled, not sent.** `followups` holds the intent and a
`followup.remind` job holds the reminder. A human reply cancels both. The job
only makes the follow-up `ready`; drafting and approval stay in the send path.

**Jobs are claimed with a lease.** `jobs run` claims with one UPDATE whose
rowcount decides the winner, executes the handler, then records the outcome in
a second transaction. A crash between the two leaves the row `running` until
`lease_until`, after which the next run reclaims it, so handlers must tolerate
re-running. There is no scheduler: nothing runs until someone invokes
`jobs run`.

## Consequences

- A reply without a matching outbound message is visible instead of invisible.
- Two concurrent `jobs run` invocations cannot both claim a row; a long
  handler can, so the lease is bounded and the handler is idempotent.
- The workspace grows with raw mail. Retention follows the campaign's policy,
  and deleting a prospect's thread means deleting its `.eml` files too.
- Reading mail is still the host's job: `inbox sync` takes an mbox file and
  never opens a socket.