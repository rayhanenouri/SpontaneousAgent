"""The public templates must stay usable by the scripts as they are."""

import csv
from pathlib import Path

import send

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"


def test_suivi_template_has_the_columns_the_scripts_write():
    with (TEMPLATES / "data" / "suivi.example.csv").open(newline="", encoding="utf-8") as f:
        assert csv.DictReader(f).fieldnames == send.FIELDS


def test_demos_template_is_parsed_and_non_demo_links_are_excluded(monkeypatch):
    monkeypatch.setattr(send, "DEMOS", TEMPLATES / "memory" / "demos.example.md")
    urls = send.known_demo_urls()
    assert "https://example.com/demo-agent/" in urls
    assert not any("linkedin" in u for u in urls)
