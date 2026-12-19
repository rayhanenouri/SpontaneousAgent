"""Guardrails of scripts/send.py: it only ever creates a Gmail DRAFT, and refuses
whenever the email would break a rule (refusal, duplicate, early relance, bad demo URL)."""

import json
from datetime import date

import pytest

import send

from conftest import DEMO_URL, NOT_A_DEMO_URL, OTHER_DEMO_URL, days_ago, run

TO = "alex.martin@acme-robotics.com"


def assert_nothing_created(gmail):
    assert gmail.created == []
    assert gmail.sent == []


# --- happy paths ---------------------------------------------------------------


def test_first_email_creates_a_draft_and_never_sends(project, gmail):
    project.write_suivi([project.row("alex_acme", TO)])
    folder = project.folder("alex_acme")
    project.final(folder)

    run(send, folder)

    assert len(gmail.created) == 1
    assert gmail.sent == [], "send.py must never send"
    row = project.suivi()["alex_acme"]
    assert row["statut"] == "brouillon_gmail"
    assert row["date"] == date.today().isoformat()
    info = json.loads((folder / "draft.json").read_text())
    assert info["draft_id"] == "draft-1"
    assert info["relance"] is None


def test_draft_content_attachment_link_and_signature(project, gmail):
    project.write_suivi([project.row("alex_acme", TO)])
    folder = project.folder("alex_acme")
    project.final(folder)

    run(send, folder)

    mime = gmail.created_mime()
    assert mime["To"] == TO
    assert mime["Subject"] == "Agent evaluation for your Studio deployments"
    attachments = [p.get_filename() for p in mime.walk() if p.get_filename()]
    assert attachments == ["CV.pdf"]
    html = next(p for p in mime.walk() if p.get_content_type() == "text/html").get_payload(decode=True).decode()
    assert f'<a href="{DEMO_URL}">{DEMO_URL}</a>' in html
    assert "gmail_signature" in html and "Jane Doe" in html
    assert "threadId" not in gmail.created[0]["message"], "a new email, never a reply in a thread"


# --- folder state ------------------------------------------------------------------


@pytest.mark.parametrize("existing", ["draft.json", "sent.json"])
def test_refuses_when_already_drafted_or_sent(project, gmail, existing):
    folder = project.folder("alex_acme")
    project.final(folder)
    (folder / existing).write_text("{}")

    with pytest.raises(SystemExit, match="existe déjà"):
        run(send, folder)
    assert_nothing_created(gmail)


def test_refuses_without_final_json(project, gmail):
    folder = project.folder("alex_acme")
    with pytest.raises(SystemExit, match=r"final\.json introuvable"):
        run(send, folder)
    assert_nothing_created(gmail)


@pytest.mark.parametrize("field", ["to", "subject", "body", "cv_lang", "demo_url"])
def test_refuses_missing_fields(project, gmail, field):
    folder = project.folder("alex_acme")
    project.final(folder, **{field: ""})
    with pytest.raises(SystemExit, match="champs manquants"):
        run(send, folder)
    assert_nothing_created(gmail)


def test_refuses_unknown_cv_language(project, gmail):
    folder = project.folder("alex_acme")
    project.final(folder, cv_lang="de")
    with pytest.raises(SystemExit, match="cv_lang"):
        run(send, folder)
    assert_nothing_created(gmail)


# --- demo URL ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://demo.example.com/invented/",  # never listed
        NOT_A_DEMO_URL,  # listed in demos.md, but outside the demos table
        DEMO_URL.rstrip("/"),  # near miss
    ],
)
def test_refuses_demo_url_not_in_demos_table(project, gmail, url):
    folder = project.folder("alex_acme")
    project.final(folder, demo_url=url, body=f"Hello.\n\nlive demo: {url}")
    with pytest.raises(SystemExit, match=r"memory/demos\.md"):
        run(send, folder)
    assert_nothing_created(gmail)


@pytest.mark.parametrize(
    "body",
    [
        f"Hello.\n\nlive demo: {OTHER_DEMO_URL}",  # another demo, not the declared one
        f"Hello, see {DEMO_URL}.\n\nlive demo: {DEMO_URL}",  # twice
    ],
)
def test_refuses_body_without_exactly_one_demo_url(project, gmail, body):
    folder = project.folder("alex_acme")
    project.final(folder, body=body)
    with pytest.raises(SystemExit, match="exactement une fois"):
        run(send, folder)
    assert_nothing_created(gmail)


# --- refusals ----------------------------------------------------------------------


def test_refuses_recipient_with_status_refus(project, gmail):
    project.write_suivi([project.row("old_alex", TO, statut="refus"), project.row("alex_acme", TO)])
    folder = project.folder("alex_acme")
    project.final(folder)
    with pytest.raises(SystemExit, match="refus"):
        run(send, folder)
    assert_nothing_created(gmail)


def test_refuses_anyone_at_a_company_that_refused(project, gmail):
    project.write_suivi(
        [
            project.row("sam_acme", "sam@acme-robotics.com", statut="refus", entreprise="ACME ROBOTICS"),
            project.row("alex_acme", TO, entreprise="Acme Robotics"),
        ]
    )
    folder = project.folder("alex_acme")
    project.final(folder)
    with pytest.raises(SystemExit, match="l'entreprise Acme Robotics a le statut 'refus'"):
        run(send, folder)
    assert_nothing_created(gmail)


def test_other_company_refusal_does_not_block(project, gmail):
    project.write_suivi(
        [
            project.row("kim_other", "kim@other.com", statut="refus", entreprise="Other Corp"),
            project.row("alex_acme", TO),
        ]
    )
    folder = project.folder("alex_acme")
    project.final(folder)
    run(send, folder)
    assert len(gmail.created) == 1


# --- duplicates and subjects -----------------------------------------------------


@pytest.mark.parametrize("statut", ["brouillon_gmail", "envoye", "relance"])
def test_refuses_second_first_email_to_the_same_person(project, gmail, statut):
    project.write_suivi([project.row("alex_acme_v1", TO, statut=statut), project.row("alex_acme", TO)])
    folder = project.folder("alex_acme")
    project.final(folder, to=TO.upper())  # case must not bypass the check
    with pytest.raises(SystemExit, match="relance_<N>"):
        run(send, folder)
    assert_nothing_created(gmail)


@pytest.mark.parametrize("subject", ["Re: our call", "RE : suite", "Fwd: proposal", "TR: proposition"])
def test_refuses_reply_or_forward_subjects(project, gmail, subject):
    folder = project.folder("alex_acme")
    project.final(folder, subject=subject)
    with pytest.raises(SystemExit, match="Re:/Fwd:"):
        run(send, folder)
    assert_nothing_created(gmail)


def test_refuses_subject_already_used_for_this_person(project, gmail):
    project.write_suivi([project.row("alex_acme", TO)])
    folder = project.folder("alex_acme")
    project.write_json(
        folder, "historique.json", {"envoyes": [{"objet": "Agent Evaluation For Your Studio Deployments"}]}
    )
    project.final(folder)
    with pytest.raises(SystemExit, match="déjà été utilisé"):
        run(send, folder)
    assert_nothing_created(gmail)


# --- relances ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("nb", "days", "allowed"),
    [
        (0, 13, False),
        (0, 14, True),  # 14 days after the first email
        (1, 20, False),
        (1, 21, True),  # then 21
        (2, 29, False),
        (2, 30, True),  # then 30 between each relance
        (5, 30, True),
    ],
)
def test_relance_delay(project, gmail, nb, days, allowed):
    project.write_suivi(
        [project.row("alex_acme", TO, statut="relance" if nb else "envoye", date_=days_ago(days), nb=str(nb))]
    )
    folder = project.folder("alex_acme", relance=nb + 1)
    project.final(folder, subject=f"New angle number {nb + 1}")

    if allowed:
        run(send, folder)
        assert len(gmail.created) == 1
        row = project.suivi()["alex_acme"]
        assert row["statut"] == ("relance" if nb else "envoye"), "status changes only after sending"
        assert json.loads((folder / "draft.json").read_text())["relance"] == nb + 1
    else:
        with pytest.raises(SystemExit, match="délai non atteint"):
            run(send, folder)
        assert_nothing_created(gmail)


def test_relance_number_must_follow_nb_relances(project, gmail):
    project.write_suivi([project.row("alex_acme", TO, statut="envoye", date_=days_ago(60), nb="0")])
    folder = project.folder("alex_acme", relance=2)
    project.final(folder, subject="Skipping a step")
    with pytest.raises(SystemExit, match="devrait être relance_1"):
        run(send, folder)
    assert_nothing_created(gmail)


@pytest.mark.parametrize("statut", ["a_rediger", "brouillon_gmail", "refus"])
def test_relance_needs_a_sent_status(project, gmail, statut):
    project.write_suivi([project.row("alex_acme", TO, statut=statut, date_=days_ago(60))])
    folder = project.folder("alex_acme", relance=1)
    project.final(folder, subject="New angle")
    with pytest.raises(SystemExit, match=r"refus|relance impossible"):
        run(send, folder)
    assert_nothing_created(gmail)


def test_relance_recipient_must_be_the_same_person(project, gmail):
    project.write_suivi([project.row("alex_acme", TO, statut="envoye", date_=days_ago(60))])
    folder = project.folder("alex_acme", relance=1)
    project.final(folder, to="someone.else@acme-robotics.com", subject="New angle")
    with pytest.raises(SystemExit, match="n'est pas celui"):
        run(send, folder)
    assert_nothing_created(gmail)


def test_relance_refuses_subject_of_the_first_email(project, gmail):
    project.write_suivi([project.row("alex_acme", TO, statut="envoye", date_=days_ago(60))])
    first = project.folder("alex_acme")
    project.final(first, subject="First subject")
    (first / "sent.json").write_text("{}")
    folder = project.folder("alex_acme", relance=1)
    project.final(folder, subject="first SUBJECT")
    with pytest.raises(SystemExit, match="déjà été utilisé"):
        run(send, folder)
    assert_nothing_created(gmail)


# --- Gmail credentials ---------------------------------------------------------------


def test_gmail_service_refuses_without_token(project, monkeypatch):
    from conftest import REAL_GMAIL_SERVICE

    with pytest.raises(SystemExit, match=r"token\.json introuvable"):
        REAL_GMAIL_SERVICE()


def test_gmail_service_refuses_token_missing_scopes(project):
    from conftest import REAL_GMAIL_SERVICE

    (project.root / "token.json").write_text(json.dumps({"scopes": [send.SCOPES[1]]}))
    with pytest.raises(SystemExit, match="autorisations"):
        REAL_GMAIL_SERVICE()
