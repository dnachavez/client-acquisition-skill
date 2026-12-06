---
name: client-acquisition
description: >
  Run a local client acquisition pipeline end to end: define a campaign, find
  and research prospects, score the evidence, draft outreach, and send only
  after the user approves a specific draft. Use when the user asks for clients,
  leads, prospects, a sales pipeline, or what to do next with an existing
  campaign.
license: MIT
compatibility: >
  Requires a local shell and Python 3.11+ to run the acq CLI, plus filesystem
  access for the SQLite workspace. Discovery quality depends on the network or
  browser capability the host provides.
metadata:
  bundle: client-acquisition
  version: "0.3.0"
  stage: orchestrator
---

# Client acquisition

The runtime owns the facts. Do not track a prospect's stage, contact status or
approval state from memory: read it from `acq` and write changes through `acq`.

## Before anything else

```bash
acq doctor --json
```

- `workspace.exists` false: run `acq init`, then `acq doctor --json` again.
- `runtime.python` below 3.11: stop and report the interpreter gap.
- `capabilities.adapters` lists only `filesystem`: sending produces `.eml`
  files, not mail. Say so before drafting.

## Route the request

| User says | Do this |
|---|---|
| "find me clients in X" | `acq campaign create`, then the lead-discovery skill |
| "research these prospects" | lead-enrichment skill |
| "which ones should I contact" | `acq leads score --campaign <id>` |
| "draft emails" | outreach skill |
| "send these" | outreach skill, approval first |
| "where does this stand" | `acq status --json`, `acq leads list --campaign <id>` |
| "who replied / check the inbox" | inbox-followup skill: `acq inbox sync`, `acq replies list` |
| "who should I follow up with" | inbox-followup skill: `acq followups due`, `acq jobs run` |
| "is this lead worth a proposal" | sales-qualification skill: `acq opportunities show`, then transition |
| "book a call with them" | proposal-close skill: `acq meetings create` |
| "write / send / revise the proposal" | proposal-close skill: `acq proposals create`, `revise`, `mark-sent` |
| "we won / lost this one" | proposal-close skill: `acq opportunities win` or `lose` |

Read `references/ROUTING.md` for the command-per-intent mapping and
`references/SAFETY.md` before touching any prospect page or email text.
`references/PIPELINE.md` maps stages to the command that moves them.

## First campaign

```bash
acq campaign create --niche "dental clinic" --location "Cebu City" \
  --jurisdiction PH --sender-identity "..." --sender-address "..." \
  --opt-out "reply STOP" --retention "24 months" --json
```

Keep the returned `campaign.id`. Every later command takes it. Compliance is
checked at send time, so a campaign without those fields is a dead end, not a
warning to ignore.

## Minimum loop

1. Persist candidates with provenance (lead-discovery).
2. Record observations, separate facts from hypotheses (lead-enrichment).
3. Score: `acq leads score --campaign <id> --json`.
4. Draft and record: `acq outreach draft-record ... --json`.
5. Ask the user to approve that exact draft, then `acq outreach approve`.
6. `acq outreach send --dry-run` first, then send.
7. Sync the inbox, then classify each reply by what it says (inbox-followup).
8. Qualify only with evidence, then record the transition (sales-qualification).
9. Book the meeting with its `.ics`, then version the proposal (proposal-close).
10. Record the close only when the outcome is known (proposal-close).

## Rules

- Report `fit_score` and `score_confidence` separately. Never present a weak
  score as a strong one.
- Every numeric claim in a draft must trace to a stored observation.
- A draft is not a contact. Only an `ACCEPTED` message moves an opportunity to
  `CONTACTED`.
- Exit code 3 means a precondition blocked the action. Report the blocking
  reason; do not retry with different flags hoping to pass the gate.
- Exit code 6 on an idempotency key means the key was reused for different
  content. Use a new key per intended send.
- An `UNKNOWN` send is resolved by the human, not by a retry.
- A reply is state, not conversation: sync it, then classify it. An auto-reply
  never counts as an answer.
- A follow-up is a new send with its own approval. A fired job is a prompt to
  write one, not permission to send it.
