"""CSV and JSON import shapes.

Imports are idempotent because upsert_business matches before inserting; the
column aliases here are the contract other tools write against.
"""

import csv
import io
import sys

from .errors import UsageError

COLUMN_ALIASES = {
    "business_name": "name",
    "business": "name",
    "company": "name",
    "name": "name",
    "website": "domain",
    "url": "domain",
    "domain": "domain",
    "phone": "phone",
    "telephone": "phone",
    "address": "street_address",
    "street_address": "street_address",
    "city": "locality",
    "locality": "locality",
    "region": "region",
    "province": "region",
    "country": "country_code",
    "country_code": "country_code",
    "email": "email",
    "contact_name": "contact_name",
    "contact_role": "contact_role",
    "source_url": "source_url",
    "source_type": "source_type",
    "provider": "provider",
    "license": "license",
    "rights_note": "rights_note",
    "external_id": "external_id",
    "category": "category",
}

KNOWN_COLUMNS = set(COLUMN_ALIASES)


def _read_text(path):
    if path == "-":
        return sys.stdin.read()
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as handle:
            return handle.read()
    except OSError as exc:
        raise UsageError(
            f"cannot read {path}: {exc}",
            field="path",
            hint="pass a readable CSV file or '-' for stdin",
        ) from exc


def parse_csv(path):
    text = _read_text(path)
    if not text.strip():
        raise UsageError("CSV file is empty", field="path")
    reader = csv.DictReader(io.StringIO(text))
    fieldnames = [name.strip().lower() for name in (reader.fieldnames or [])]
    unknown = [name for name in fieldnames if name not in KNOWN_COLUMNS]
    if unknown:
        raise UsageError(
            "unrecognised CSV columns: " + ", ".join(unknown),
            field="path",
            hint="known columns: " + ", ".join(sorted(KNOWN_COLUMNS)),
        )
    records = []
    for index, raw in enumerate(reader, start=2):
        record = {}
        for key, value in raw.items():
            if key is None:
                continue
            canonical = COLUMN_ALIASES.get(key.strip().lower())
            if canonical and value is not None and str(value).strip():
                record[canonical] = str(value).strip()
        if not record.get("name"):
            raise UsageError(
                f"row {index} has no business name",
                field="name",
                hint="add a business_name column value",
            )
        records.append(record)
    return records


def normalize_record(record):
    if not isinstance(record, dict):
        raise UsageError("each record must be an object", field="record")
    canonical = {}
    for key, value in record.items():
        mapped = COLUMN_ALIASES.get(str(key).strip().lower(), key)
        if value is not None and (not isinstance(value, str) or value.strip()):
            canonical[mapped] = value.strip() if isinstance(value, str) else value
    if not canonical.get("name"):
        raise UsageError("record has no name", field="name", hint="business_name or name")
    return canonical
