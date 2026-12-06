# Qualification criteria

## The four dimensions

**Need.** Something is costing them money, time or patients today, and they
described it themselves. A hypothesis about their website is not a need until
they react to it.

**Authority.** The person who replied can say yes, can say no, or can name the
person who will. "I will pass this to my partner" is authority information, not
a brush-off.

**Budget.** They asked what it costs, named a range, or compared it with
something they already pay for. Silence is not a budget signal.

**Timing.** They named a month, a season, an opening date, or a problem that
gets worse. "Sometime" is not timing.

## Scoring a prospect

Use three bands, and say which one and why:

| Band | Shape | Next step |
|---|---|---|
| Strong | need + authority + timing, budget open | proposal after one scoping question |
| Workable | need + one of authority/timing | one question, then decide |
| Thin | politeness or curiosity only | answer the question, do not propose |

Do not convert a band into a number. The runtime's `fit_score` is about the
business matching the campaign, not about this conversation, and mixing the two
misleads the user.

## Roadblocks, not rejections

- "Send information" is a request, not a decision. Send one page, then ask one
  question.
- "No budget this quarter" with a date is `NOT_NOW`, and the date belongs in the
  reason and in a follow-up.
- "We already have someone" is `NOT_INTERESTED` unless they ask what else you do.
- A referral is a new thread. Qualify the referred person separately; do not
  transfer the first person's interest.

## What never happens

- A stage change without evidence.
- A `QUALIFIED` prospect with no recorded need.
- A promise about price, scope or delivery date made to advance the stage.
- More than one qualification conversation running in the same thread without
  recording it: the next reader sees only the runtime state.
