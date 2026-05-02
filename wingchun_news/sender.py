"""Email sending (currently stubbed: writes to outbox/)."""
from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

# TODO: wire up real SMTP delivery.
# Env vars to use when implementing send_email():
#   SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, EMAIL_FROM, EMAIL_TO
ENV_VARS = ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS",
            "EMAIL_FROM", "EMAIL_TO")


def send_email(subject: str, html_body: str, *, outbox: Path,
               now: datetime | None = None) -> Path:
    """Stub: write the digest to outbox/YYYY-MM-DD.html and log intent.

    Returns the path of the written file.
    """
    now = now or datetime.now(timezone.utc)
    outbox.mkdir(parents=True, exist_ok=True)
    out_path = outbox / f"{now.strftime('%Y-%m-%d')}.html"
    out_path.write_text(html_body)

    # Inspect (but don't use) configured env vars for visibility.
    configured = {k: bool(os.environ.get(k)) for k in ENV_VARS}
    log.info("email would be sent | subject=%r | to=%s | smtp_configured=%s",
             subject, os.environ.get("EMAIL_TO", "<unset>"), configured)
    log.info("digest written to %s", out_path)
    return out_path
