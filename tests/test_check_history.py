"""scripts/check_history.py: read-only history used to decide, before writing anything,
between a first email, a relance, a stop (refusal) or a question to the human."""

import json
from datetime import datetime

import pytest

import check_history
from check_history import AUTO, NE_PLUS_CONTACTER, REFUS, build_history, found, normalize_domains

from conftest import run

ME = "me@example.com"
ALEX = "alex.martin@acme-robotics.com"
DOMAINS = ["acme-robotics.com", "acme-group.com"]
DAY = 86_400_000


def history(gmail):
    return build_history(gmail, ALEX, DOMAINS, me=ME)


def sent_to_alex(gmail, mid="s1", thread="t1", subject="First angle", ts=1_765_000_000_000):
    gmail.add_message(mid, thread, ME, ALEX, subject, "Hello Alex, a proposal.", labels=("SENT",), ts=ts)


# --- domains -----------------------------------------------------------------------


def test_normalize_domains_cleans_dedupes_and_adds_the_email_domain():
    given = ["https://www.Acme-Robotics.com/careers", "@acme-group.com", " acme-robotics.com ", ""]
    assert normalize_domains(ALEX, given) == ["acme-robotics.com", "acme-group.com"]


def test_webmail_domains_are_never_searched():
    assert normalize_domains("founder@gmail.com", ["gmail.com", "outlook.fr"]) == []


def test_webmail_recipient_does_not_search_from_gmail(gmail):
    build_history(gmail, "founder@gmail.com", normalize_domains("founder@gmail.com", []), me=ME)
    assert all("@gmail.com" not in q.replace("founder@gmail.com", "") for q in gmail.queries)


# --- keyword detection -------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Malheureusement, nous ne pourrons pas donner suite à votre candidature.",
        "Nous sommes au REGRET de vous informer…",
        "Après étude, votre profil n’a pas été retenu.",
        "Unfortunately we will not be moving forward.",
        "Leider müssen wir Ihnen eine Absage erteilen.",
    ],
)
def test_refusals_are_detected_despite_accents_case_and_apostrophes(text):
    assert found(text, REFUS)


@pytest.mark.parametrize(
    "text", ["Merci de ne plus me contacter.", "Please remove me from your list.", "Bitte nicht mehr kontaktieren."]
)
def test_do_not_contact_requests_are_detected(text):
    assert found(text, NE_PLUS_CONTACTER)


@pytest.mark.parametrize(
    "text",
    [
        "Nous ne donnerons pas suite à votre demande.",
        "Nous n'avons pas de besoin en stage cette année.",
        "Le poste a été pourvu.",
        "Nous ne prenons pas de stagiaire en ce moment.",
        "Nous ne retiendrons pas votre candidature.",
        "Nous sommes en gel des recrutements.",
        "The position has been filled.",
        "We are not hiring interns at the moment.",
        "We have no internships available this year.",
        "We will not proceed with your application.",
        "We have decided to pursue other candidates.",
        "We are currently in a hiring freeze.",
        "Leider haben wir keine Praktikumsstelle frei.",
        "Wir müssen Ihnen leider absagen.",
        "Die Stelle ist bereits besetzt.",
        "Wir werden Ihre Bewerbung nicht weiterverfolgen.",
    ],
)
def test_common_refusal_phrasings_are_detected(text):
    assert found(text, REFUS)


@pytest.mark.parametrize(
    "text",
    [
        "Bien reçu, je transmets votre candidature à l'équipe data.",
        "We'd love to talk. Are you available on Thursday?",
        "Ihre Bewerbung habe ich an das KI-Team weitergeleitet.",
        "Pourriez-vous m'envoyer vos disponibilités pour un entretien ?",
    ],
)
def test_positive_replies_match_no_refusal_phrase(text):
    assert not found(text, REFUS)


def test_positive_reply_is_not_a_refusal():
    assert not found("Merci, je transmets votre CV à l'équipe Applied AI.", REFUS)
    assert not found("Merci, je transmets votre CV à l'équipe Applied AI.", AUTO)


# --- build_history -------------------------------------------------------------------


def test_no_history_means_a_normal_first_application(gmail):
    h = history(gmail)
    assert h["nb_envoyes"] == 0 and h["dernier_envoi"] is None
    assert not (h["refus"] or h["ne_plus_contacter"] or h["personne_a_repondu"] or h["sans_reponse"])


def test_sent_without_reply_is_a_relance_candidate(gmail):
    sent_to_alex(gmail, "s1", "t1", "First angle", ts=1_765_000_000_000)
    sent_to_alex(gmail, "s2", "t2", "Second angle", ts=1_765_000_000_000 + 20 * DAY)
    h = history(gmail)
    assert h["nb_envoyes"] == 2
    assert [e["objet"] for e in h["envoyes"]] == ["First angle", "Second angle"]
    assert h["dernier_envoi"] == h["envoyes"][-1]["date"]
    assert h["sans_reponse"] is True and h["refus"] is False


def test_refusal_from_a_colleague_at_the_company_domain(gmail):
    sent_to_alex(gmail)
    gmail.add_message(
        "r1", "t9", "HR <hr@acme-group.com>", ME, "Votre candidature", "Malheureusement nous ne recrutons pas."
    )
    h = history(gmail)
    assert h["refus"] is True
    assert h["personne_a_repondu"] is False, "the person themself did not answer"
    assert "malheureusement" in h["reponses"][0]["indices"]


def test_reply_inside_the_thread_from_the_person(gmail):
    sent_to_alex(gmail)
    gmail.add_message("r1", "t1", f"Alex Martin <{ALEX}>", ME, "Re: First angle", "Merci, je transmets à l'équipe.")
    h = history(gmail)
    assert h["personne_a_repondu"] is True
    assert h["refus"] is False and h["sans_reponse"] is False


def test_out_of_office_is_neither_a_reply_nor_a_refusal(gmail):
    sent_to_alex(gmail)
    gmail.add_message(
        "r1", "t1", ALEX, ME, "Automatic reply: First angle", "Out of office. Unfortunately I am away until Monday."
    )
    h = history(gmail)
    assert h["reponses"][0]["auto_reponse"] is True
    assert h["refus"] is False
    assert h["personne_a_repondu"] is False


def test_refusal_inside_an_out_of_office_reply_is_flagged(gmail):
    sent_to_alex(gmail)
    gmail.add_message(
        "r1",
        "t1",
        ALEX,
        ME,
        "Réponse automatique : First angle",
        "Je suis absente jusqu'au 5 janvier. Concernant votre candidature : votre profil n'a pas été retenu.",
    )
    h = history(gmail)
    assert h["reponses"][0]["auto_reponse"] is True
    assert h["reponses"][0]["refus"] is True
    assert h["refus"] is True


def test_out_of_office_with_only_ambiguous_words_is_not_a_refusal(gmail):
    sent_to_alex(gmail)
    gmail.add_message(
        "r1",
        "t1",
        ALEX,
        ME,
        "Réponse automatique",
        "Je suis absent et malheureusement je n'ai pas la possibilité de consulter mes emails.",
    )
    assert history(gmail)["refus"] is False


def test_do_not_contact_request(gmail):
    sent_to_alex(gmail)
    gmail.add_message("r1", "t1", ALEX, ME, "Re: First angle", "Please stop emailing me.")
    assert history(gmail)["ne_plus_contacter"] is True


def test_mailsuite_notifications_are_tracking_not_replies(gmail):
    sent_to_alex(gmail)
    gmail.add_message("n1", "t1", "Mailsuite <notifications@mailsuite.com>", ME, "Opened", "Alex opened your email.")
    h = history(gmail)
    assert h["reponses"] == []
    assert len(h["suivi_mailsuite"]) == 1
    assert h["sans_reponse"] is True


def test_my_own_unlabelled_messages_are_ignored(gmail):
    sent_to_alex(gmail)
    gmail.add_message("x1", "t1", f"Me <{ME}>", ALEX, "Re: First angle", "Note to self, unfortunately.")
    h = history(gmail)
    assert h["reponses"] == [] and h["refus"] is False


def test_main_prints_json(gmail, capsys):
    sent_to_alex(gmail)
    run(check_history, ALEX, ",".join(DOMAINS))
    out = json.loads(capsys.readouterr().out)
    assert out["email"] == ALEX and out["domaines"] == DOMAINS and out["nb_envoyes"] == 1


def test_history_says_when_it_was_generated(gmail):
    """send.py refuses a historique.json more than 24 h old: it needs this timestamp."""
    before = datetime.now().replace(microsecond=0)
    generated = datetime.fromisoformat(history(gmail)["genere_le"])
    assert before <= generated <= datetime.now()


def test_main_usage(gmail):
    with pytest.raises(SystemExit, match="Usage"):
        run(check_history)
