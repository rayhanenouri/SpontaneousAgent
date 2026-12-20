# SpontaneousAgent

**A human-in-the-loop agent system for spontaneous internship applications**, built on Claude Code
(skills + subagents), the Gmail API and Apollo. It finds the recruiters most likely to say yes, researches
each company, writes one tailored email per person, and lets the human review every word in Gmail.
Nothing is sent without an explicit `ACCEPTED`.

[![CI](https://github.com/rayhanenouri/SpontaneousAgent/actions/workflows/ci.yml/badge.svg)](https://github.com/rayhanenouri/SpontaneousAgent/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

<!-- DEMO GIF: record a /candidature run (draft shown → BROUILLON → Gmail draft → ACCEPTED),
     save it as docs/demo.gif and uncomment the next line.
![Demo](docs/demo.gif)
-->
> 🎬 *Demo GIF coming soon.*

---

## The problem

Spontaneous applications work when they are **specific**: a recent project of the company, a concrete
internship topic, one proof from the CV that matches it. Doing that well takes 30–60 minutes per recruiter.
Automating it naively is worse than not doing it: generic emails, the same person contacted twice, a
company that already said no contacted again, a broken or invented demo link.

This project automates the slow parts (sourcing, research, first draft, bookkeeping, follow-ups) and puts
**hard locks** on the parts that can hurt (who gets an email, when, and with what).

## Architecture

```mermaid
flowchart LR
    A[(Apollo<br/>MCP)] -->|people search<br/>+ paid email match| B["/sourcing<br/>rank recruiters"]
    B -->|inbox/&lt;folder&gt;/recruiter.md<br/>data/suivi.csv| C[check_history.py<br/>Gmail, read-only]
    C -->|refusal / do-not-contact| X[status = refus<br/>stop]
    C -->|already replied| Q[ask the human]
    C -->|first email or relance due| D[redacteur subagent<br/>Opus · web research]
    D -->|brouillon.md + meta.md| E{{Human review<br/>in the terminal}}
    E -->|remarks| D
    E -->|BROUILLON| F[send.py<br/>Gmail DRAFT + CV + signature]
    F --> G{{Human review<br/>in Gmail}}
    G -->|ACCEPTED| H[send_draft.py<br/>sends the draft unchanged]
    H --> I[fetch_replies.py<br/>/resultats analysis]
    I -->|new rules + why| M[(memory/)]
    M --> D
    H -.->|no reply after 14 / 21 / 30 days| C
```

| Piece | Kind | Role |
|---|---|---|
| `/sourcing` | Claude Code skill | Finds and ranks recruiters (Apollo), creates one folder per person in `inbox/` |
| `/candidature` | Claude Code skill | Orchestrates one folder at a time: history → draft → review → Gmail draft → send |
| `/relance` | Claude Code skill | Follow-ups: a **new** email with a **new** strategy, never a "Re:" in the old thread |
| `/resultats` | Claude Code skill | Analyses replies and tracking reports, proposes new rules |
| `redacteur` | Subagent (Opus) | Researches the company and writes the email, its 5 subject lines and its rationale |
| `scripts/check_history.py` | Python, read-only | Everything already exchanged with the person / company in Gmail |
| `scripts/send.py` | Python | Creates the Gmail **draft** after every check passes; never sends |
| `scripts/send_draft.py` | Python | The **only** code path that sends: the existing draft, unchanged |
| `scripts/fetch_replies.py` | Python, read-only | Collects replies into `data/reponses.csv` |

More in [docs/architecture.md](docs/architecture.md) and [docs/decisions.md](docs/decisions.md).

## Human-in-the-loop design

Safety does not rely on the model behaving well. It is enforced in four independent layers:

1. **Claude Code permission rules** ([`.claude/settings.json`](.claude/settings.json))
   - `allow`: read-only operations only (history check, reply fetch, free Apollo search).
   - `ask`: `send.py`, `send_draft.py` and the paid `apollo_people_match`: the human approves each call.
   - `deny`: every Apollo tool that creates, updates, deletes, merges, sends, spends credits (enrich,
     validate) or starts an agent or sequence: 40 tools offered by the Apollo MCP server on 2026-12-20,
     plus 23 older names kept in case they return. The agent cannot call them, whatever the prompt says.
     Any other Apollo tool is not allowed either, so Claude Code asks before each call.
     [`tests/test_settings.py`](tests/test_settings.py) checks the list against a snapshot of the tool
     names: when Apollo adds tools, add them to that snapshot and the test says which must be denied.
2. **Two explicit keywords, per folder.** `BROUILLON` turns a reviewed text into a Gmail draft;
   `ACCEPTED` sends that draft. Approval for one folder never carries over to another.
3. **Locks in the code.** The scripts refuse, with a clear message, and the agent is told never to work around a refusal:
   - a recipient, or anyone at a company (same site), with the status `refus`;
   - a second "first email" to someone already drafted / contacted (that must be a relance);
   - a relance before its delay (14 days after the first email, then 21, then 30), with the wrong
     number, to another recipient, or with a subject already used or starting with `Re:` / `Fwd:`;
   - a draft without a fresh history check: `historique.json` missing, for another address, or over 24 hours old;
   - a demo link that is not in a table row of `memory/demos.md`, or that does not appear exactly once;
   - a Gmail draft whose To line is not exactly the one recipient, with a Cc/Bcc not listed in `final.json`
     (`cc`), or that cannot be identified unambiguously;
   - a folder already drafted or already sent.
4. **Gmail drafts as the final review surface.** The human sees the real email (attachment, signature,
   links) in their own client and may edit it; `send_draft.py` sends it exactly as it is.

Every lock is covered by tests that run against a fake Gmail client ([`tests/`](tests/)). Mutation checks
(disabling a lock) make the suite fail.

## Installation

Requires Python 3.11+, [Claude Code](https://docs.claude.com/en/docs/claude-code), a Google account and an Apollo account.

1. **Clone and install**
   ```bash
   git clone https://github.com/rayhanenouri/SpontaneousAgent.git && cd SpontaneousAgent
   python -m venv .venv && source .venv/bin/activate
   pip install -r requirements-dev.txt && pre-commit install
   ```
2. **Gmail API.** In Google Cloud, enable the Gmail API, create an OAuth client of type *Desktop app*,
   save it as `credentials.json` at the root (git-ignored), then run:
   ```bash
   python scripts/gmail_auth.py   # opens the browser once, writes token.json (git-ignored, chmod 600)
   ```
3. **Local settings**
   ```bash
   cp .env.example .env           # SENDER_EMAIL, CV_FILENAME
   ```
4. **Your private data** (all git-ignored), from the templates:
   ```bash
   mkdir -p prompts memory/emails_acceptes data inbox reports CV/fr CV/en
   cp templates/prompts/1_prompt_original.example.md   prompts/1_prompt_original.md
   cp templates/prompts/2_infos_et_exemples.example.md prompts/2_infos_et_exemples.md
   cp templates/memory/regles_apprises.example.md      memory/regles_apprises.md
   cp templates/memory/demos.example.md                memory/demos.md
   cp templates/memory/profil.example.md               memory/profil.md
   cp templates/seeds.example.md                       seeds.md
   head -1 templates/data/suivi.example.csv > data/suivi.csv
   # then put your CV as CV/fr/$CV_FILENAME and CV/en/$CV_FILENAME, and edit every file above
   ```
5. **Apollo + Claude Code.** Add the Apollo MCP server to Claude Code (OAuth), then start `claude` in the
   project folder. The permission rules in `.claude/settings.json` load automatically.

## Usage

Inside Claude Code:

| Command | What happens |
|---|---|
| `/sourcing seeds` | Ranks the recruiters listed in `seeds.md`, shows the cost, asks before spending credits |
| `/sourcing 20` | Autonomous Apollo search for 20 new recruiters |
| `/candidature [folder]` | Next folder by priority: history → draft → your remarks → `BROUILLON` → Gmail draft → `ACCEPTED` |
| `/relance` | Follow-ups whose delay is reached, each with a new strategy |
| `/resultats` | Analysis of replies and tracking, proposed rules (added only if you validate them) |

Scripts can also be run directly:

```bash
python scripts/check_history.py jane@acme.example acme.example,acme-group.example   # read-only JSON
python scripts/send.py inbox/jane_acme          # needs inbox/jane_acme/final.json; creates a draft
python scripts/send_draft.py inbox/jane_acme    # sends that draft
python scripts/fetch_replies.py                 # data/reponses.csv
```

Development:

```bash
pytest                       # 80+ tests, fake Gmail client, no network
ruff check . && ruff format --check .
pre-commit run --all-files   # includes gitleaks
```

## Repository layout

```
.claude/            skills (sourcing, candidature, relance, resultats), redacteur subagent, permission rules
scripts/            Gmail scripts and their locks; config.py reads .env
tests/              pytest suite + in-memory fake Gmail client
templates/          anonymized examples of every private file
docs/               architecture and design decisions
# git-ignored, created locally: inbox/ data/ memory/ prompts/ reports/ CV/ seeds.md .env credentials.json token.json
```

## Limitations

- **Refusal detection is keyword-based** (French, English, German). It flags; it does not judge. The
  skills require the agent to read every reply before deciding, and a missed phrasing is possible.
- **"Same company" means the same `entreprise` value or a shared site domain**: the recruiter's email domain
  or the `Site :` line of `recruiter.md` (webmails excluded). Group domains (`Domaines :`) are not used, so
  one site's refusal does not block the group's other sites; the agent maintains those lines.
- **Gmail is the only source of truth for history.** Emails sent from another mailbox are invisible.
- **The LLM parts are not unit-tested.** Tests cover the deterministic locks; draft quality is judged by
  the human review loop and by `/resultats`.
- **Single user, local files.** `data/suivi.csv` is written atomically, but there is no locking for
  concurrent runs.
- Prompts and skills are written in French, the language the system was built and used in.
- Apollo data (titles, emails) can be stale; only verified emails or official recruiting addresses are used.

## License

[MIT](LICENSE)
