# Pipeline stages and the command that moves them

| Stage | Moved by |
|---|---|
| `DISCOVERED` | `leads add` / `leads import-csv` / `leads import-json` |
| `RESEARCHED` | `research add` (a fact) |
| `CONTACTABLE` | `contact add` with a verified address |
| `DRAFT_READY` | `outreach draft-record` |
| `APPROVED_TO_SEND` | `outreach approve` |
| `CONTACTED` | `outreach send` returning `ACCEPTED`, or `outreach reconcile --outcome accepted` |

Later stages (`REPLIED`, `INTERESTED`, `QUALIFIED`, `MEETING_BOOKED`,
`PROPOSAL_SENT`, `WON`, `LOST`) arrive with M2 and M3. Do not set them by hand.

## Reading the state

```bash
acq status --json
acq leads list --campaign <id> --stage CONTACTABLE --json
```

The stage is what the runtime recorded, not what the conversation implies. A
draft with no approval is still `DRAFT_READY`.

## Scores

`fit_score` (0-100) and `score_confidence` (0-1) answer different questions:
how promising versus how well-evidenced. A 78 with 0.31 confidence is a lead
worth one cheap check, not a lead worth a personalized proposal.

Component weights: niche 0.30, location 0.20, observed need 0.20,
contactability 0.15, engagement 0.15. Every non-zero component reports the
evidence ids behind it; inspect them before repeating a claim in a draft.
