# ADR 0001: Local SQLite runtime with a single-writer model

## Status

Accepted for M1.

## Context

The skill bundle needs durable state that survives agent sessions: prospects,
evidence, approvals, suppressions, send history. Hosts vary in what they can
execute, so the runtime must be one process that any shell-capable host can call,
with no server to keep alive.

## Decision

- **Python 3.11+ standard library only.** `sqlite3`, `csv`, `email`, `json`,
  `argparse`. No dependency manager in the core path; optional adapters would be
  extras, not requirements.
- **SQLite in WAL mode**, `foreign_keys=ON`, `busy_timeout=5000`, explicit short
  transactions, parameterised SQL only.
- **Single writer is assumed, not circumvented.** WAL allows concurrent readers
  beside one writer. The runtime does not attempt multi-writer coordination and
  documents that the workspace must not live on a network filesystem, where WAL's
  shared-memory coordination is not reliable.
- **The workspace lives in an application-data directory**, overridable with
  `ACQ_HOME`, never inside the skill repository: hosts install skills read-only
  or symlinked.

## Alternatives considered

- **A hosted database (Postgres, Supabase).** Rejected: turns a local tool into a
  service, adds credentials and a network dependency to a workflow whose value is
  that the data stays on the machine.
- **A JSON file store.** Rejected: no transactions, no unique constraints, and
  dedupe idempotency would have to be reimplemented badly.
- **DuckDB or an ORM.** Rejected: extra dependency for a workload that fits
  SQLite comfortably, and ORM migrations hide the exact SQL that matters here.

## Consequences

- Concurrent agent runs are supported only at the level of SQLite's own locking;
  long write transactions block other writers, so no network call may happen
  inside one.
- Backup is `sqlite3.Connection.backup`, not a file copy, so a snapshot is
  consistent while a writer exists.
- Moving to a multi-user server would require a real migration, and the schema is
  portable enough that this is a rewrite of the storage layer, not the domain.

## Reconsider when

- Two people need to share one pipeline, or the workspace must live on a network
  share. At that point the single-writer assumption is gone and a server-backed
  store is the honest answer.
