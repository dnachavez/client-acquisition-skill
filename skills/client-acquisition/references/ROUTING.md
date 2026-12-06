# Where each request goes

Discovery, enrichment, outreach, inbox and qualification ship today. Meetings and
proposals arrive in M3; say that plainly instead of improvising commands that do
not exist.

| Intent | Command path |
|---|---|
| create a target list | `acq campaign create` |
| add one business | `acq leads add --campaign <id> --json-file -` |
| add many businesses | `acq leads import-csv --campaign <id> <path>` |
| see the shortlist | `acq leads list --campaign <id> --json` |
| inspect one business | `acq leads list --campaign <id> --business <biz_id>` |
| review duplicates | `acq leads dedupe --json` |
| record a fact | `acq research add --business <id> --claim "..." --source-url ...` |
| record a hunch | `acq research add --type hypothesis --basis <ev_id> ...` |
| record a contact | `acq contact add --business <id> --email ... --source-url ...` |
| rank leads | `acq leads score --campaign <id>` |
| store a draft | `acq outreach draft-record --opportunity <id> --contact <id>` |
| approve a draft | `acq outreach approve --draft <id> --by <name>` |
| test the send path | `acq outreach send --draft <id> --dry-run` |
| send | `acq outreach send --draft <id>` |
| do not contact | `acq suppress --destination <email> --reason opt_out` |
| resolve an ambiguous send | `acq outreach reconcile --list` |
| who replied | `acq inbox sync --mbox <path> --campaign <id>` then `acq replies list` |
| what a reply means | `acq replies classify --reply <id> --class <NAME>` |
| mail that matched nothing | `acq replies list --unmatched` |
| follow up next week | `acq followups create --opportunity <id> --delay-hours 168` |
| what is due today | `acq followups due`, `acq jobs run` |
| decide if a lead is worth a proposal | `acq opportunities show --id <id>`, then the sales-qualification skill |
| record a qualification | `acq opportunities transition --id <id> --stage QUALIFIED --evidence <ev_id>` |

## Routing judgment

- "Find 50 dentists in Cebu" is discovery plus a limit. Pass the limit to the
  host's own search, then persist what you actually found and report the counts.
- "Which leads are best" is `leads score`, not a fresh search.
- "Email the top 10" is ten drafts and one approval conversation, not one
  instruction with an implied yes.
- "Follow up next week" is `followups create` with a delay. Do not send it: the
  follow-up still needs a draft and an approval.
- "Who replied?" starts with a sync. Never classify a message the runtime has
  not stored, and never report a reply that is not in the list.
- "Is this one worth it?" is qualification, and the transition needs evidence
  ids from the same business.
