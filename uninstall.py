#!/usr/bin/env python3
"""Remove skills recorded in the installer manifest, and nothing else."""

import argparse
import json
import shutil
import sys
from pathlib import Path

from install import HOST_PATHS, MANIFEST_NAME, resolved_destination


def build_parser():
    parser = argparse.ArgumentParser(description="Uninstall the client-acquisition skill bundle")
    parser.add_argument("--host", choices=sorted(HOST_PATHS), required=True)
    parser.add_argument("--scope", choices=["user", "project"], default="user")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--dest")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    destination = (
        Path(args.dest).expanduser()
        if args.dest
        else resolved_destination(args.host, args.scope, args.project_root)
    )
    manifest_path = destination / MANIFEST_NAME
    report = {"ok": True, "destination": str(destination), "removed": [], "dry_run": args.dry_run}
    if not manifest_path.exists():
        report["ok"] = False
        report["error"] = f"no install manifest at {manifest_path}"
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(f"error: {report['error']}", file=sys.stderr)
        return 1

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for entry in manifest.get("entries", []):
        target = Path(entry["path"]).resolve() if not Path(entry["path"]).is_symlink() else Path(entry["path"])
        if Path(entry["path"]).parent != destination and target.parent != destination:
            continue
        report["removed"].append(entry["path"])
        if args.dry_run:
            continue
        if Path(entry["path"]).is_symlink():
            Path(entry["path"]).unlink()
        elif Path(entry["path"]).is_dir():
            shutil.rmtree(entry["path"])

    if not args.dry_run:
        manifest_path.unlink()

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        for path in report["removed"]:
            print(f"removed {path}")
        if args.dry_run:
            print("dry run: nothing was removed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
