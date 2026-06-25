"""Fetches job-alert emails over IMAP.

Deliberately reads the alert emails the candidate already signed up to
receive from StepStone/Indeed/LinkedIn, rather than scraping those sites
directly - this keeps the tool within each platform's terms of service.
"""
from __future__ import annotations

import email
import imaplib
from dataclasses import dataclass
from email.message import Message

from job_search.config import EmailConfig


@dataclass
class RawAlertEmail:
    source: str
    message: Message


def _decode_first_text_html(msg: Message) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                payload = part.get_payload(decode=True)
                charset = part.get_content_charset() or "utf-8"
                return payload.decode(charset, errors="replace")
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                payload = part.get_payload(decode=True)
                charset = part.get_content_charset() or "utf-8"
                return payload.decode(charset, errors="replace")
        return ""
    payload = msg.get_payload(decode=True)
    if payload is None:
        return ""
    charset = msg.get_content_charset() or "utf-8"
    return payload.decode(charset, errors="replace")


def fetch_alert_emails(config: EmailConfig, mark_seen: bool = True) -> list[RawAlertEmail]:
    """Connects via IMAP, fetches unseen mail from any configured alert sender."""
    results: list[RawAlertEmail] = []

    with imaplib.IMAP4_SSL(config.imap_host, config.imap_port) as conn:
        conn.login(config.username, config.password)
        conn.select(config.mailbox)

        for source, sender_addresses in config.senders.items():
            for sender in sender_addresses:
                status, data = conn.search(None, "UNSEEN", f'FROM "{sender}"')
                if status != "OK":
                    continue
                ids = data[0].split()
                for msg_id in ids:
                    fetch_flags = "(RFC822)" if mark_seen else "(BODY.PEEK[])"
                    status, msg_data = conn.fetch(msg_id, fetch_flags)
                    if status != "OK":
                        continue
                    raw_bytes = msg_data[0][1]
                    msg = email.message_from_bytes(raw_bytes)
                    results.append(RawAlertEmail(source=source, message=msg))

    return results


def get_html_body(raw: RawAlertEmail) -> str:
    return _decode_first_text_html(raw.message)
