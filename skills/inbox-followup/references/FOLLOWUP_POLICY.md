# Follow-up policy

A follow-up exists to add information or ask one clear question. It does not
exist to remind someone that you emailed.

## Timing

- Default delay is 72 hours after the last accepted message; set it per
  campaign with `--delay-hours` or `--due-at` when the user asks for a date.
- `max_followups` (default 2) caps the sequence. When the cap is reached the
  runtime refuses another one; raising the cap is a deliberate edit to
  `config.json`, not a workaround.
- The campaign's `follow_up_limit` is a per-day send cap enforced by the send
  guard. It is not a per-thread limit.

## Cancellation

- A human reply cancels pending follow-ups and their jobs automatically.
- An auto-reply does not. The person has not read the message.
- A bounce or an opt-out ends the sequence permanently; the suppression list is
  checked again at send time.
- Moving an opportunity past the follow-up window cancels the reminder the next
  time `jobs run` executes it.

## What a follow-up may say

- One new piece of information, one observation, or one question.
- A reference to the earlier message in one clause, not a summary of it.
- The same opt-out path as the first message.

Never write: "just checking in", "bumping this", "did you see my last email",
manufactured deadlines, or a claim that the earlier message was ignored. Never
pretend a previous conversation happened.

## Compliance

- A follow-up is a new send: it needs its own draft and its own approval.
- Keep the campaign's sender identity, postal address and opt-out mechanism on
  every message; the compliance gate blocks a campaign that lacks them.
- Suppression outranks the schedule. If the recipient asked to stop between the
  first message and the follow-up, the send fails at the claim, which is the
  correct outcome.
- Retention follows the campaign's `retention_policy`. Deleting a prospect on
  request also means deleting the stored raw mail for that thread.
