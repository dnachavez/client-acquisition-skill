# Changelog

## 0.3.0 — 2026-12-06

First tagged release. M1 and M2 were developed and committed without tags.

### Added

- `inbox sync` over an mbox export: every message is stored with the reason it
  did not thread, and threading uses `In-Reply-To` or sender against an accepted
  outbound message.
- `replies classify` records a judgment, refuses one the headers contradict, and
  writes a suppression for opt-out and hard-bounce classifications.
- `followups create|due` and `jobs due|run` with a lease, so a crashed run is
  recoverable and two runs cannot execute the same job.
- `leads import-sent-history` seeds provider ids from an existing sent folder.
- `opportunities show|transition` with evidence required from the same business
  for judgment transitions.
- `meetings create|list|cancel`: a meeting row rendered to an `.ics` file in
  UTC, with the IANA timezone kept on the row.
- `proposals create|revise|mark-sent|list`: each version is a row plus a file,
  and `revise` supersedes rather than overwrites. `mark-sent` requires an
  accepted outbound message or a live approval for the same opportunity.
- `opportunities win|lose` record the outcome, the value estimate on a win, and
  close the latest sent proposal.
- The `proposal-close` skill, and two new routes in the client-acquisition skill.

### Changed

- Schema migrations now ship inside the package (`runtime/acq/sql/`). An
  installed wheel previously created a schema-0 database and reported success;
  `acq init` now fails loudly and `acq doctor` warns when the files are missing.
- Skill metadata and `__version__` are on `0.3.0`; `__version__` had been left
  at `0.1.0` through the 0.2.0 work.

### Fixed

- `proposals create` reported the meeting precondition before noticing that the
  opportunity already had a proposal, so the "use revise" hint never appeared.

## 0.2.0 and 0.1.0

Untagged. 0.1.0 was the initial bundle: campaigns, provenance, evidence-based
scoring, deduplication, and approval-gated sending. 0.2.0 added inbox sync, reply
classification, follow-ups and jobs.
