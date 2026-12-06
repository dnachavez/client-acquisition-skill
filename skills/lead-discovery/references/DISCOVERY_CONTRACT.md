# Discovery contract

## One record

```json
{
  "name": "Example Dental Studio",
  "domain": "https://example-dental.test",
  "email": "hello@example-dental.test",
  "phone": "+63 32 555 0100",
  "street_address": "12 Gorordo Ave",
  "city": "Cebu City",
  "region": "Cebu",
  "country_code": "PH",
  "external_id": "dir-88123"
}
```

`name` is required. Everything else is optional but the score depends on it:
without a locality there is no location fit, without evidence there is no
confidence.

## CSV columns

`business_name, website, phone, address, city, region, country_code, email,
contact_name, contact_role, source_url, source_type, provider, license,
rights_note, external_id, category`

Header aliases are accepted (`name`, `domain`, `locality`, `country`), unknown
columns are rejected with exit code 2 and the list of known columns.

## Response

```json
{
  "ok": true,
  "campaign_id": "cmp_...",
  "source_id": "src_...",
  "created": 9,
  "existing": 3,
  "needs_review": 1,
  "results": [{"business_id": "biz_...", "outcome": "created", "opportunity_id": "opp_..."}]
}
```

`needs_review` means a probable duplicate was stored but not merged. Surface it
to the user with the candidate id in `review_reason`; do not resolve it by
editing rows.

## Matching order

1. normalised domain
2. normalised phone
3. provider external id
4. exact normalised name plus address
5. fuzzy name similarity at or above 0.86 → review queue

Step 5 never merges. Merging two real businesses costs the user a client; a
review row costs a minute.
