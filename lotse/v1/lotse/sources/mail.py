"""Postfach lesen, ohne etwas zu verändern.

IMAP: Ordner wird mit readonly geöffnet und mit BODY.PEEK gelesen, Mails bleiben ungelesen.
Microsoft Graph: nur GET auf Nachrichten (Rolle „Application Mail.Read“, auf das Support-Postfach beschränkt).
"""
from __future__ import annotations

import email
import hashlib
import imaplib
from datetime import datetime, timedelta, timezone
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime
from typing import Iterator

import httpx

from ..config import Config
from ..text import html_to_text


def _h(v: str | None) -> str:
    return str(make_header(decode_header(v))) if v else ""


def parse_raw(raw: bytes) -> dict:
    m = email.message_from_bytes(raw)
    body, html_body = "", ""
    for part in m.walk() if m.is_multipart() else [m]:
        if part.get_content_maintype() == "multipart" or part.get_filename():
            continue
        payload = part.get_payload(decode=True) or b""
        text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        if part.get_content_type() == "text/plain" and not body:
            body = text
        elif part.get_content_type() == "text/html" and not html_body:
            html_body = text
    if not body and html_body:
        body = html_to_text(html_body)[0]
    try:
        received = parsedate_to_datetime(m["Date"]).astimezone(timezone.utc)
    except Exception:
        received = datetime.now(timezone.utc)
    mid = m.get("Message-ID") or hashlib.sha1(raw[:4000]).hexdigest()
    return {"id": mid.strip(), "sender": parseaddr(_h(m.get("From")))[1].lower(), "subject": _h(m.get("Subject")),
            "body": body.strip(), "received": received.isoformat(timespec="minutes")}


def imap_mails(cfg: Config) -> Iterator[dict]:
    since = (datetime.now() - timedelta(days=cfg.mail_days)).strftime("%d-%b-%Y")
    with imaplib.IMAP4_SSL(cfg.imap_host, cfg.imap_port) as im:
        im.login(cfg.imap_user, cfg.imap_password)
        im.select(cfg.imap_folder, readonly=True)
        _, data = im.search(None, "SINCE", since)
        for num in data[0].split()[-300:]:
            _, msg = im.fetch(num, "(BODY.PEEK[])")
            if msg and isinstance(msg[0], tuple):
                yield parse_raw(msg[0][1])


GRAPH = "https://graph.microsoft.com/v1.0"


def graph_token(http: httpx.Client, cfg: Config) -> str:
    r = http.post(
        f"https://login.microsoftonline.com/{cfg.graph_tenant}/oauth2/v2.0/token",
        data={"client_id": cfg.graph_client_id, "client_secret": cfg.graph_client_secret,
              "scope": "https://graph.microsoft.com/.default", "grant_type": "client_credentials"},
    )
    r.raise_for_status()
    return r.json()["access_token"]


def graph_mails(cfg: Config, transport: httpx.BaseTransport | None = None) -> Iterator[dict]:
    with httpx.Client(timeout=30, transport=transport) as http:
        h = {"Authorization": f"Bearer {graph_token(http, cfg)}", "Prefer": 'outlook.body-content-type="text"'}
        since = (datetime.now(timezone.utc) - timedelta(days=cfg.mail_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        url = (f"{GRAPH}/users/{cfg.graph_mailbox}/mailFolders/inbox/messages"
               f"?$top=50&$filter=receivedDateTime ge {since}&$orderby=receivedDateTime desc"
               "&$select=internetMessageId,from,subject,body,receivedDateTime")
        n = 0
        while url and n < 300:
            r = http.get(url, headers=h)
            r.raise_for_status()
            d = r.json()
            for m in d.get("value", []):
                n += 1
                yield {"id": m.get("internetMessageId") or m["id"],
                       "sender": ((m.get("from") or {}).get("emailAddress") or {}).get("address", "").lower(),
                       "subject": m.get("subject") or "", "body": (m.get("body") or {}).get("content", "").strip(),
                       "received": m["receivedDateTime"][:16] + "+00:00"}
            url = d.get("@odata.nextLink")


def mails(cfg: Config) -> Iterator[dict]:
    if cfg.mail_mode == "imap":
        yield from imap_mails(cfg)
    elif cfg.mail_mode == "graph":
        yield from graph_mails(cfg)
