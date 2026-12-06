# Evidence model

## Rows

`business_evidence` holds facts: `field_name`, `value_json`, `confidence`,
`observed_at`, `source_id`. `hypotheses` holds interpretations: `text`,
`basis_json` (evidence ids), `confidence`.

Useful field names: `observation`, `need`, `category`, `name`, `domain`,
`phone`, `address`, `locality`, `region`.

- `observation`: something the page shows ("no visible booking form").
- `need`: an observed gap a campaign could address ("booking is phone-only").
- `category`: how the business describes itself ("dental clinic").

## Source quality

Confidence multiplies source quality by recency by evidence count:

| source_type | weight |
|---|---|
| government_register | 0.95 |
| official_website | 0.92 |
| user_dataset | 0.85 |
| licensed_directory | 0.80 |
| open_dataset | 0.72 |
| manual | 0.70 |
| search_result | 0.50 |

Recency: 1.0 within 30 days, 0.85 within 180, 0.70 within a year, 0.50 older.
Count factor: `min(1.0, 0.5 + 0.15 * sources)`.

A single observation from a search snippet is a weak basis for personalization.
Two independent observations from the business's own site are a strong one.

## Writing an observation that survives review

Bad: "Probably needs SEO because it is a dentist."

Good: "Homepage has no meta description and advertises a 2019 offer; the
services page has not been updated since 2021." — `observed_at` set to the
retrieval date, `source_url` pointing at the page.

The first is a hypothesis about a category. The second is a fact that a
skeptical reader can verify in one click, which is what makes a personalized
message credible rather than creepy.
