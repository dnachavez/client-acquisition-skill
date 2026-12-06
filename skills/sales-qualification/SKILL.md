---
name: sales-qualification
description: >
  Decide whether an interested prospect is worth a proposal, record the evidence
  behind that judgment, and move the opportunity to QUALIFIED. Use when the user
  asks whether a lead is qualified, whether to write a proposal, what to ask a
  prospect, or how to compare interested prospects.
license: MIT
compatibility: >
  Requires the acq CLI and a workspace with a recorded reply. Qualification
  stops at a recorded stage; meetings and proposals are the proposal-close skill.
metadata:
  bundle: client-acquisition
  version: "0.3.0"
  stage: qualification
---

# Sales qualification

Qualification is a decision about fit, authority, need and timing, made from
what the prospect actually said. It is not a feeling about the conversation.

## Read first

```bash
acq opportunities show --id <opp_id> --json
acq replies list --opportunity <opp_id> --json
```

`show` returns the business, contacts, messages, replies and follow-ups. Read
the reply bodies from the stored `.eml` files before deciding anything; the
classification is a summary, not the evidence.

## Qualify or not

Four questions, each answerable from stored text:

| Question | Evidence you need |
|---|---|
| Is there a real need? | the prospect named a problem, not just polite interest |
| Can they decide? | the person replying can approve the work, or names who can |
| Is there a budget signal? | they asked about price, scope, or timing |
| Is the timing live? | they named a window, an event, or a deadline |

Two answers with evidence plus a plausible route to the other two is enough to
qualify. Zero answers is not; it is a `QUESTION` reply that has not been
answered yet.

Record judgments through the runtime, never by editing the stage in your head:

```bash
acq opportunities transition --id <opp_id> --stage QUALIFIED \
  --reason "asked for a fixed-price proposal for March" \
  --evidence <ev_id> --json
```

The transition needs evidence ids that belong to this business. A transition
without them is refused, which is the point.

## Disqualify deliberately

```bash
acq opportunities transition --id <opp_id> --stage NOT_INTERESTED --json
acq opportunities transition --id <opp_id> --stage LOST --reason "budget moved to next year" --json
```

Say why in `--reason`. A stage with no reason teaches nobody anything.

## Write the brief

Before handing off, produce a short brief: what they asked for, who decides,
the constraint they named, the next commitment, and the open question. If the
brief needs a number you cannot source, leave the number out and say so.

## Boundaries

- Do not qualify on enthusiasm alone, and do not promise a discount, a deadline
  or a deliverable to move the stage.
- Do not infer budget from a business's size; ask, or record it as a hypothesis.
- When the next step is a meeting, record it with the proposal-close skill. The
  brief is still what you hand to the user; the stage is what the runtime keeps.

Read `references/QUALIFICATION.md` before scoring a prospect or disagreeing
with the user about fit.
