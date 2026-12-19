"""Collect replies to every sent application into data/reponses.csv.

Usage: python scripts/fetch_replies.py

For each inbox/<dossier>/sent.json and inbox/<dossier>/relance_<N>/sent.json, reads the
Gmail thread and keeps every message that is not one of mine. data/reponses.csv is rewritten on each run.
"""

import base64
import csv
import html
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

ROOT = Path(__file__).resolve().parent.parent
TOKEN = ROOT / "token.json"
INBOX = ROOT / "inbox"
SUIVI = ROOT / "data" / "suivi.csv"
REPONSES = ROOT / "data" / "reponses.csv"
SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
]
QUOTE_START = re.compile(
    r"^(On .+ wrote:|Le .+ a écrit\s?:|Am .+ schrieb .+:|-----Original Message-----|De\s?: .+)$",
    re.IGNORECASE,
)


def gmail_service():
    if not TOKEN.exists():
        sys.exit("token.json introuvable : lance d'abord python scripts/gmail_auth.py")
    creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            TOKEN.write_text(creds.to_json())
        else:
            sys.exit("token.json invalide : relance python scripts/gmail_auth.py")
    return build("gmail", "v1", credentials=creds)


def decode(data):
    return base64.urlsafe_b64decode(data.encode()).decode("utf-8", errors="replace")


def find_part(payload, mime):
    if payload.get("mimeType") == mime and payload.get("body", {}).get("data"):
        return decode(payload["body"]["data"])
    for part in payload.get("parts", []) or []:
        found = find_part(part, mime)
        if found:
            return found
    return None


def message_text(payload):
    text = find_part(payload, "text/plain")
    if text is None:
        raw_html = find_part(payload, "text/html") or ""
        raw_html = re.sub(r"(?is)<(script|style).*?</\1>", "", raw_html)
        raw_html = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", raw_html)
        text = html.unescape(re.sub(r"<[^>]+>", "", raw_html))
    lines = []
    for line in text.splitlines():
        if QUOTE_START.match(line.strip()):
            break
        if not line.lstrip().startswith(">"):
            lines.append(line.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def suivi_by_dossier():
    if not SUIVI.exists():
        return {}
    with SUIVI.open(newline="", encoding="utf-8") as f:
        return {row["dossier"]: row for row in csv.DictReader(f)}


def main():
    service = gmail_service()
    suivi = suivi_by_dossier()
    rows = []
    sent_paths = sorted(INBOX.glob("*/sent.json")) + sorted(INBOX.glob("*/relance_*/sent.json"))
    for sent_path in sent_paths:
        folder = sent_path.parent
        dossier = folder.parent.name if folder.name.startswith("relance_") else folder.name
        sent = json.loads(sent_path.read_text(encoding="utf-8"))
        info = suivi.get(dossier, {})
        thread = service.users().threads().get(userId="me", id=sent["threadId"], format="full").execute()
        for msg in thread.get("messages", []):
            if msg["id"] == sent["id"] or "SENT" in msg.get("labelIds", []):
                continue
            when = datetime.fromtimestamp(int(msg["internalDate"]) / 1000)
            rows.append(
                {
                    "dossier": dossier,
                    "recruteur": info.get("nom", ""),
                    "entreprise": info.get("entreprise", ""),
                    "date": when.isoformat(timespec="minutes"),
                    "texte": message_text(msg["payload"]),
                }
            )

    REPONSES.parent.mkdir(parents=True, exist_ok=True)
    with REPONSES.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["dossier", "recruteur", "entreprise", "date", "texte"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} réponse(s) enregistrée(s) dans {REPONSES}")


if __name__ == "__main__":
    main()
