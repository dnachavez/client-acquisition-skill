"""Workspace location and defaults.

The canonical database lives in the user's application-data directory, never in
the skill repository: the repo is installed read-only in most hosts.
"""

import json
import os
import sys
from pathlib import Path

APP_DIRNAME = "client-acquisition"

DEFAULT_CONFIG = {
    "send_policy": "require_explicit_approval",
    "allow_personal_contacts": False,
    "allow_guessed_contacts": False,
    "max_first_contacts_per_run": 20,
    "max_followups": 2,
    "followup_delay_hours": 72,
    "google_maps_enabled": False,
    "telemetry": False,
    "default_discovery_limit": 25,
    "default_export_format": "csv",
    "database": "sqlite",
    "calendar_adapter": "ics",
    "email_send_adapter": "filesystem",
    "email_read_adapter": "mbox",
    "compliance_mode": "block_if_jurisdiction_unknown",
}

SUBDIRS = (
    "exports",
    "proposals",
    "meetings",
    "backups",
    "logs",
    "attachments",
    "inbox",
    "locks",
)


def workspace_root():
    override = os.environ.get("ACQ_HOME")
    if override:
        return Path(override).expanduser()

    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_DIRNAME


class Workspace:
    def __init__(self, root=None):
        self.root = Path(root) if root else workspace_root()

    @property
    def db_path(self):
        return self.root / "client-acquisition.db"

    @property
    def config_path(self):
        return self.root / "config.json"

    def exists(self):
        return self.config_path.exists() and self.db_path.exists()

    def ensure_dirs(self):
        self.root.mkdir(parents=True, exist_ok=True)
        for name in SUBDIRS:
            (self.root / name).mkdir(exist_ok=True)
        try:
            os.chmod(self.root, 0o700)
        except OSError:
            pass

    def load_config(self):
        if not self.config_path.exists():
            return dict(DEFAULT_CONFIG)
        with open(self.config_path, "r", encoding="utf-8") as handle:
            stored = json.load(handle)
        merged = dict(DEFAULT_CONFIG)
        merged.update(stored)
        return merged

    def write_config(self, config):
        self.ensure_dirs()
        with open(self.config_path, "w", encoding="utf-8") as handle:
            json.dump(config, handle, indent=2, sort_keys=True)
            handle.write("\n")
        try:
            os.chmod(self.config_path, 0o600)
        except OSError:
            pass
