"""Send the existing Gmail DRAFT of one inbox/ folder, as it is in Gmail.

Usage: python scripts/send_draft.py <folder>

Run only after the candidate's explicit ACCEPTED for this precise folder. The draft was created
by scripts/send.py (id in <folder>/draft.json) and possibly edited by hand in
Gmail. Its content is NOT modified here: it is sent with users.drafts.send.

If the draft id of draft.json no longer exists, the draft is looked up by
recipient and subject (exactly one match required).

<folder> is inbox/<dossier> (first email) or inbox/<dossier>/relance_<N>
(relance N: a new separate email to a person already contacted).

Refuses if <folder>/sent.json exists, if the recipient or the company (same
"entreprise", same site) has the status "refus", if the draft's To line is not
exactly the one recipient, if it has a Cc or Bcc not listed in the "cc" of
<folder>/final.json, and:
- first email: if the recipient already has the status "envoye" or "relance";
- relance N: if the row is not "envoye"/"relance" or nb_relances != N-1.

Writes <folder>/sent.json {"id", "threadId", ...} (read by fetch_replies.py)
and updates data/suivi.csv with today's date:
- first email: status "envoye", nb_relances 0; but if inbox/<dossier>/
  historique.json shows K earlier emails to this person, it is relance K:
  status "relance", nb_relances K;
- relance N: status "relance", nb_relances N.
"""

import json
import sys
from datetime import date, datetime
from email.utils import getaddresses
from pathlib import Path

from googleapiclient.errors import HttpError

from send import (
    ACTIVE_STATUSES,
    gmail_service,
    locate,
    nb_relances,
    read_suivi,
    refus_reason,
    write_suivi,
)


def header(message, name):
    for h in message.get("payload", {}).get("headers", []):
        if h.get("name", "").lower() == name.lower():
            return h.get("value", "")
    return ""


def addresses(header_value):
    """Email addresses of a To/Cc/Bcc header, lower case: '"A" <A@x.com>, b@y.com' -> ['a@x.com', 'b@y.com']."""
    return [addr.strip().lower() for _, addr in getaddresses([header_value or ""]) if addr.strip()]


def only_recipient(message, to):
    """True if the To line is exactly one address, equal to <to>."""
    return addresses(header(message, "To")) == [to.strip().lower()]


def planned_cc(folder):
    """Cc addresses validated with the email: the "cc" list of <folder>/final.json."""
    final = folder / "final.json"
    if not final.exists():
        return set()
    cc = json.loads(final.read_text(encoding="utf-8")).get("cc") or []
    return {a for item in ([cc] if isinstance(cc, str) else cc) for a in addresses(str(item))}


def recipient_problem(message, to, allowed_cc):
    """Why the draft's recipients are not exactly the validated ones, or None."""
    if not only_recipient(message, to):
        return f"le destinataire du brouillon ({header(message, 'To')}) n'est pas exactement {to}, seul"
    extra = [a for a in addresses(header(message, "Cc")) + addresses(header(message, "Bcc")) if a not in allowed_cc]
    if extra:
        return f"copie (Cc/Bcc) non prévue dans final.json « cc » : {', '.join(extra)}"
    return None


def find_draft(service, info):
    """Draft of draft.json by id, else by recipient + subject."""
    try:
        return service.users().drafts().get(userId="me", id=info["draft_id"], format="full").execute()
    except HttpError as e:
        if e.resp.status != 404:
            raise
    matches = []
    page = None
    while True:
        resp = service.users().drafts().list(userId="me", q=f"to:{info['to']}", pageToken=page).execute()
        for d in resp.get("drafts", []):
            full = service.users().drafts().get(userId="me", id=d["id"], format="full").execute()
            msg = full["message"]
            if only_recipient(msg, info["to"]) and header(msg, "Subject").strip() == info["subject"].strip():
                matches.append(full)
        page = resp.get("nextPageToken")
        if not page:
            break
    if len(matches) != 1:
        sys.exit(
            f"Refusé : {len(matches)} brouillon(s) trouvé(s) pour {info['to']} avec l'objet "
            f"« {info['subject']} » (il en faut exactement 1)."
        )
    return matches[0]


def main():
    if len(sys.argv) != 2:
        sys.exit("Usage : python scripts/send_draft.py <dossier>")
    folder = Path(sys.argv[1]).resolve()
    dossier_dir, dossier, relance_n = locate(folder)
    draft_path = folder / "draft.json"
    sent_path = folder / "sent.json"

    if sent_path.exists():
        sys.exit(f"Refusé : {sent_path} existe déjà, ce dossier a déjà été envoyé.")
    if not draft_path.exists():
        sys.exit(f"Refusé : {draft_path} introuvable (lance d'abord BROUILLON / send.py).")
    info = json.loads(draft_path.read_text(encoding="utf-8"))
    to = info["to"].strip()

    rows = read_suivi()
    row = next((r for r in rows if r.get("dossier") == dossier), None)
    reason = refus_reason(rows, to, row.get("entreprise") if row else "", dossier)
    if reason:
        sys.exit(f"Refusé : {reason}. On ne recontacte pas après un refus.")
    if relance_n is None:
        for r in rows:
            if r.get("email", "").strip().lower() == to.lower() and r.get("statut") in ACTIVE_STATUSES:
                sys.exit(f"Refusé : {to} a déjà le statut '{r.get('statut')}' (dossier {r.get('dossier')}).")
    else:
        if row is None or row.get("statut") not in ACTIVE_STATUSES:
            sys.exit(f"Refusé : relance impossible, statut de {dossier} : {row.get('statut') if row else 'absent'}.")
        if nb_relances(row) != relance_n - 1:
            sys.exit(f"Refusé : {dossier} a nb_relances={nb_relances(row)}, pas {relance_n - 1}.")

    service = gmail_service()
    draft = find_draft(service, info)
    msg = draft["message"]

    problem = recipient_problem(msg, to, planned_cc(folder))
    if problem:
        sys.exit(f"Refusé : {problem}.")

    sent = service.users().drafts().send(userId="me", body={"id": draft["id"]}).execute()

    sent_path.write_text(
        json.dumps(
            {
                "id": sent["id"],
                "threadId": sent.get("threadId"),
                "draft_id": draft["id"],
                "to": to,
                "subject": header(msg, "Subject"),
                "sent_at": datetime.now().isoformat(timespec="seconds"),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    if relance_n is not None:
        statut, nb = "relance", relance_n
    else:
        hist = dossier_dir / "historique.json"
        earlier = len(json.loads(hist.read_text(encoding="utf-8")).get("envoyes", [])) if hist.exists() else 0
        statut, nb = ("relance", earlier) if earlier else ("envoye", 0)

    today = date.today().isoformat()
    if row is None:
        row = {"dossier": dossier, "email": to}
        rows.append(row)
    row["statut"] = statut
    row["date"] = today
    row["nb_relances"] = str(nb)
    write_suivi(rows)

    print(f"Email envoyé à {to} (message {sent['id']}). Statut '{statut}', nb_relances {nb}, le {today}.")


if __name__ == "__main__":
    main()
