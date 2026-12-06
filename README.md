# Client acquisition skill bundle

A portable Agent Skills bundle plus a local command-line runtime for running a
client-acquisition pipeline from an agent that supports skills.

The agent supplies reasoning and whatever search or browser capability its host
provides. The bundle supplies the workflow, deterministic local state in SQLite,
provenance, scoring with evidence, approval gates and exports.

**Status: M3.** Discovery, enrichment, scoring, approval-gated outreach, inbox
sync, reply classification, follow-up scheduling, qualification, `.ics`
meetings, versioned proposals and won/lost closes work. Live mail and calendar
adapters are still absent by design.

## What it does not claim

- **One host verified, four not.** The skills follow the open Agent Skills
  format. All seven are discovered by Claude Code 2.1.335 (checked 2026-12-06).
  Codex, Gemini CLI, Copilot and Cursor read the same format but have not been
  run end to end. `acq doctor` reports `host_support: unverified` regardless:
  the runtime cannot see the host it runs under.
- **No autonomous sending.** Every send needs an approval bound to the draft's
  exact content. Editing the draft voids it.
- **`.eml` is not delivery.** The default adapter writes a file. Only a mail
  adapter can be enforced by the runtime, and the bundle still ships none.
- **`meetings create` writes an `.ics` file, not a calendar event.** Nothing
  talks to Google Calendar or Microsoft Graph; whoever holds the file invites
  the client. Times are emitted in UTC.
- **A proposal is only as sent as its message.** `mark-sent` needs an accepted
  outbound message or a live approval, so a proposal emailed by hand stays a
  draft until the send is recorded the same way outreach records one.
- **`inbox sync` reads a file, not a mailbox.** It takes an mbox export and
  never opens a socket. A reply that never reached that export does not exist
  to the runtime.
- **A classification is a judgment.** The runtime can reject one that the mail
  headers contradict; it cannot check whether the prospect actually meant it.
- **No Google Maps adapter.** Building a durable, exportable prospect database
  from Places content conflicts with Google's terms. The absence is the control.

## Requirements

- Python 3.11 or newer (`requires-python = ">=3.11"`; only 3.13 and 3.14 were
  available for testing here)
- A local filesystem for the workspace
- An agent host that can run shell commands

No third-party Python packages. No API key. No server, daemon or telemetry.

## Install

```bash
python install.py --host claude-code --scope user --dry-run   # show the path
python install.py --host codex --scope project                # symlinks
python install.py --host gemini --scope user --copy           # independent copies
```

There is no universal skills directory; each host reads a different one:

| host | user scope | project scope |
|---|---|---|
| `claude-code` | `~/.claude/skills` | `.claude/skills` |
| `codex` | `~/.agents/skills` | `.agents/skills` |
| `gemini` | `~/.gemini/skills` | `.gemini/skills` |
| `copilot` | `~/.copilot/skills` | `.github/skills` |
| `cursor` | `~/.cursor/skills` | `.cursor/skills` |

`--host auto` picks the first host directory that exists and prints the manual
paths when none does. `uninstall.py --host … --scope …` removes only the paths
recorded in the installer manifest.

The installer runs from a checkout, because the skills live next to it. The
runtime also installs as a package, which is enough to run `acq` without
cloning:

```bash
pip install .
acq init
```

The wheel carries the CLI and its schema migrations, not `install.py` or
`skills/`; skills still come from the checkout.

## Quickstart

```bash
acq doctor --json
acq init
acq campaign create --niche "dental clinic" --location "Cebu City" \
  --jurisdiction PH --sender-identity "Dana of Studio North" \
  --sender-address "12 Gorordo Ave, Cebu City" --opt-out "reply STOP" \
  --retention "24 months" --follow-up-limit 2 --json

acq leads import-csv --campaign cmp_… ./candidates.csv --json
acq leads score --campaign cmp_… --json
acq outreach draft-record --opportunity opp_… --contact con_… \
  --subject "Booking patients after hours" --body-file ./draft.md --json
acq outreach approve --draft drf_… --by "Dana" --json
acq outreach send --draft drf_… --dry-run --json
acq export --campaign cmp_… --json

acq inbox sync --mbox ./Received.mbox --campaign cmp_… --json
acq replies list --unclassified --json
acq followups create --opportunity opp_… --delay-hours 72 --json
acq jobs run --json

acq meetings create --opportunity opp_… --start 2026-01-15T09:00:00+08:00 \
  --timezone Asia/Manila --evidence ev_… --json
acq proposals create --opportunity opp_… --file ./proposal.md \
  --amount 45000 --terms "50% on signature" --json
acq proposals mark-sent --proposal prp_… --message msg_… --json
acq opportunities win --id opp_… --value 45000 --evidence ev_… --json
```

The workspace lives in `ACQ_HOME`, otherwise
`~/Library/Application Support/client-acquisition` (macOS),
`%LOCALAPPDATA%\client-acquisition` (Windows), or
`${XDG_DATA_HOME:-~/.local/share}/client-acquisition` (Linux). The database file
is created `0600`.

## Commands

```
doctor  init  status  migrate  backup  restore  export  audit
campaign create|list|show
leads add|import-csv|import-json|import-sent-history|list|dedupe|score
research add
contact add
outreach draft-record|approve|send|reconcile
inbox sync
replies list|classify
followups create|due
jobs due|run
opportunities show|transition|win|lose
meetings create|list|cancel
proposals create|revise|mark-sent|list
suppress
```

Every command accepts `--json`. In JSON mode exactly one object goes to stdout,
including errors; diagnostics go to stderr.

Exit codes: `0` ok, `2` usage, `3` precondition or compliance denied, `4` not
found, `5` needs review or reconcile, `6` conflict.

## How state stays honest

- **Approval is content-bound.** An approval stores the draft hash. `send`
  recomputes it; an edit means no approval.
- **The send claim is committed before the adapter runs.** A transaction writes
  a `QUEUED` message and claims the idempotency key, commits, then the adapter is
  called outside the transaction. The result lands in a second transaction;
  a crash in between leaves `UNKNOWN`, which only `outreach reconcile` can
  resolve, with a human note.
- **Suppression is checked at claim time**, inside the transaction, so an opt-out
  written by another process still blocks.
- **Deduplication matches before inserting**: domain, phone, provider id,
  name+address, then fuzzy similarity at 0.86 into a review queue. Never merged
  automatically.
- **Scores separate fit from confidence.** Each component reports the evidence
  ids behind it; a hypothesis cannot contribute.
- **Inbound mail is stored before it is classified.** Every message the mbox
  produced lands in `inbox_messages` with its reason when it matched nothing;
  the `replies` row appears only once a thread or a sender matches. Adding the
  missing contact and syncing again threads the stored message.
- **Machine mail cannot be mistaken for a person.** An `Auto-Submitted` reply
  stays `auto_submitted`, cannot move a stage, cannot cancel a follow-up, and
  cannot be classified as interest. A `4.x` delay notice is not a bounce.
- **A reply cancels the follow-up.** Human replies cancel pending follow-ups and
  their reminder jobs in the same transaction that records the reply.
- **A proposal version is never overwritten.** `revise` writes the next file and
  marks the previous row `superseded`, so the version a client received and the
  approval behind it stay readable.
- **A meeting is a local record.** The `.ics` is rendered from the row in UTC;
  cancelling keeps both the row and the file for the audit trail.
- **Jobs are claimed with a lease.** One `UPDATE` with a rowcount check decides
  the winner; a crash leaves the row `running` until `lease_until`, and the next
  run reclaims it. Handlers are idempotent because of that. There is no daemon:
  nothing runs until `acq jobs run`.
- **Concurrency assumption:** one local filesystem, one user, ad-hoc concurrent
  invocations. SQLite WAL allows one writer; writes are short and hold no network
  I/O. Do not put the workspace on a network share.

## Configuration

`config.json` in the workspace. Defaults:

| key | default |
|---|---|
| `send_policy` | `require_explicit_approval` |
| `allow_guessed_contacts` | `false` |
| `max_followups` | `2` |
| `followup_delay_hours` | `72` |
| `google_maps_enabled` | `false` (no adapter exists) |
| `telemetry` | `false` |
| `compliance_mode` | `block_if_jurisdiction_unknown` |
| `email_send_adapter` | `filesystem` |
| `email_read_adapter` | `mbox` |

## Tests

```bash
python3.13 -m unittest discover -s tests -t tests
```

Coverage: CLI contract and exit codes, workspace init and idempotency,
backup/restore with checksum, dedupe both arms, scoring with evidence,
suppression, the send guard (unapproved, edited-after-approval, suppressed,
inferred contact, missing jurisdiction, idempotency replay, adapter failure and
reconcile), inbox sync (threading, auto-replies, permanent versus transient
bounces, dedupe, unmatched mail, re-matching), reply classification guards,
follow-up limits and cancellation, job claim and lease reclaim, sent-history
import, opportunity transitions, meeting `.ics` rendering and booking guards,
proposal versioning, send proofs and won/lost closes, migration rollback,
export headers, installer host map, skill frontmatter lint.

## Roadmap

- **M4**: optional REST adapters (Gmail, Microsoft Graph, Google Calendar) and
  verification on a real agent host.

The bundle reads mail from an mbox export and writes meetings as `.ics` files.
Live IMAP, Gmail and calendar adapters are not in this tree; when they arrive
they belong behind the same `inbox sync` and `meetings create` seams.

## Licence

MIT. See `LICENSE`. The product design rationale is in `docs/PRD.md`; the
structural decisions are recorded in `docs/adr/`.
