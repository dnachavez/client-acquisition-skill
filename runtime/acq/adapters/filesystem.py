"""Filesystem adapter: writes a .eml file instead of sending anything.

This is the M1 default because it needs no credentials. It records an artifact;
it does not control what the user does with that file afterwards.
"""

from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

from .base import EmailAdapter, SendResult, register


@register
class FilesystemAdapter(EmailAdapter):
    name = "filesystem"

    def send(self, payload):
        outbox = Path(self.workspace) / "attachments" / "outbox"
        outbox.mkdir(parents=True, exist_ok=True)
        message = EmailMessage()
        message["From"] = payload.get("from") or "unknown@invalid"
        message["To"] = payload["to"]
        message["Subject"] = payload["subject"]
        message["Date"] = formatdate(localtime=False)
        message["Message-ID"] = make_msgid(domain="acq.invalid")
        if payload.get("reply_to"):
            message["List-Unsubscribe"] = f"<mailto:{payload['reply_to']}>"
        message.set_content(payload["body"])

        stem = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}-{payload['draft_id']}"
        path = outbox / f"{stem}.eml"
        path.write_bytes(bytes(message))
        return SendResult(
            status="ACCEPTED",
            provider_id=f"file:{path.name}",
            detail={"path": str(path)},
        )
