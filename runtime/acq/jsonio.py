"""stdout/stderr discipline for the CLI.

In --json mode exactly one JSON object goes to stdout, including failures, so a
caller can parse stdout and use the exit status for control flow. Human text and
diagnostics stay on stderr.
"""

import hashlib
import json
import sys

from .errors import UsageError


def dumps(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, default=str)


def emit(data, json_mode):
    if json_mode:
        sys.stdout.write(dumps(data) + "\n")
        return
    sys.stdout.write(render_text(data) + "\n")


def render_text(data, indent=0):
    pad = "  " * indent
    lines = []
    for key, value in data.items():
        if key == "ok":
            continue
        label = key.replace("_", " ")
        if isinstance(value, dict):
            lines.append(f"{pad}{label}:")
            lines.append(render_text(value, indent + 1))
        elif isinstance(value, list):
            lines.append(f"{pad}{label}:")
            if not value:
                lines.append(f"{pad}  (none)")
            for item in value:
                if isinstance(item, dict):
                    lines.append(f"{pad}  - " + "; ".join(f"{k}={v}" for k, v in item.items()))
                else:
                    lines.append(f"{pad}  - {item}")
        else:
            lines.append(f"{pad}{label}: {value}")
    return "\n".join(line for line in lines if line != "")


def write_err(message):
    sys.stderr.write(str(message) + "\n")


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_record(path):
    """Record payload from a file path or '-' for stdin."""
    if path == "-":
        raw = sys.stdin.read()
    else:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                raw = handle.read()
        except OSError as exc:
            raise UsageError(
                f"cannot read {path}: {exc}",
                field="--json-file",
                hint="pass a readable JSON file or '-' to read stdin",
            )
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise UsageError(
            f"invalid JSON at line {exc.lineno} column {exc.colno}: {exc.msg}",
            field="--json-file",
            hint="see schemas/ for the expected record shape",
        )


def load_records(path):
    data = load_record(path)
    if isinstance(data, dict) and "records" in data:
        data = data["records"]
    if isinstance(data, dict):
        return [data]
    if isinstance(data, list):
        return data
    raise UsageError(
        "expected a JSON object or a list of objects",
        field="--json-file",
        hint='use {"records": [...]} for a batch',
    )
