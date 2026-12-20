"""Guardrails of scripts/send.py: it only ever creates a Gmail DRAFT, and refuses
whenever the email would break a rule (refusal, duplicate, early relance, bad demo URL)."""

import json
import os
from datetime import date, datetime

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
    assert mime["Cc"] is None


def test_cc_listed_in_final_json_goes_into_the_draft(project, gmail):
    project.write_suivi([project.row("alex_acme", TO)])
    folder = project.folder("alex_acme")
    project.final(folder, cc=["lab.head@acme-robotics.com", "cto@acme-robotics.com"])
    run(send, folder)
    assert gmail.created_mime()["Cc"] == "lab.head@acme-robotics.com, cto@acme-robotics.com"
    assert json.loads((folder / "draft.json").read_text())["cc"] == [
        "lab.head@acme-robotics.com",
        "cto@acme-robotics.com",
    ]


@pytest.mark.parametrize("cc", ["not an address", ["ok@acme-robotics.com", "a, b@c.com"], 42])
def test_refuses_a_malformed_cc(project, gmail, cc):
    project.write_suivi([project.row("alex_acme", TO)])
    folder = project.folder("alex_acme")
    project.final(folder, cc=cc)
    with pytest.raises(SystemExit, match="cc"):
        run(send, folder)
    assert_nothing_created(gmail)


def test_refuses_a_cc_with_status_refus(project, gmail):
    project.write_suivi(
        [
            project.row("kim_other", "kim@other.com", statut="refus", entreprise="Other Corp"),
            project.row("alex_acme", TO),
        ]
    )
    folder = project.folder("alex_acme")
    project.final(folder, cc=["kim@other.com"])
    with pytest.raises(SystemExit, match=r"kim@other\.com"):
        run(send, folder)
    assert_nothing_created(gmail)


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


def recruiter_md(project, dossier, text):
    (project.folder(dossier) / "recruiter.md").write_text(text, encoding="utf-8")


def test_refuses_same_email_domain_under_another_company_name(project, gmail):
    """'Acme' and 'Acme Robotics' are one company when the email domain is the same."""
    project.write_suivi(
        [
            project.row("sam_acme", "Sam@ACME-Robotics.com", statut="refus", entreprise="Acme"),
            project.row("alex_acme", TO, entreprise="Acme Robotics"),
        ]
    )
    folder = project.folder("alex_acme")
    project.final(folder)
    with pytest.raises(SystemExit, match=r"domaine acme-robotics\.com"):
        run(send, folder)
    assert_nothing_created(gmail)


def test_refuses_when_the_refused_site_domain_is_the_recipient_domain(project, gmail):
    """The refusal came from a careers address; recruiter.md 'Site :' names the real site."""
    project.write_suivi(
        [
            project.row("jobs_acme", "jobs@acme-careers.com", statut="refus", entreprise="Acme SAS"),
            project.row("alex_acme", TO, entreprise="Acme Robotics"),
        ]
    )
    recruiter_md(project, "jobs_acme", "Nom : Jobs\nSite : https://www.Acme-Robotics.com/fr/\n")
    folder = project.folder("alex_acme")
    project.final(folder)
    with pytest.raises(SystemExit, match=r"domaine acme-robotics\.com"):
        run(send, folder)
    assert_nothing_created(gmail)


def test_refuses_when_the_folder_site_is_a_refused_email_domain(project, gmail):
    """Recipient on an official recruiting address; its site is the refused company's domain."""
    project.write_suivi(
        [
            project.row("sam_acme", "sam@acme-robotics.com", statut="refus", entreprise="Acme"),
            project.row("rh_acme", "rh@acme-jobs.com", entreprise="Acme Robotics SAS"),
        ]
    )
    recruiter_md(project, "rh_acme", "Site : acme-robotics.com\n")
    folder = project.folder("rh_acme")
    project.final(folder, to="rh@acme-jobs.com")
    with pytest.raises(SystemExit, match=r"domaine acme-robotics\.com"):
        run(send, folder)
    assert_nothing_created(gmail)


def test_shared_group_domain_does_not_block_another_site(project, gmail):
    """Group domains (Domaines line) are not used: another site of the group stays eligible."""
    project.write_suivi(
        [
            project.row("sam_aero", "sam@acme-aero.com", statut="refus", entreprise="Acme Aero"),
            project.row("alex_acme", TO, entreprise="Acme Robotics"),
        ]
    )
    recruiter_md(project, "sam_aero", "Site : acme-aero.com\nDomaines : acme-aero.com,acme-group.com\n")
    recruiter_md(project, "alex_acme", "Site : acme-robotics.com\nDomaines : acme-robotics.com,acme-group.com\n")
    folder = project.folder("alex_acme")
    project.final(folder)
    run(send, folder)
    assert len(gmail.created) == 1


def test_webmail_refusal_does_not_block_other_webmail_addresses(project, gmail):
    project.write_suivi(
        [
            project.row("kim_other", "kim@gmail.com", statut="refus", entreprise="Other Corp"),
            project.row("alex_acme", "alex@gmail.com"),
        ]
    )
    folder = project.folder("alex_acme")
    project.final(folder, to="alex@gmail.com")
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
    project.history(folder, envoyes=[{"objet": "Agent Evaluation For Your Studio Deployments"}])
    project.final(folder)
    with pytest.raises(SystemExit, match="déjà été utilisé"):
        run(send, folder)
    assert_nothing_created(gmail)


# --- fresh history check (historique.json) -------------------------------------------


def history_case(project, relance):
    """A folder that passes every other check: first email, or relance 1 whose delay is reached."""
    if relance:
        project.write_suivi([project.row("alex_acme", TO, statut="envoye", date_=days_ago(60))])
    else:
        project.write_suivi([project.row("alex_acme", TO)])
    return project.folder("alex_acme", relance=1 if relance else None)


@pytest.mark.parametrize("relance", [False, True])
def test_refuses_without_historique_json(project, gmail, relance):
    folder = history_case(project, relance)
    project.final(folder, history=False, subject="Fresh angle")
    with pytest.raises(SystemExit, match=r"historique\.json introuvable"):
        run(send, folder)
    assert_nothing_created(gmail)


@pytest.mark.parametrize("relance", [False, True])
def test_refuses_historique_json_older_than_24_hours(project, gmail, relance):
    folder = history_case(project, relance)
    project.history(folder, age_hours=25)
    project.final(folder, subject="Fresh angle")
    with pytest.raises(SystemExit, match="plus de 24 h"):
        run(send, folder)
    assert_nothing_created(gmail)


@pytest.mark.parametrize("relance", [False, True])
def test_refuses_historique_json_of_another_email(project, gmail, relance):
    folder = history_case(project, relance)
    project.history(folder, to="someone.else@acme-robotics.com")
    project.final(folder, subject="Fresh angle")
    with pytest.raises(SystemExit, match=r"someone\.else@acme-robotics\.com"):
        run(send, folder)
    assert_nothing_created(gmail)


@pytest.mark.parametrize("relance", [False, True])
def test_accepts_historique_json_of_23_hours(project, gmail, relance):
    folder = history_case(project, relance)
    project.history(folder, to=TO.upper(), age_hours=23)  # case does not matter
    project.final(folder, subject="Fresh angle")
    run(send, folder)
    assert len(gmail.created) == 1


def test_old_historique_json_without_timestamp_uses_the_file_time(project, gmail):
    folder = history_case(project, relance=False)
    project.write_json(folder, "historique.json", {"email": TO, "envoyes": []})
    old = datetime.now().timestamp() - 25 * 3600
    os.utime(folder / "historique.json", (old, old))
    project.final(folder, subject="Fresh angle")
    with pytest.raises(SystemExit, match="plus de 24 h"):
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
