# Classifying a reply

Classify the request, not the tone. "Thanks, not right now" is `NOT_NOW`, not
`NOT_INTERESTED`, and "who is this?" is a `QUESTION`, not hostility.

| Class | When | Stage after |
|---|---|---|
| `POSITIVE_INTEREST` | asks for a call, a price, a meeting, or says yes | `INTERESTED` |
| `QUESTION` | asks something answerable before deciding | `NEEDS_FOLLOWUP` |
| `REFERRAL` | names a colleague or another address | stays `REPLIED` |
| `NOT_NOW` | defers with a time or a condition | `NEEDS_FOLLOWUP` |
| `NOT_INTERESTED` | declines | `NOT_INTERESTED` |
| `OPT_OUT` | asks not to be contacted again | `OPTED_OUT` + suppression |
| `BOUNCE` | permanent delivery failure | `BOUNCED` + suppression |
| `AUTO_REPLY` | out of office, ticket, vacation responder | unchanged |
| `UNKNOWN` | unreadable, spam, or genuinely ambiguous | unchanged |

## Hard rules

- `Auto-Submitted` (or `X-Autoreply`, `X-Autorespond`, `Precedence:
  auto_reply`) means the message is machine mail. The runtime rejects a human
  classification for it, and an auto-reply never cancels a follow-up.
- A `4.x` delivery report is a delay, not a bounce. Leave it unclassified so
  the thread stays open; only `5.x` or `Action: failed` supports `BOUNCE`.
- A referral is not interest in your offer. Record the new person as a contact
  and let the pipeline start over with them.
- One reply can answer two things. Pick the classification that decides the
  next action and put the rest in `--note`.

## Notes that survive

Write the note for someone reading the audit log in six months: what the person
asked for, what they objected to, and what you promised. Do not paraphrase the
whole message; keep it to one line of substance.

## When to stop

- `OPT_OUT` or a permanent bounce: stop all outreach to that address. Do not
  classify and then draft a "final" message.
- `NOT_INTERESTED`: no follow-up, no re-approach through another address at the
  same business in the same campaign.
- `UNKNOWN`: ask the user. A wrong `POSITIVE_INTEREST` moves a prospect into
  qualification and produces a proposal for someone who never answered.
