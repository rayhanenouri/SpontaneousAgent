"""Create the Gmail DRAFT of the validated application email of one inbox/ folder.

Nothing is sent: the draft is checked in Gmail (Mailsuite tracks its links
automatically), and after ACCEPTED it is sent as is by scripts/send_draft.py.

Usage: python scripts/send.py <folder>

Reads <folder>/final.json {"to", "subject", "body", "cv_lang", "demo_url"}, with an
optional "cc" list (the only copies send_draft.py will accept), and
creates an HTML Gmail draft with CV/<cv_lang>/<CV_FILENAME> attached (CV_FILENAME
from .env) and
the default Gmail signature of the account appended at the end.

The body must contain demo_url exactly once, written in clear ("démo en ligne :
<url>"); it becomes a clickable link in the HTML part. demo_url must be one of
the URLs listed in memory/demos.md.

Two kinds of folder:
- inbox/<dossier>: first email to this person. Sets the status
  "brouillon_gmail". Refuses if the recipient already has the status
  "brouillon_gmail", "envoye" or "relance" (then it is a relance).
- inbox/<dossier>/relance_<N>: relance number N, a NEW separate email (new
  subject, no threadId) to a person already contacted without reply. The row
  must be "envoye" or "relance" with nb_relances = N-1, and the delay must be
  reached (14 days after the first email, then 21, then 30 between relances).
  The status is not changed here (send_draft.py updates it after sending).

Always refuses: a recipient or a company (same "entreprise" value, or same
site domain) with the status "refus"; a subject already used for this person, or
starting with "Re:"; an existing <folder>/draft.json or <folder>/sent.json; a
<folder>/historique.json that is missing, for another email, or over 24 h old
(the history must be checked with check_history.py just before drafting).

Writes <folder>/draft.json.
"""

import base64
import csv
import html
import json
import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from email.utils import getaddresses
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from config import CV_FILENAME, WEBMAIL

ROOT = Path(__file__).resolve().parent.parent
TOKEN = ROOT / "token.json"
SUIVI = ROOT / "data" / "suivi.csv"
FIELDS = ["dossier", "nom", "entreprise", "pays", "email", "source_email", "statut", "date", "nb_relances", "priorite"]
SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
]
CV_NAME = CV_FILENAME
BLOCKING_STATUSES = ("brouillon_gmail", "envoye", "relance")
ACTIVE_STATUSES = ("envoye", "relance")
RELANCE_DIR = re.compile(r"^relance_(\d+)$")
DEMOS = ROOT / "memory" / "demos.md"
HISTORY_MAX_AGE = timedelta(hours=24)


def known_demo_urls():
    """Demo URLs listed in memory/demos.md (table rows only)."""
    if not DEMOS.exists():
        return set()
    urls = set()
    for line in DEMOS.read_text(encoding="utf-8").splitlines():
        if line.startswith("|"):
            urls.update(re.findall(r"https?://[^\s|)]+", line))
    return urls


def gmail_service():
    if not TOKEN.exists():
        sys.exit("token.json introuvable : lance d'abord python scripts/gmail_auth.py")
    granted = set(json.loads(TOKEN.read_text()).get("scopes", []))
    missing = [s for s in SCOPES if s not in granted]
    if missing:
        sys.exit(
            "token.json n'a pas les autorisations nécessaires ("
            + ", ".join(missing)
            + ") : relance python scripts/gmail_auth.py"
        )
    creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            TOKEN.write_text(creds.to_json())
        else:
            sys.exit("token.json invalide : relance python scripts/gmail_auth.py")
    return build("gmail", "v1", credentials=creds)


def default_signature(service):
    """HTML signature of the default send-as address ('' if none)."""
    send_as = service.users().settings().sendAs().list(userId="me").execute().get("sendAs", [])
    for entry in send_as:
        if entry.get("isDefault"):
            return entry.get("signature", "") or ""
    for entry in send_as:
        if entry.get("isPrimary"):
            return entry.get("signature", "") or ""
    return ""


def body_to_html(body, link_url=None):
    """Plain text to HTML: paragraphs on blank lines, <br> on single newlines.
    link_url, if given, becomes a clickable link (tracked by Mailsuite)."""
    paragraphs = re.split(r"\n\s*\n", body.strip())
    out = "\n".join("<p>" + "<br>".join(html.escape(line) for line in p.split("\n")) + "</p>" for p in paragraphs)
    if link_url:
        esc = html.escape(link_url)
        out = out.replace(esc, f'<a href="{esc}">{esc}</a>', 1)
    return out


def html_to_text(fragment):
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li)>", "\n", fragment)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


def read_suivi():
    if not SUIVI.exists():
        return []
    with SUIVI.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_suivi(rows):
    SUIVI.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=SUIVI.parent, suffix=".csv")
    with os.fdopen(fd, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, SUIVI)


def locate(folder):
    """(dossier_dir, dossier, N) ; N is None for a first email, else the relance number."""
    m = RELANCE_DIR.match(folder.name)
    if m:
        return folder.parent, folder.parent.name, int(m.group(1))
    return folder, folder.name, None


def nb_relances(row):
    try:
        return int(row.get("nb_relances") or 0)
    except ValueError:
        return 0


def delai_relance(nb):
    """Days to wait before the next relance, after nb relances already sent."""
    return 14 if nb == 0 else 21 if nb == 1 else 30


def clean_domain(value):
    """'https://www.Acme.com/fr/' or 'jane@Acme.com' -> 'acme.com'; '' for a webmail."""
    d = (value or "").strip().lower().rsplit("@", 1)[-1]
    d = re.sub(r"^https?://", "", d).removeprefix("www.").split("/")[0].strip(" .")
    return "" if d in WEBMAIL else d


def site_domains(email, dossier):
    """Domains that identify one site of a company: the email's, and the 'Site :' line
    of inbox/<dossier>/recruiter.md. Group domains (the 'Domaines :' line) are left out
    on purpose: one site's refusal must not block the group's other sites."""
    domains = {clean_domain(email)}
    recruiter = ROOT / "inbox" / (dossier or "") / "recruiter.md"
    if dossier and recruiter.exists():
        m = re.search(r"(?im)^site\s*:\s*(\S+)", recruiter.read_text(encoding="utf-8"))
        if m:
            domains.add(clean_domain(m.group(1)))
    return domains - {""}


def refus_reason(rows, to, entreprise, dossier=None):
    """Why this recipient or company must not be contacted, or None.
    Same company = same 'entreprise' value, or a shared site domain (email or 'Site :')."""
    ent = (entreprise or "").strip().casefold()
    mine = site_domains(to, dossier)
    for row in rows:
        if row.get("statut") != "refus":
            continue
        if row.get("email", "").strip().lower() == to.lower():
            return f"{to} a le statut 'refus' (dossier {row.get('dossier')})"
        if ent and row.get("entreprise", "").strip().casefold() == ent:
            return f"l'entreprise {entreprise} a le statut 'refus' (dossier {row.get('dossier')})"
        shared = mine & site_domains(row.get("email", ""), row.get("dossier"))
        if shared:
            return (
                f"le domaine {', '.join(sorted(shared))} est celui de {row.get('entreprise') or row.get('dossier')}, "
                f"au statut 'refus' (dossier {row.get('dossier')})"
            )
    return None


def previous_subjects(dossier_dir, folder):
    """Subjects already used for this person: historique.json, earlier final.json."""
    subjects = set()
    candidates = [dossier_dir, *sorted(dossier_dir.glob("relance_*"))]
    for d in candidates:
        hist = d / "historique.json"
        if hist.exists():
            for e in json.loads(hist.read_text(encoding="utf-8")).get("envoyes", []):
                subjects.add(e.get("objet", ""))
        fin = d / "final.json"
        if d != folder and fin.exists() and ((d / "sent.json").exists() or (d / "draft.json").exists()):
            subjects.add(json.loads(fin.read_text(encoding="utf-8")).get("subject", ""))
    return {s.strip().casefold() for s in subjects if s.strip()}


def cc_list(value):
    """The optional "cc" of final.json: a list of single email addresses (ValueError otherwise)."""
    if value in (None, "", []):
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError("« cc » doit être une liste d'adresses email")
    out = []
    for item in value:
        parsed = getaddresses([item])
        addr = parsed[0][1].strip() if len(parsed) == 1 else ""
        if not re.fullmatch(r"[^@\s,]+@[^@\s,]+\.[^@\s,]+", addr) or addr.lower() != item.strip().lower():
            raise ValueError(f"adresse cc invalide : {item!r} (une seule adresse, sans nom)")
        out.append(addr)
    return out


def history_problem(folder, to, max_age=HISTORY_MAX_AGE):
    """Why <folder>/historique.json does not prove a fresh history check for <to>, or None.
    It must exist, be for this recipient, and be under 24 h old ("genere_le", written by
    check_history.py; the file's modification time for older files without it)."""
    path = folder / "historique.json"
    if not path.exists():
        return f"{path} introuvable : lance d'abord python scripts/check_history.py et écris son résultat"
    try:
        hist = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return f"{path} n'est pas un JSON valide : relance check_history.py"
    email = str(hist.get("email", "")).strip().lower()
    if email != to.strip().lower():
        return f"{path} est l'historique de {email or '(aucun email)'}, pas de {to} : relance check_history.py"
    try:
        generated = datetime.fromisoformat(hist["genere_le"])
    except (KeyError, TypeError, ValueError):
        generated = datetime.fromtimestamp(path.stat().st_mtime)
    if datetime.now() - generated > max_age:
        return (
            f"{path} date du {generated.isoformat(timespec='minutes')}, plus de 24 h : "
            "relance check_history.py avant de créer le brouillon"
        )
    return None


def main():
    if len(sys.argv) != 2:
        sys.exit("Usage : python scripts/send.py <dossier>")
    folder = Path(sys.argv[1]).resolve()
    dossier_dir, dossier, relance_n = locate(folder)

    final_path = folder / "final.json"
    draft_path = folder / "draft.json"
    sent_path = folder / "sent.json"
    for p in (draft_path, sent_path):
        if p.exists():
            sys.exit(f"Refusé : {p} existe déjà pour ce dossier.")
    if not final_path.exists():
        sys.exit(f"Refusé : {final_path} introuvable.")

    final = json.loads(final_path.read_text(encoding="utf-8"))
    missing = [k for k in ("to", "subject", "body", "cv_lang", "demo_url") if not final.get(k)]
    if missing:
        sys.exit(f"Refusé : champs manquants dans final.json : {', '.join(missing)}")
    to = final["to"].strip()
    body = final["body"]
    demo_url = final["demo_url"].strip()
    cv_lang = final["cv_lang"].strip().lower()
    if cv_lang not in ("fr", "en"):
        sys.exit(f"Refusé : cv_lang doit être 'fr' ou 'en', pas {cv_lang!r}.")
    cv_path = ROOT / "CV" / cv_lang / CV_NAME
    if not cv_path.exists():
        sys.exit(f"Refusé : CV introuvable : {cv_path}")

    if demo_url not in known_demo_urls():
        sys.exit(f"Refusé : {demo_url} n'est pas une URL de démo de memory/demos.md.")
    if body.count(demo_url) != 1:
        sys.exit(f"Refusé : le corps doit contenir exactement une fois l'URL de la démo : {demo_url}")

    rows = read_suivi()
    row = next((r for r in rows if r.get("dossier") == dossier), None)
    reason = refus_reason(rows, to, row.get("entreprise") if row else "", dossier)
    if reason:
        sys.exit(f"Refusé : {reason}. On ne recontacte pas après un refus.")
    try:
        cc = cc_list(final.get("cc"))
    except ValueError as e:
        sys.exit(f"Refusé : {e}.")
    for addr in cc:
        reason = refus_reason(rows, addr, "")
        if reason:
            sys.exit(f"Refusé : copie (cc) {addr} : {reason}. On ne recontacte pas après un refus.")

    subject = final["subject"].strip()
    if subject.lower().startswith(("re:", "re :", "tr:", "fwd:", "fw:")):
        sys.exit("Refusé : une relance est un nouvel email, son objet ne doit pas commencer par Re:/Fwd:.")
    if subject.casefold() in previous_subjects(dossier_dir, folder):
        sys.exit("Refusé : cet objet a déjà été utilisé pour cette personne ; il faut un nouvel objet.")

    problem = history_problem(folder, to)
    if problem:
        sys.exit(f"Refusé : {problem}.")

    if relance_n is None:
        for r in rows:
            if r.get("email", "").strip().lower() == to.lower() and r.get("statut") in BLOCKING_STATUSES:
                sys.exit(
                    f"Refusé : {to} a déjà le statut '{r.get('statut')}' (dossier {r.get('dossier')}). "
                    f"Pour une relance, utilise inbox/{r.get('dossier')}/relance_<N>."
                )
    else:
        if row is None:
            sys.exit(f"Refusé : aucune ligne '{dossier}' dans data/suivi.csv pour cette relance.")
        if row.get("statut") not in ACTIVE_STATUSES:
            sys.exit(f"Refusé : relance impossible, le statut de {dossier} est '{row.get('statut')}'.")
        if row.get("email", "").strip().lower() != to.lower():
            sys.exit(f"Refusé : le destinataire {to} n'est pas celui de {dossier} ({row.get('email')}).")
        nb = nb_relances(row)
        if relance_n != nb + 1:
            sys.exit(f"Refusé : {dossier} a nb_relances={nb}, ce dossier devrait être relance_{nb + 1}.")
        last = date.fromisoformat(row["date"][:10])
        wait = delai_relance(nb)
        if (date.today() - last).days < wait:
            sys.exit(
                f"Refusé : délai non atteint ({wait} jours après le {last.isoformat()}, "
                f"soit à partir du {date.fromordinal(last.toordinal() + wait).isoformat()})."
            )

    service = gmail_service()
    signature = default_signature(service)

    html_body = body_to_html(body, demo_url)
    text_body = body
    if signature:
        html_body += f'\n<br><div class="gmail_signature">{signature}</div>'
        text_body += "\n\n-- \n" + html_to_text(signature)
    html_doc = f'<div dir="ltr">{html_body}</div>'

    msg = EmailMessage()
    msg["To"] = to
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg["Subject"] = subject
    msg.set_content(text_body)
    msg.add_alternative(html_doc, subtype="html")
    msg.add_attachment(cv_path.read_bytes(), maintype="application", subtype="pdf", filename=CV_NAME)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()

    draft = service.users().drafts().create(userId="me", body={"message": {"raw": raw}}).execute()

    draft_path.write_text(
        json.dumps(
            {
                "draft_id": draft["id"],
                "message_id": draft["message"]["id"],
                "threadId": draft["message"].get("threadId"),
                "to": to,
                "cc": cc,
                "subject": subject,
                "relance": relance_n,
                "cv_lang": cv_lang,
                "demo_url": demo_url,
                "signature_ajoutee": bool(signature),
                "created_at": datetime.now().isoformat(timespec="seconds"),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    if relance_n is not None:
        print(
            f"Brouillon Gmail de la relance {relance_n} créé pour {to} (brouillon {draft['id']}). Rien n'a été envoyé."
        )
        if not signature:
            print("Attention : aucune signature Gmail par défaut trouvée.")
        return

    today = date.today().isoformat()
    for row in rows:
        if row.get("dossier") == dossier:
            row["statut"] = "brouillon_gmail"
            row["date"] = today
            row["email"] = to
            break
    else:
        rows.append({"dossier": dossier, "email": to, "statut": "brouillon_gmail", "date": today})
    write_suivi(rows)

    print(f"Brouillon Gmail créé pour {to} (brouillon {draft['id']}). Rien n'a été envoyé.")
    if not signature:
        print("Attention : aucune signature Gmail par défaut trouvée.")


if __name__ == "__main__":
    main()
