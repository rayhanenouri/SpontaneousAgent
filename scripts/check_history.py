"""Read-only history of my contacts with one recruiter, as JSON on stdout.

Usage: python scripts/check_history.py <email> [<domaine_entreprise>[,<domaine2>...]]

The domain of <email> is always added automatically, except webmail domains
(gmail.com, outlook.com...), which are never searched: a "from:@gmail.com"
search would match anyone. Pass every known domain of the company (recruiter.md
"Domaines :" line: email, website and group domains).

Searches Gmail (nothing is sent, nothing is modified):
- the emails I sent to <email> (in:sent to:<email>);
- the replies received from <email> or from @<domaine> (several domains can be
  given, comma-separated, e.g. acme-aero.com,acme-group.com), plus every
  message from someone else in the threads of my sent emails.
Mailsuite notifications (opens, clicks, reminders) are not replies: they are
listed apart in "suivi_mailsuite".

Each reply gets "refus" (refusal) and "ne_plus_contacter" (asks not to be
contacted again) from a keyword detection, with the matched phrases in
"indices". It is a detection, not a judgment: read the text before deciding,
especially when a reply from the domain comes from another site of the company.
"""

import json
import re
import sys
import unicodedata
from datetime import datetime

from config import SENDER_EMAIL, WEBMAIL
from fetch_replies import message_text
from send import gmail_service

REFUS = [
    "ne pas donner suite",
    "pas donner suite",
    "pas pouvoir donner suite",
    "suite favorable",
    "pas de suite",
    "ne pouvons pas",
    "ne pourrons pas",
    "pas en mesure",
    "ne sommes pas en mesure",
    "nous regrettons",
    "au regret",
    "le regret de vous informer",
    "regret de vous annoncer",
    "ne pouvons repondre favorablement",
    "ne pouvons pas repondre favorablement",
    "pas repondre favorablement",
    "ne pas pouvoir repondre favorablement",
    "malheureusement",
    "ne correspond pas",
    "pas retenu",
    "pas ete retenu",
    "ne pas retenir",
    "decliner",
    "ne recrutons pas",
    "pas de stage",
    "pas d'opportunite",
    "aucune opportunite",
    "pas possible d'accueillir",
    "ne pouvons accueillir",
    "pas la possibilite",
    "reponse negative",
    "unfortunately",
    "regret to inform",
    "not able to offer",
    "unable to offer",
    "not moving forward",
    "will not be moving forward",
    "decided not to",
    "no open positions",
    "no positions",
    "not in a position",
    "leider",
    "absage",
    "nicht berucksichtigen",
    "keine moglichkeit",
    # more common phrasings (texts are normalized: lower case, no accents)
    "donnerons pas suite",
    "pas de besoin",
    "aucun besoin",
    "poste a ete pourvu",
    "poste est pourvu",
    "deja pourvu",
    "pas de stagiaire",
    "ne prenons pas de stagiaire",
    "ne retiendrons pas",
    "gel des recrutements",
    "has been filled",
    "has already been filled",
    "not hiring",
    "no internship",
    "not offering internships",
    "will not proceed",
    "not be proceeding",
    "pursue other candidates",
    "hiring freeze",
    "no vacancies",
    "keine praktikumsstelle",
    "absagen",
    "bereits besetzt",
    "anderweitig besetzt",
    "nicht weiterverfolgen",
    "keine offenen stellen",
]
# Refusal words that out-of-office messages also use ("unfortunately I am away", "je n'ai pas
# la possibilité de lire mes emails"): inside an auto-reply they alone do not make a refusal.
AMBIGU_AUTO = {
    "malheureusement",
    "unfortunately",
    "leider",
    "pas en mesure",
    "pas la possibilite",
    "ne pouvons pas",
    "ne pourrons pas",
    "not in a position",
    "keine moglichkeit",
}
NE_PLUS_CONTACTER = [
    "ne plus me contacter",
    "ne plus nous contacter",
    "ne plus etre contacte",
    "ne me contactez plus",
    "ne plus m'ecrire",
    "retirer de votre liste",
    "retirez-moi",
    "desinscri",
    "unsubscribe",
    "do not contact",
    "don't contact",
    "stop contacting",
    "remove me",
    "stop emailing",
    "nicht mehr kontaktieren",
    "keine weiteren",
]
AUTO = [
    "absent du bureau",
    "out of office",
    "automatic reply",
    "reponse automatique",
    "abwesenheit",
    "je suis absente",
    "je suis absent",
    "auto-reply",
]


def norm(text):
    text = unicodedata.normalize("NFD", text.lower().replace("’", "'"))
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def found(text, phrases):
    t = norm(text)
    return [p for p in phrases if p in t]


def header(msg, name):
    for h in msg.get("payload", {}).get("headers", []):
        if h.get("name", "").lower() == name.lower():
            return h.get("value", "")
    return ""


def when(msg):
    return datetime.fromtimestamp(int(msg["internalDate"]) / 1000).isoformat(timespec="minutes")


def list_ids(service, q):
    ids, page = [], None
    while True:
        resp = service.users().messages().list(userId="me", q=q, pageToken=page).execute()
        ids += [m["id"] for m in resp.get("messages", [])]
        page = resp.get("nextPageToken")
        if not page:
            return ids


def get(service, mid):
    return service.users().messages().get(userId="me", id=mid, format="full").execute()


def normalize_domains(email, given):
    """Company domains to search: the given ones plus the email's, minus webmails."""
    domains = []
    for raw in [*given, email.rsplit("@", 1)[-1]]:
        d = raw.strip().lstrip("@").lower()
        d = re.sub(r"^https?://", "", d).removeprefix("www.").split("/")[0]
        if d and d not in WEBMAIL and d not in domains:
            domains.append(d)
    return domains


def build_history(service, email, domains, me=SENDER_EMAIL):
    """History of my contacts with <email> / <domains>, as a dict (read-only)."""
    sent_msgs = [get(service, mid) for mid in list_ids(service, f"in:sent to:{email}")]
    sent_ids = {m["id"] for m in sent_msgs}
    envoyes = sorted(
        (
            {
                "date": when(m),
                "objet": header(m, "Subject"),
                "a": header(m, "To"),
                "threadId": m["threadId"],
                "texte": message_text(m["payload"]),
            }
            for m in sent_msgs
        ),
        key=lambda e: e["date"],
    )

    froms = " OR ".join([f"from:{email}"] + [f"from:@{d}" for d in domains])
    reply_ids = set(list_ids(service, f"({froms}) -in:sent"))
    for tid in {m["threadId"] for m in sent_msgs}:
        thread = service.users().threads().get(userId="me", id=tid, format="minimal").execute()
        for m in thread.get("messages", []):
            if m["id"] not in sent_ids and "SENT" not in m.get("labelIds", []):
                reply_ids.add(m["id"])

    reponses, mailsuite = [], []
    for mid in reply_ids:
        m = get(service, mid)
        sender = header(m, "From")
        if me and me in sender.lower():
            continue
        texte = message_text(m["payload"])
        objet = header(m, "Subject")
        if "mailsuite.com" in sender.lower():
            mailsuite.append({"date": when(m), "texte": " ".join(texte.split())[:200]})
            continue
        refus = found(objet + "\n" + texte, REFUS)
        stop = found(objet + "\n" + texte, NE_PLUS_CONTACTER)
        auto = found(objet + "\n" + texte, AUTO)
        if auto:  # an auto-reply can still carry a refusal: keep the unambiguous phrases
            refus = [p for p in refus if p not in AMBIGU_AUTO]
        reponses.append(
            {
                "date": when(m),
                "de": sender,
                "de_la_personne": email in sender.lower(),
                "objet": objet,
                "texte": texte,
                "refus": bool(refus),
                "ne_plus_contacter": bool(stop),
                "auto_reponse": bool(auto),
                "indices": refus + stop + auto,
            }
        )
    reponses.sort(key=lambda r: r["date"])
    mailsuite.sort(key=lambda r: r["date"])

    personne_a_repondu = any(r["de_la_personne"] and not r["auto_reponse"] for r in reponses)
    return {
        "email": email,
        "genere_le": datetime.now().isoformat(timespec="seconds"),  # send.py refuses it after 24 h
        "domaines": domains,
        "nb_envoyes": len(envoyes),
        "dernier_envoi": envoyes[-1]["date"] if envoyes else None,
        "envoyes": envoyes,
        "reponses": reponses,
        "refus": any(r["refus"] for r in reponses),
        "ne_plus_contacter": any(r["ne_plus_contacter"] for r in reponses),
        "personne_a_repondu": personne_a_repondu,
        "sans_reponse": bool(envoyes) and not reponses,
        "suivi_mailsuite": mailsuite,
    }


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit("Usage : python scripts/check_history.py <email> [<domaine_entreprise>[,<domaine2>...]]")
    email = sys.argv[1].strip().lower()
    given = sys.argv[2].split(",") if len(sys.argv) == 3 else []
    domains = normalize_domains(email, given)
    result = build_history(gmail_service(), email, domains)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
