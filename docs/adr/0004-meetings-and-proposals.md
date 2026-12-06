# ADR 0004: Meetings as `.ics` files, proposals as versioned files

## Context

The pipeline ended at `QUALIFIED`. Everything after it — the call, the quote, the
outcome — either lived in the user's inbox or nowhere. M3 needed those stages
recorded without adding a calendar API, a proposal editor, or a second source of
truth.

Two temptations were rejected:

- **Push events to a calendar provider.** That means OAuth, refresh tokens, a
  network dependency and a second authority on whether a meeting exists. The
  runtime would then have to reconcile an event the user deleted in Google
  Calendar.
- **Store the proposal body in a column.** It would be searchable and would
  version badly: a client dispute is an argument about a file the client has,
  not about a database row.

## Decision

**Meetings.** A `meetings` row holds the truth: start, end, timezone, attendees,
status. `meetings create` renders an `.ics` into `<workspace>/meetings/` and
stores its path. The file is a rendering, never the record. Times are stored and
emitted in UTC (`DTSTART:...Z`): a client renders them in its own display
timezone, and a stale `VTIMEZONE` block is worse than an unambiguous UTC stamp.
The IANA name is kept in the `timezone` column for the user's benefit.

Booking moves `QUALIFIED -> MEETING_BOOKED`, which is a judgment transition, so
it needs evidence ids from the same business — the reply or note where the
prospect agreed. The meeting row itself is not accepted as its own evidence.

**Proposals.** Each version is a row plus a file under
`<workspace>/proposals/`. `create` writes v1 and moves the stage to
`PROPOSAL_DRAFT`; `revise` marks the latest row `superseded` and writes v(n+1).
Nothing is edited in place, so the version a client received and the approval
that carried it stay readable.

`mark-sent` refuses to run without an accepted outbound message or a live
approval for the same opportunity. A proposal written and emailed by hand has
neither; recording the send through `outreach` first is the cost of being able
to prove what the client got.

`opportunities win|lose` are the same judgment transitions the generic
`transition` command already had, plus two effects: `win` records
`value_estimate`, and both mark the latest sent proposal `won` or `lost`.

## Consequences

- No network, no credentials, no calendar reconciliation. The user still sends
  the invite and the proposal; the runtime proves what was recorded.
- An `.ics` is UTC, so a user who reads the file without a calendar client sees
  the wrong wall clock. The stored `timezone` and the CLI output state the
  original zone.
- Two meeting rows can share a start time with different opportunities; only a
  duplicate for the same opportunity is refused.
- Revising after a send returns the stage to `PROPOSAL_DRAFT`, so an already
  sent proposal that changes scope shows up as an open item, which is what it is.
- Proposals are Markdown only by convention. The runtime copies bytes and never
  parses them, so a PDF or `.docx` path works the same way.
