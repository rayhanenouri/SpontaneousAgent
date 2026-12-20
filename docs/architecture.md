# Architecture

## Overview

The system is a set of **Claude Code skills** (orchestration, in natural language), one **subagent**
(writing), and a few **Python scripts** (every action with side effects, and the locks around them).
The split is deliberate: the LLM decides *what* to write and *whom* to suggest; deterministic code decides
*whether* an email may be drafted or sent.

```mermaid
flowchart TB
    subgraph Claude Code
        S[/sourcing/] --> C[/candidature/]
        C --> R[redacteur<br/>subagent · Opus]
        L[/relance/] --> R
        RS[/resultats/]
    end
    subgraph Scripts["scripts/ (deterministic)"]
        H[check_history.py<br/>read-only]
        SD[send.py<br/>creates draft]
        SE[send_draft.py<br/>sends draft]
        FR[fetch_replies.py<br/>read-only]
    end
    subgraph Local["Local files (git-ignored)"]
        IN[inbox/&lt;folder&gt;/]
        CSV[data/suivi.csv]
        MEM[memory/ · prompts/]
    end
    APOLLO[(Apollo MCP)] --> S
    GMAIL[(Gmail API)]
    S --> IN & CSV
    C --> H & SD & SE
    L --> H & SD & SE
    RS --> FR
    H & SD & SE & FR <--> GMAIL
    R --> IN
    MEM --> R
    RS --> MEM
```

## One folder per person

`/sourcing` creates `inbox/<firstname_lastname_company>/` and one row in `data/suivi.csv`. Every later step
reads and writes files in that folder, so each application can be audited after the fact.

| File | Written by | Content |
|---|---|---|
| `recruiter.md` | `/sourcing` | Apollo data, company domains (`Domaines :`), why this recruiter, priority |
| `historique.json` | `check_history.py` | Emails already sent, replies, refusal / do-not-contact flags |
| `brouillon.md` | `redacteur` | 5 subject lines + recommended one, the email, a LinkedIn note |
| `meta.md` | `redacteur` | CV language, email source, research sources, demo choice, visa, length: each with its reason |
| `final.json` | `/candidature` after `BROUILLON` | `{to, subject, body, cv_lang, demo_url}` and an optional `cc` list: the validated email |
| `draft.json` | `send.py` | Gmail draft id, recipient, subject |
| `sent.json` | `send_draft.py` | Gmail message and thread ids (read by `fetch_replies.py`) |
| `relance_<N>/` | `/relance` | Same files for follow-up N, a new email with its own subject |

## Status machine (`data/suivi.csv`)

```mermaid
stateDiagram-v2
    [*] --> a_rediger: /sourcing
    a_rediger --> refus: history shows a refusal / do-not-contact
    a_rediger --> envoye: history shows an email already sent, delay not reached
    a_rediger --> brouillon_gmail: BROUILLON → send.py
    brouillon_gmail --> envoye: ACCEPTED → send_draft.py
    envoye --> relance: relance 1 sent (≥ 14 days)
    relance --> relance: relance N sent (≥ 21, then 30 days)
    envoye --> refus: refusal received
    relance --> refus: refusal received
    refus --> [*]
```

`refus` is terminal, for the person **and** for every row of the same company.

## Where each rule is enforced

| Rule | Prompt / skill | Permission rules | Code |
|---|---|---|---|
| No email without human approval | `BROUILLON`, `ACCEPTED` per folder | `ask` on both scripts | `send.py` only drafts |
| Never contact a company that refused | ✓ | | `refus_reason()` in both scripts |
| One first email per person | ✓ | | status check in both scripts |
| Relance delays 14 / 21 / 30 days | ✓ | | `delai_relance()` |
| Relance = new email, new subject | ✓ | | `Re:`/`Fwd:` and reused-subject checks; no `threadId` |
| Only real demo links | ✓ | | `known_demo_urls()` + exactly-once check |
| Send what the human saw | | | `drafts.send` by id, recipient re-checked |
| No bulk Apollo actions or spending | ✓ | `deny` list (63 tools, checked by `tests/test_settings.py`) | |

## Gmail scopes

`gmail.readonly` (history, replies), `gmail.compose` (drafts), `gmail.send` (`drafts.send`). The token lives
in `token.json` (git-ignored, `chmod 600`); `send.py` refuses a token missing any scope.
