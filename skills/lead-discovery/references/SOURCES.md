# Permitted discovery sources

Ordered by how much provenance you can honestly attach.

1. **Official business websites.** Best evidence: the business states its own
   name, address, hours and contact channels. Record the URL and retrieval time.
2. **Government or official registers**, where their licence permits reuse.
   Record the licence in the import.
3. **Open or licensed directories** with explicit database reuse rights. OSM
   data is ODbL: attribution and share-alike obligations travel with exports, so
   record `--license ODbL` and keep the provenance file with the leads.
4. **Datasets the user provides.** Import them with `--source-type user_dataset`.
5. **Search results** to *locate* official sources — not as the stored fact.
   Store the business site you reached, not the search snippet.

## Google Maps and Places

Do not build a lead database from Maps or Places content. Google's terms
prohibit scraping and bulk export of place data, and copying names, addresses or
reviews out of the service conflicts with what this tool does: persist and export
a durable list. The bundle ships no Maps adapter on purpose. If the user asks for
one, explain the licensing conflict rather than looking for a workaround.

Public Nominatim has strict usage rules and forbids systematic POI harvesting.
For bulk local data, use a licensed extract or a commercial provider instead of
hammering public geocoding.

## What not to do

- No scraping of a site that forbids it, and no bypassing a paywall or captcha.
- No purchased contact lists that cannot name their origin.
- No guessing an email address and calling it a lead: that is enrichment, and an
  inferred address stays `unverified_inference`.
- No "I found 50" when 12 were real.
