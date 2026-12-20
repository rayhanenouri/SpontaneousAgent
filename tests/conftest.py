"""Shared fixtures: an isolated fake project on disk and a fake Gmail client.

No test touches the real project data, token.json or the network: the
scripts' path constants are redirected to tmp_path and every
gmail_service() returns a FakeGmail.
"""

import csv
import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

# Neutral settings, set before the scripts import config.py (setdefault never overrides them).
os.environ["SENDER_EMAIL"] = "me@example.com"
os.environ["CV_FILENAME"] = "CV.pdf"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import check_history
import send
import send_draft

from fake_gmail import FakeGmail

REAL_GMAIL_SERVICE = send.gmail_service
DEMO_URL = "https://demo.example.com/agent/"
OTHER_DEMO_URL = "https://demo.example.com/rag/"
NOT_A_DEMO_URL = "https://www.linkedin.com/in/jane-doe/"

DEMOS_MD = f"""# Demos

| Project | What it proves | URL (fr) | URL (en) |
|---|---|---|---|
| Agent | Function calling under human validation | {DEMO_URL} | {DEMO_URL} |
| RAG | Retrieval on technical docs | {OTHER_DEMO_URL} | {OTHER_DEMO_URL} |

## Other links (not demos)
- LinkedIn: {NOT_A_DEMO_URL}
"""


def days_ago(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


class Project:
    """A throw-away copy of the project layout, under tmp_path."""

    def __init__(self, root: Path):
        self.root = root
        for lang in ("fr", "en"):
            (root / "CV" / lang).mkdir(parents=True)
            (root / "CV" / lang / "CV.pdf").write_bytes(b"%PDF-1.4 fake cv " + lang.encode())
        (root / "memory").mkdir()
        (root / "memory" / "demos.md").write_text(DEMOS_MD, encoding="utf-8")
        (root / "data").mkdir()
        self.write_suivi([])

    # --- data/suivi.csv -------------------------------------------------------
    def write_suivi(self, rows):
        with (self.root / "data" / "suivi.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=send.FIELDS)
            writer.writeheader()
            for r in rows:
                writer.writerow({k: r.get(k, "") for k in send.FIELDS})

    def suivi(self):
        with (self.root / "data" / "suivi.csv").open(newline="", encoding="utf-8") as f:
            return {r["dossier"]: r for r in csv.DictReader(f)}

    @staticmethod
    def row(dossier, email, statut="a_rediger", entreprise=None, date_="", nb="0"):
        return {
            "dossier": dossier,
            "nom": "Alex Martin",
            "entreprise": entreprise or "Acme Robotics",
            "pays": "France",
            "email": email,
            "source_email": "apollo_people_match",
            "statut": statut,
            "date": date_,
            "nb_relances": nb,
            "priorite": "1",
        }

    # --- inbox/ folders -------------------------------------------------------
    def folder(self, dossier, relance=None):
        path = self.root / "inbox" / dossier
        if relance is not None:
            path = path / f"relance_{relance}"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def write_json(self, folder, name, data):
        (folder / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def history(self, folder, to="alex.martin@acme-robotics.com", age_hours=0, **extra):
        """historique.json as check_history.py writes it, generated age_hours ago."""
        when = (datetime.now() - timedelta(hours=age_hours)).isoformat(timespec="seconds")
        data = {"email": to, "genere_le": when, "envoyes": [], "reponses": [], **extra}
        self.write_json(folder, "historique.json", data)
        return data

    def final(self, folder, history=True, **overrides):
        """final.json; also a fresh historique.json for its recipient unless history=False
        or the test already wrote one."""
        data = {
            "to": "alex.martin@acme-robotics.com",
            "subject": "Agent evaluation for your Studio deployments",
            "body": f"Hello,\n\nA proposal.\n\nCV attached, live demo: {DEMO_URL}\n\nBest regards,",
            "cv_lang": "en",
            "demo_url": DEMO_URL,
        }
        data.update(overrides)
        self.write_json(folder, "final.json", data)
        if history and not (folder / "historique.json").exists():
            self.history(folder, to=data["to"])
        return data


@pytest.fixture
def project(tmp_path, monkeypatch):
    proj = Project(tmp_path)
    monkeypatch.setattr(send, "ROOT", tmp_path)
    monkeypatch.setattr(send, "SUIVI", tmp_path / "data" / "suivi.csv")
    monkeypatch.setattr(send, "DEMOS", tmp_path / "memory" / "demos.md")
    monkeypatch.setattr(send, "TOKEN", tmp_path / "token.json")
    monkeypatch.setattr(send, "CV_NAME", "CV.pdf")
    return proj


@pytest.fixture
def gmail(monkeypatch):
    fake = FakeGmail()
    for module in (send, send_draft, check_history):
        monkeypatch.setattr(module, "gmail_service", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def no_real_gmail(monkeypatch):
    """Any attempt to build a real Gmail client fails the test."""

    def forbidden(*args, **kwargs):
        raise AssertionError("a test tried to build a real Gmail client")

    monkeypatch.setattr(send, "build", forbidden)


def run(module, *argv):
    """Run a script's main() with argv, as `python scripts/<module>.py argv...`."""
    old = sys.argv
    sys.argv = [f"{module.__name__}.py", *map(str, argv)]
    try:
        module.main()
    finally:
        sys.argv = old
