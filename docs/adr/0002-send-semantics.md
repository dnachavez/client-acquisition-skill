# ADR 0002: Approval by content hash, claim before delivery

## Status

Accepted for M1.

## Context

Sending is the only irreversible action in the workflow. Three failure modes
matter: sending something the user did not approve, sending twice, and not
knowing whether a message went out. The runtime also cannot hold a SQLite
transaction open across an SMTP or HTTP call without blocking every other
writer and risking a half-committed send.

## Decision

**Approval binds to content.** `approvals` stores `draft_hash`, computed from
`contact_id + subject + body`. `send` recomputes it. Editing a draft through
`draft-record` writes a new hash and revokes open approvals; a re-approval is
required.

**The linearisation point is the claim commit, not the adapter call.**

1. One transaction: suppression check → contact verification → approval match →
   compliance gate → follow-up limit → idempotency claim → `messages` row with
   `status='QUEUED'` and a `send_token`. Commit.
2. Adapter call outside the transaction.
3. Second transaction: `ACCEPTED` or `FAILED`, plus the idempotency outcome.

A crash or timeout between 1 and 3 leaves the row `QUEUED`/`UNKNOWN`.

**Ambiguity is resolved by a human, never by a retry.** `outreach reconcile
--message … --outcome accepted|failed --note …` records what the operator
verified. It does not send, and there is no automatic resend path.

**Idempotency keys are scoped to command + draft hash + adapter.** A replay with
the same fingerprint returns the stored outcome; a replay with different content
is a conflict (exit 6); a replay while the first attempt is unresolved is a
conflict too.

## Alternatives considered

- **Check-then-send with the guard inside the transaction.** Rejected: holds the
  sole writer across network I/O, and leaves the "committed sent, adapter failed"
  window undefined.
- **Send first, record afterwards.** Rejected: a crash loses the only evidence
  that a message left, guaranteeing duplicate outreach.
- **Automatic retry of `UNKNOWN`.** Rejected: the message may already have been
  delivered. Duplicate outreach costs more than a manual reconciliation.
- **Batch approval ("approve all drafts").** Rejected for M1: the per-draft hash
  is the guarantee, and batch approval makes it a rubber stamp.

## Consequences

- `outreach send` returns `UNKNOWN` rather than an exception when the adapter
  fails ambiguously, and `acq status` counts unresolved sends.
- Operators have one extra command in a rare case, and never a duplicate send.
- A future SMTP adapter must be able to report whether the message was handed
  over, or it inherits the `UNKNOWN` path like the current one.
