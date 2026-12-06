#!/usr/bin/env python3
"""Install the skill bundle into a host's skill discovery directory.

Host paths come from each vendor's documentation; there is no universal
directory. Claude Code reads .claude/skills/, Codex and Gemini read
.agents/skills/, Copilot reads .github/skills/ in a project and
~/.copilot/skills/ for the user, and Cursor reads .cursor/skills/.
"""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

BUNDLE = Path(__file__).resolve().parent
SKILLS = BUNDLE / "skills"
MANIFEST_NAME = ".acq-install.json"
VERSION = (BUNDLE / "VERSION").read_text(encoding="utf-8").strip()

HOST_PATHS = {
    "claude-code": {"user": "~/.claude/skills", "project": ".claude/skills"},
    "codex": {"user": "~/.agents/skills", "project": ".agents/skills"},
    "gemini": {"user": "~/.gemini/skills", "project": ".gemini/skills"},
    "copilot": {"user": "~/.copilot/skills", "project": ".github/skills"},
    "cursor": {"user": "~/.cursor/skills", "project": ".cursor/skills"},
}

HOST_MARKERS = (
    ("claude-code", "~/.claude"),
    ("codex", "~/.agents"),
    ("gemini", "~/.gemini"),
    ("copilot", "~/.copilot"),
    ("cursor", "~/.cursor"),
)


def resolved_destination(host, scope, project_root):
    template = HOST_PATHS[host][scope]
    path = Path(template).expanduser()
    if scope == "project" and not path.is_absolute():
        return Path(project_root) / path
    return path


def skill_directories():
    if not SKILLS.is_dir():
        return []
    return sorted(path for path in SKILLS.iterdir() if (path / "SKILL.md").is_file())


def detect_hosts():
    return [host for host, marker in HOST_MARKERS if Path(marker).expanduser().exists()]


def build_parser():
    parser = argparse.ArgumentParser(description="Install the client-acquisition skill bundle")
    parser.add_argument("--host", required=True, choices=sorted(HOST_PATHS) + ["auto"])
    parser.add_argument("--scope", choices=["user", "project"], default="user")
    parser.add_argument("--project-root", default=os.getcwd())
    parser.add_argument("--dest", help="override the resolved skills directory")
    parser.add_argument("--copy", action="store_true", help="copy instead of symlink")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser


def plan(host, scope, project_root, dest, mode):
    skills = skill_directories()
    if not skills:
        raise SystemExit("no skills found next to install.py")
    return {
        "host": host,
        "scope": scope,
        "destination": str(Path(dest) if dest else resolved_destination(host, scope, project_root)),
        "mode": mode,
        "skills": [skill.name for skill in skills],
        "sources": {skill.name: str(skill) for skill in skills},
    }


def emit(data, json_mode):
    if json_mode:
        print(json.dumps(data, indent=2, sort_keys=True))
        return
    print(f"host:        {data.get('host')}")
    print(f"scope:       {data.get('scope')}")
    print(f"destination: {data.get('destination')}")
    print(f"mode:        {data.get('mode')}")
    for name in data.get("skills", []):
        print(f"  - {name}")
    if data.get("dry_run"):
        print("dry run: nothing was written")
    for warning in data.get("warnings", []):
        print(f"warning: {warning}", file=sys.stderr)


def install(host, scope, project_root, dest, mode, dry_run, json_mode):
    if host == "auto":
        detected = detect_hosts()
        if not detected:
            message = (
                "no supported host directory found; pass --host and --scope explicitly. "
                "paths: "
                + ", ".join(
                    f"{name}: {paths['user']}"
                    for name, paths in HOST_PATHS.items()
                )
            )
            if json_mode:
                print(json.dumps({"ok": False, "error": message}, indent=2))
            else:
                print(f"error: {message}", file=sys.stderr)
            return 1
        host = detected[0]

    details = plan(host, scope, project_root, dest, mode)
    details["ok"] = True
    details["dry_run"] = dry_run
    details["version"] = VERSION
    details["warnings"] = []
    if dry_run:
        emit(details, json_mode)
        return 0

    destination = Path(details["destination"])
    destination.mkdir(parents=True, exist_ok=True)
    manifest_path = destination / MANIFEST_NAME
    manifest = {"bundle": "client-acquisition", "entries": []}
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            manifest = {"bundle": "client-acquisition", "entries": []}

    merged = {entry["name"]: entry for entry in manifest.get("entries", [])}
    for name, source in details["sources"].items():
        target = destination / name
        if target.is_symlink() or target.exists():
            if target.is_symlink() or target.is_dir():
                if target.is_symlink():
                    target.unlink()
                else:
                    shutil.rmtree(target)
        if mode == "symlink":
            os.symlink(source, target, target_is_directory=True)
        else:
            shutil.copytree(source, target)
        merged[name] = {"name": name, "source": source, "path": str(target), "mode": mode}

    manifest.update(
        {
            "bundle": "client-acquisition",
            "version": VERSION,
            "host": host,
            "scope": scope,
            "entries": sorted(merged.values(), key=lambda entry: entry["name"]),
        }
    )
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    emit(details, json_mode)
    return 0


def main(argv=None):
    args = build_parser().parse_args(argv)
    mode = "copy" if args.copy else "symlink"
    return install(
        args.host, args.scope, args.project_root, args.dest, mode, args.dry_run, args.json
    )


if __name__ == "__main__":
    sys.exit(main())
