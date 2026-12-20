"""Guardrails of scripts/send_draft.py: the only script that sends. It sends the
existing draft unchanged, and re-checks every rule at the last moment."""

import json
from datetime import date

import pytest

import send_draft

from conftest import days_ago, run

TO = "alex.martin@acme-robotics.com"
SUBJECT = "Agent evaluation for your Studio deployments"


def drafted(project, gmail, dossier="alex_acme", relance=None, draft_id="draft-1", to=TO, subject=SUBJECT):
    """A folder as send.py leaves it: draft.json + the draft in Gmail."""
    folder = project.folder(dossier, relance=relance)
    project.write_json(folder, "draft.json", {"draft_id": draft_id, "to": to, "subject": subject})
    gmail.add_draft(draft_id, to, subject)
    return folder


def assert_not_sent(gmail, folder):
    assert gmail.sent == []
    assert not (folder / "sent.json").exists()


# --- happy paths ---------------------------------------------------------------


def test_sends_the_existing_draft_unchanged(project, gmail):
    project.write_suivi([project.row("alex_acme", TO, statut="brouillon_gmail")])
    folder = drafted(project, gmail)

    run(send_draft, folder)

    assert gmail.sent == [{"id": "draft-1"}], "sends the draft by id, without rebuilding it"
    assert gmail.created == []
    sent = json.loads((folder / "sent.json").read_text())
    assert sent["id"] == "sent-1" and sent["threadId"] == "thread-sent-1"
    row = project.suivi()["alex_acme"]
    assert (row["statut"], row["nb_relances"], row["date"]) == ("envoye", "0", date.today().isoformat())


def test_first_folder_with_earlier_emails_is_counted_as_a_relance(project, gmail):
    project.write_suivi([project.row("alex_acme", TO, statut="brouillon_gmail")])
    folder = drafted(project, gmail)
    project.write_json(folder, "historique.json", {"envoyes": [{"objet": "a"}, {"objet": "b"}]})

    run(send_draft, folder)

    row = project.suivi()["alex_acme"]
    assert (row["statut"], row["nb_relances"]) == ("relance", "2")


def test_relance_n_sets_status_relance_and_nb_n(project, gmail):
    project.write_suivi([project.row("alex_acme", TO, statut="relance", date_=days_ago(40), nb="1")])
    folder = drafted(project, gmail, relance=2)

    run(send_draft, folder)

    row = project.suivi()["alex_acme"]
    assert (row["statut"], row["nb_relances"], row["date"]) == ("relance", "2", date.today().isoformat())


def test_finds_a_draft_recreated_in_gmail_by_recipient_and_subject(project, gmail):
    project.write_suivi([project.row("alex_acme", TO, statut="brouillon_gmail")])
    folder = project.folder("alex_acme")
    project.write_json(folder, "draft.json", {"draft_id": "gone", "to": TO, "subject": SUBJECT})
    gmail.add_draft("new-id", TO, SUBJECT)
    gmail.add_draft("unrelated", "other@example.com", SUBJECT)

    run(send_draft, folder)

    assert gmail.sent == [{"id": "new-id"}]


# --- refusals ----------------------------------------------------------------------


def test_refuses_when_already_sent(project, gmail):
    folder = drafted(project, gmail)
    (folder / "sent.json").write_text("{}")
    with pytest.raises(SystemExit, match="déjà été envoyé"):
        run(send_draft, folder)
    assert gmail.sent == []


def test_refuses_without_draft_json(project, gmail):
    folder = project.folder("alex_acme")
    with pytest.raises(SystemExit, match=r"draft\.json introuvable"):
        run(send_draft, folder)
    assert_not_sent(gmail, folder)


def test_refuses_recipient_with_status_refus(project, gmail):
    project.write_suivi([project.row("alex_acme", TO, statut="refus")])
    folder = drafted(project, gmail)
    with pytest.raises(SystemExit, match="refus"):
        run(send_draft, folder)
    assert_not_sent(gmail, folder)


def test_refuses_when_the_company_refused_after_the_draft(project, gmail):
    """A refusal arriving between BROUILLON and ACCEPTED still blocks the send."""
    project.write_suivi(
        [
            project.row("sam_acme", "sam@acme-robotics.com", statut="refus"),
            project.row("alex_acme", TO, statut="brouillon_gmail"),
        ]
    )
    folder = drafted(project, gmail)
    with pytest.raises(SystemExit, match="l'entreprise"):
        run(send_draft, folder)
    assert_not_sent(gmail, folder)


def test_refuses_when_same_domain_refused_under_another_name_after_the_draft(project, gmail):
    project.write_suivi(
        [
            project.row("sam_acme", "sam@acme-robotics.com", statut="refus", entreprise="Acme"),
            project.row("alex_acme", TO, statut="brouillon_gmail", entreprise="Acme Robotics"),
        ]
    )
    folder = drafted(project, gmail)
    with pytest.raises(SystemExit, match=r"domaine acme-robotics\.com"):
        run(send_draft, folder)
    assert_not_sent(gmail, folder)


@pytest.mark.parametrize("statut", ["envoye", "relance"])
def test_refuses_a_second_first_email(project, gmail, statut):
    project.write_suivi(
        [project.row("alex_acme_v1", TO, statut=statut), project.row("alex_acme", TO, statut="brouillon_gmail")]
    )
    folder = drafted(project, gmail)
    with pytest.raises(SystemExit, match="déjà le statut"):
        run(send_draft, folder)
    assert_not_sent(gmail, folder)


def test_relance_refuses_wrong_number(project, gmail):
    project.write_suivi([project.row("alex_acme", TO, statut="envoye", date_=days_ago(40), nb="0")])
    folder = drafted(project, gmail, relance=3)
    with pytest.raises(SystemExit, match="nb_relances=0"):
        run(send_draft, folder)
    assert_not_sent(gmail, folder)


@pytest.mark.parametrize("statut", ["a_rediger", "brouillon_gmail"])
def test_relance_refuses_unsent_status(project, gmail, statut):
    project.write_suivi([project.row("alex_acme", TO, statut=statut)])
    folder = drafted(project, gmail, relance=1)
    with pytest.raises(SystemExit, match="relance impossible"):
        run(send_draft, folder)
    assert_not_sent(gmail, folder)


def test_refuses_draft_whose_recipient_was_changed_in_gmail(project, gmail):
    project.write_suivi([project.row("alex_acme", TO, statut="brouillon_gmail")])
    folder = project.folder("alex_acme")
    project.write_json(folder, "draft.json", {"draft_id": "draft-1", "to": TO, "subject": SUBJECT})
    gmail.add_draft("draft-1", "someone.else@example.com", SUBJECT)
    with pytest.raises(SystemExit, match="destinataire du brouillon"):
        run(send_draft, folder)
    assert_not_sent(gmail, folder)


@pytest.mark.parametrize("copies", [0, 2])
def test_refuses_ambiguous_or_missing_draft(project, gmail, copies):
    project.write_suivi([project.row("alex_acme", TO, statut="brouillon_gmail")])
    folder = project.folder("alex_acme")
    project.write_json(folder, "draft.json", {"draft_id": "gone", "to": TO, "subject": SUBJECT})
    for i in range(copies):
        gmail.add_draft(f"copy-{i}", TO, SUBJECT)
    with pytest.raises(SystemExit, match=f"{copies} brouillon"):
        run(send_draft, folder)
    assert_not_sent(gmail, folder)


# --- exact recipients (To, Cc, Bcc) --------------------------------------------------


def draft_with(project, gmail, to=TO, cc="", bcc="", final_cc=None):
    """A drafted folder whose Gmail draft has these headers; final.json lists final_cc."""
    project.write_suivi([project.row("alex_acme", TO, statut="brouillon_gmail")])
    folder = project.folder("alex_acme")
    project.write_json(folder, "draft.json", {"draft_id": "draft-1", "to": TO, "subject": SUBJECT})
    final = {"to": TO, "subject": SUBJECT}
    if final_cc is not None:
        final["cc"] = final_cc
    project.write_json(folder, "final.json", final)
    gmail.add_draft("draft-1", to, SUBJECT, cc=cc, bcc=bcc)
    return folder


@pytest.mark.parametrize(
    "to",
    [
        "xalex.martin@acme-robotics.com",  # contains the address, is another person
        "alex.martin@acme-robotics.com.evil.example",
        f"{TO}, someone.else@example.com",  # a second recipient
        f"someone.else@example.com, {TO}",
    ],
)
def test_refuses_a_to_line_that_is_not_exactly_the_recipient(project, gmail, to):
    folder = draft_with(project, gmail, to=to)
    with pytest.raises(SystemExit, match="destinataire du brouillon"):
        run(send_draft, folder)
    assert_not_sent(gmail, folder)


def test_accepts_display_name_and_case_in_the_to_line(project, gmail):
    folder = draft_with(project, gmail, to='"Alex Martin" <ALEX.Martin@Acme-Robotics.com>')
    run(send_draft, folder)
    assert len(gmail.sent) == 1


@pytest.mark.parametrize("header", ["cc", "bcc"])
def test_refuses_a_cc_or_bcc_added_in_gmail(project, gmail, header):
    folder = draft_with(project, gmail, **{header: "boss@acme-robotics.com"})
    with pytest.raises(SystemExit, match=r"boss@acme-robotics\.com"):
        run(send_draft, folder)
    assert_not_sent(gmail, folder)


@pytest.mark.parametrize("header", ["cc", "bcc"])
def test_accepts_a_cc_or_bcc_listed_in_final_json(project, gmail, header):
    folder = draft_with(
        project, gmail, **{header: "Lab Head <Lab.Head@acme-robotics.com>"}, final_cc=["lab.head@acme-robotics.com"]
    )
    run(send_draft, folder)
    assert len(gmail.sent) == 1


def test_refuses_a_cc_beyond_those_listed_in_final_json(project, gmail):
    folder = draft_with(
        project,
        gmail,
        cc="lab.head@acme-robotics.com, boss@acme-robotics.com",
        final_cc=["lab.head@acme-robotics.com"],
    )
    with pytest.raises(SystemExit, match=r"boss@acme-robotics\.com"):
        run(send_draft, folder)
    assert_not_sent(gmail, folder)


def test_fallback_search_ignores_a_look_alike_recipient(project, gmail):
    """draft.json's id is gone; a draft to a look-alike address must not make it ambiguous."""
    project.write_suivi([project.row("alex_acme", TO, statut="brouillon_gmail")])
    folder = project.folder("alex_acme")
    project.write_json(folder, "draft.json", {"draft_id": "gone", "to": TO, "subject": SUBJECT})
    gmail.add_draft("look-alike", "xalex.martin@acme-robotics.com", SUBJECT)
    gmail.add_draft("real", TO, SUBJECT)
    run(send_draft, folder)
    assert gmail.sent == [{"id": "real"}]
