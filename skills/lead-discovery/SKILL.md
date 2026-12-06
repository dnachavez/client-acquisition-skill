---
name: lead-discovery
description: >
  Discover legitimate businesses that match a requested niche, city or region
  and persist them in the local client acquisition database with source
  provenance. Use when the user asks to find, search for, collect, build or
  expand a list of potential clients or prospects.
license: MIT
compatibility: >
  Requires the acq CLI and a local workspace. Finding businesses needs the
  host's search or browser capability; persisting them needs no network.
metadata:
  bundle: client-acquisition
  version: "0.1.0"
  stage: discovery
---

# Lead discovery

## Steps

1. `acq doctor --json` — confirm the workspace and that writing works.
2. Confirm the campaign, or create one:
   `acq campaign create --niche ... --location ... --json`.
3. Search with whatever the host provides (web search, browser, a directory the
   user supplies). Read `references/SOURCES.md` before choosing a source.
4. Persist what you found:
   - a few rows: `acq leads add --campaign <id> --json-file - --json`
   - a dataset: write a CSV and run
     `acq leads import-csv --campaign <id> ./candidates.csv --json`
5. Report counts from the CLI response: `created`, `existing`, `needs_review`.
6. If `needs_review` is non-zero, list them with `acq leads dedupe --json` and
   ask the user which are the same business. Never merge on your own.

## Rules

- One row per business, with the official website when it exists. The importer
  matches duplicates; do not pre-deduplicate by hand and do not inflate the list.
- Every imported batch is one source. Record what the source is and what its
  terms allow (`--source-type`, `--source-url`, `--license`).
- Do not scrape Google Maps, and do not build a database from Places content.
  See `references/SOURCES.md` for why and for the alternatives.
- Report what you actually found. "Found 12, of which 3 were duplicates" beats a
  claimed 50.
- Never invent a business to fill a quota.

Read `references/DISCOVERY_CONTRACT.md` for the accepted record shapes, the CSV
columns and the response fields.
