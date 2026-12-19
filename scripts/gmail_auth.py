"""Run the Gmail OAuth flow once and create token.json.

Usage: python scripts/gmail_auth.py
"""

import os
import sys
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

ROOT = Path(__file__).resolve().parent.parent
CREDENTIALS = ROOT / "credentials.json"
TOKEN = ROOT / "token.json"
SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
]


def main():
    if not CREDENTIALS.exists():
        sys.exit(f"credentials.json introuvable : {CREDENTIALS}")
    flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS), SCOPES)
    creds = flow.run_local_server(port=0)
    TOKEN.write_text(creds.to_json())
    os.chmod(TOKEN, 0o600)
    print(f"token.json créé : {TOKEN}")


if __name__ == "__main__":
    main()
