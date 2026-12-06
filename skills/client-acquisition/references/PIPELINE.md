# Pipeline stages and the command that moves them

| Stage | Moved by |
|---|---|
| `DISCOVERED` | `leads add` / `leads import-csv` / `leads import-json` |
| `RESEARCHED` | `research add` (a fact) |
| `CONTACTABLE` | `contact add` with a verified address |
| `DRAFT_READY` | `outreach draft-record` |
| `APPROVED_TO_SEND` | `outreach approve` |
| `CONTACTED` | `outreach send` returning `ACCEPTED`, or `outreach reconcile --outcome accepted` |
| `REPLIED` | `inbox sync` recording a human reply |
| `NO_RESPONSE` | `opportunities transition --stage NO_RESPONSE` on a campaign the user closed |
| `NEEDS_FOLLOWUP` | a `QUESTION` or `NOT_NOW` classification, or a due follow-up |
| `BOUNCED`, `OPTED_OUT` | a delivery report, or `replies classify --class BOUNCE|OPT_OUT` |
| `INTERESTED` | `replies classify --class POSITIVE_INTEREST` |
| `NOT_INTERESTED` | `replies classify --class NOT_INTERESTED` |
| `QUALIFIED` | `opportunities transition --stage QUALIFIED --evidence <ev_id>` |
| `MEETING_BOOKED` | `meetings create --evidence <ev_id>` |
| `PROPOSAL_DRAFT` | `proposals create`, or `proposals revise` after a send |
| `PROPOSAL_SENT` | `proposals mark-sent --message <msg_id>` |
| `WON`, `LOST` | `opportunities win|lose --evidence <ev_id>` |

## Reading the state

```bash
acq status --json
acq leads list --campaign <id> --stage CONTACTABLE --json
```

The stage is what the runtime recorded, not what the conversation implies. A
draft with no approval is still `DRAFT_READY`. `opportunities show --id` returns
the stage next to the messages and replies it came from, which is the only
sequence worth arguing about.

Judgment transitions (`INTERESTED -> QUALIFIED`, `QUALIFIED -> MEETING_BOOKED`,
`PROPOSAL_SENT -> WON|LOST`) are refused without evidence ids from the same
business. That refusal is the feature: an unqualified prospect produces a
proposal nobody asked for.

## Scores

`fit_score` (0-100) and `score_confidence` (0-1) answer different questions:
how promising versus how well-evidenced. A 78 with 0.31 confidence is a lead
worth one cheap check, not a lead worth a personalized proposal.

Component weights: niche 0.30, location 0.20, observed need 0.20,
contactability 0.15, engagement 0.15. Every non-zero component reports the
evidence ids behind it; inspect them before repeating a claim in a draft.
