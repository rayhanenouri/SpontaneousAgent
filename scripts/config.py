"""Local settings, read from the environment or from the project's .env file.

Nothing personal is hard-coded in the scripts: the sender address and the CV
file name live in .env (git-ignored). See .env.example.
"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path):
    """Minimal .env reader: KEY=VALUE lines; never overrides the real environment."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        os.environ.setdefault(key, value.strip().strip("\"'"))


load_dotenv(ROOT / ".env")

# Gmail address that sends the applications: its own messages are never counted as replies.
SENDER_EMAIL = os.environ.get("SENDER_EMAIL", "").strip().lower()
# File name of the CV in CV/fr/ and CV/en/; it is also the attachment name the recruiter sees.
CV_FILENAME = os.environ.get("CV_FILENAME", "CV.pdf").strip()
