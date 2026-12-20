# SpontaneousAgent

**An agent that writes my internship applications one by one, and never sends anything I haven't approved.**

[![CI](https://github.com/rayhanenouri/SpontaneousAgent/actions/workflows/ci.yml/badge.svg)](https://github.com/rayhanenouri/SpontaneousAgent/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

I'm a final-year engineering student looking for my end-of-studies internship in AI. Spontaneous
applications only work when they are specific: a recent project of the company, a concrete internship
topic, one proof from my CV that matches it. I was doing 20 to 30 of them a day by hand. Automating
them naively would have been worse than not automating at all: generic emails, the same person contacted
twice, a company that had already said no getting a second email.

So I built a system that does the slow parts (finding recruiters, researching each company, writing a
first draft, bookkeeping, follow-ups) and puts hard locks on the parts that can hurt: who gets an email,
when, and with what.

I designed and directed the system: the workflow, the rules, the safety locks and what each test must
prove. I built it with [Claude Code](https://docs.claude.com/en/docs/claude-code) as my coding agent, and
reviewed every change.

## Demo

<!-- DEMO GIF: record a /candidature run (draft shown → BROUILLON → Gmail draft → ACCEPTED),
     save it as docs/demo.gif and uncomment the next line.
![Demo](docs/demo.gif)
-->
> 🎬 *Demo GIF coming soon.*

## How it works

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

1. `/sourcing` ranks recruiters from Apollo and creates one folder per person, plus a row in `data/suivi.csv`.
2. Before any writing, `check_history.py` reads my Gmail for that person and their company: a refusal stops everything, and a reply goes to me.
3. The `redacteur` subagent researches the company and writes the email, five subject lines, and the reasons behind each choice.
4. I review it in the terminal. `BROUILLON` turns it into a real Gmail draft, I check it in Gmail, and `ACCEPTED` sends that exact draft.
5. Replies come back into `/resultats`, which proposes new rules for memory. I keep only the ones I agree with, and follow-ups come back through the same history check.

| Piece | Kind | Role |
|---|---|---|
| `/sourcing` | Claude Code skill | Finds and ranks recruiters (Apollo), creates one folder per person in `inbox/` |
| `/candidature` | Claude Code skill | One folder at a time: history → draft → review → Gmail draft → send |
| `/relance` | Claude Code skill | Follow-ups: a **new** email with a **new** angle, never a "Re:" in the old thread |
| `/resultats` | Claude Code skill | Analyses replies and proposes rules |
| `redacteur` | Subagent (Opus) | Researches the company, writes the email and explains its choices in `meta.md` |
| `scripts/check_history.py` | Python, read-only | Everything already exchanged with the person and the company in Gmail |
| `scripts/send.py` | Python | Creates the Gmail **draft** once every check passes; never sends |
| `scripts/send_draft.py` | Python | The **only** code path that sends: the existing draft, unchanged |
| `scripts/fetch_replies.py` | Python, read-only | Collects replies into `data/reponses.csv` |

More detail in [docs/architecture.md](docs/architecture.md) and [docs/decisions.md](docs/decisions.md).

## Engineering decisions and trade-offs

**Drafts and two approvals, not direct sending.** `send.py` only creates a Gmail draft. I approve twice:
the text in the terminal (`BROUILLON`), then the real email in Gmail (`ACCEPTED`), with the attachment,
the signature and the clickable demo link. `send_draft.py` sends the draft by its id, so what leaves is
exactly what I saw, including any word I fixed by hand in Gmail. Nothing is regenerated between review and
send. It costs me two steps per email, and in exchange one wrong keystroke can't send anything.

**Safety locks in code, not in prompts.** Prompts are instructions. A model can misread them, and long
contexts get summarized. So every rule whose violation can't be undone is checked by the scripts:
contacting a company that refused, a second "first email", an early follow-up, an invented link, a changed
recipient. A refusal from a script is deterministic and explains itself, and the skills tell the agent
never to work around it. The rules are still written in the skills, so the agent usually avoids hitting a
lock at all.

**Checking Gmail per contact, right before writing, instead of bulk extraction.** I could export my whole
mailbox once and work from that. I chose a few targeted, read-only queries per person instead, run just
before each draft. The tracking file can be wrong (emails sent from the Gmail app, a refusal that arrived
yesterday), so Gmail is the source of truth and the CSV is only a cache. The queries touch only the
messages that matter for that one decision, and a refusal from a colleague at the same company domain is
caught too. At a few dozen emails a day, the cost is a handful of API calls each.

**Opus for the writer.** The email is the whole point: one per recruiter, and a generic one burns the
contact. Writing it means research (recent projects, open internships, which team fits my CV) and
judgment (tone, length, whether to mention a visa, which demo proves the topic). At this volume, the larger
model's cost is small next to the value of a reply. It runs as a subagent with a clean context: only the
prompts, the learned rules, my accepted emails, my CV and the recruiter's folder.

**Memory rules always carry their "why".** When I correct a draft and the correction applies beyond that
email, it goes into `memory/regles_apprises.md` as a rule plus its reason, in my words. A rule without a
reason gets applied mechanically and fails in the next new situation. With the reason, the agent can apply
the principle. For example, "mention the visa only if it's a likely objection here", because a useless
sentence creates an objection that didn't exist. Learned rules override the base prompt, and
`/resultats` only proposes rules; I decide which ones are added.

## Safety and human-in-the-loop

Safety doesn't depend on the model behaving well. There are four independent layers:

1. **Claude Code permission rules** ([`.claude/settings.json`](.claude/settings.json)). Read-only commands
   run freely. Both send scripts and the paid Apollo email match need my approval on every call. 63 Apollo
   tools that could write, spend credits or start agents are denied outright.
2. **Two keywords, per folder.** `BROUILLON` makes a draft and `ACCEPTED` sends it. Approval for one
   folder never carries over to another.
3. **Locks in the scripts**, each covered by tests against an in-memory fake Gmail client
   ([`tests/fake_gmail.py`](tests/fake_gmail.py)):

| Lock | Where | Tested by |
|---|---|---|
| Never contact a refused person or company: same company name, or a shared site domain (email or `Site :`), webmails excluded | `refus_reason`, `scripts/send.py:191`, used by both scripts | `test_refuses_anyone_at_a_company_that_refused`, `test_refuses_same_email_domain_under_another_company_name`, `test_refuses_when_the_company_refused_after_the_draft`, `test_shared_group_domain_does_not_block_another_site` |
| One first email per person; anything after that is a follow-up | `scripts/send.py:329`, `scripts/send_draft.py:134` | `test_refuses_second_first_email_to_the_same_person`, `test_refuses_a_second_first_email` |
| A folder is drafted once and sent once | `scripts/send.py:280`, `scripts/send_draft.py:121` | `test_refuses_when_already_drafted_or_sent`, `test_refuses_when_already_sent` |
| Fresh history: `historique.json` exists, is for this recipient, and is under 24 hours old | `history_problem`, `scripts/send.py:243` | `test_refuses_without_historique_json`, `test_refuses_historique_json_older_than_24_hours`, `test_refuses_historique_json_of_another_email` |
| Follow-ups wait 14, then 21, then 30 days, have the right number, and use a new subject (no `Re:`/`Fwd:`) | `delai_relance`, `previous_subjects`, `scripts/send.py:166`, `:212`, `:318` | `test_relance_delay`, `test_relance_number_must_follow_nb_relances`, `test_refuses_reply_or_forward_subjects`, `test_refuses_subject_already_used_for_this_person` |
| Only real demo links: listed in `memory/demos.md`, and appearing exactly once | `known_demo_urls`, `scripts/send.py:73`, `:301` | `test_refuses_demo_url_not_in_demos_table`, `test_refuses_body_without_exactly_one_demo_url` |
| The draft goes to exactly one recipient, with no Cc/Bcc beyond the ones planned in `final.json` | `recipient_problem`, `scripts/send_draft.py:75` | `test_refuses_a_to_line_that_is_not_exactly_the_recipient`, `test_refuses_a_cc_or_bcc_added_in_gmail`, `test_refuses_a_cc_beyond_those_listed_in_final_json` |
| Refusals are flagged even inside an out-of-office reply | `scripts/check_history.py:110` | `test_refusal_inside_an_out_of_office_reply_is_flagged`, `test_common_refusal_phrasings_are_detected` |
| Every Apollo tool that writes or spends is denied | `.claude/settings.json` | `tests/test_settings.py` |

4. **Gmail as the last review.** I see the real email in my own client before it leaves, and I can still
   edit it there.

## Reliability and governance

Only what the code does today, with where it does it.

**Reliability**
- **No double sends.** `send.py` refuses a folder that already has `draft.json` or `sent.json`
  (`scripts/send.py:280`), and refuses a first email to anyone already drafted or contacted in
  `data/suivi.csv` (`:329`). `send_draft.py` refuses if `sent.json` exists (`scripts/send_draft.py:121`) or the
  tracker shows the person was already emailed (`:134`).
- **Fresh history before any draft.** `check_history.py` stamps its output with `genere_le`
  (`scripts/check_history.py:258`). `send.py` refuses if it's missing, for someone else, or more than 24 hours
  old (`scripts/send.py:243`).
- **Exact recipients.** The draft's To line must parse to exactly the one validated address, and every Cc or
  Bcc must be listed in `final.json` (`scripts/send_draft.py:61`, `:75`).
- **Draft fallback with an exact match.** If I recreate a draft in Gmail, its id changes. `send_draft.py` then
  looks it up by recipient and subject, with the same exact To match, and refuses unless exactly one draft
  fits (`scripts/send_draft.py:85`).
- **Atomic tracker writes.** `data/suivi.csv` is written to a temporary file and then renamed
  (`scripts/send.py:141`).
- **CI on every push and pull request** ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

**Governance**
- **Least privilege.** Allow, ask and deny rules in `.claude/settings.json`: 10 allowed, 3 asked, 63 Apollo
  tools denied. `tests/test_settings.py` checks the deny list against a snapshot of Apollo's tool names. `send.py`
  stops if the Gmail token is missing any of the three scopes it needs (`scripts/send.py:88`).
- **Human approval gates.** `BROUILLON`, then `ACCEPTED`, per folder, plus a Claude Code permission prompt on
  each run of `send.py` and `send_draft.py`.
- **Audit trail.** Each person has a folder: `recruiter.md` (why this recruiter), `historique.json` (what
  Gmail showed), `meta.md` (the writer's sources and the reason for every choice), `final.json` (the approved
  text), `draft.json` and `sent.json` (Gmail ids). `data/suivi.csv` tracks every status change.
- **Privacy.** My CV, prompts, memory, recruiters, tracking data and credentials are git-ignored
  ([`.gitignore`](.gitignore)). `templates/` holds anonymized examples. gitleaks runs in pre-commit and on the
  full history in CI, and commits use a GitHub noreply address.
- **Contact rules.** `check_history.py` flags refusals and "do not contact" requests
  (`scripts/check_history.py:121`). The skills then set the status `refus` for the person and the company,
  and from then on both scripts refuse them. Detection is by keywords, so the skills also require reading
  every reply before deciding.

## Testing and CI

- **181 tests**, run with `pytest`, no network: an in-memory fake Gmail client stands in for the API, the
  project files are redirected to a temporary folder, and any attempt to build a real Gmail client fails
  the test.
- **Red, then green.** For each safety fix, I wrote the tests first, watched them fail against the old code,
  then made the fix and watched them pass. Each fix is one commit with its tests, in
  [PR #1](https://github.com/rayhanenouri/SpontaneousAgent/pull/1).
- **Pre-commit**: gitleaks, ruff (lint and format), and JSON/YAML/TOML, whitespace and private-key checks.
- **CI** (GitHub Actions): ruff and pytest on Python 3.11, 3.12 and 3.13, plus gitleaks on the full git
  history.

```bash
pytest
ruff check . && ruff format --check .
pre-commit run --all-files
```

## What I learned, and what's next

- **The model is not where the risk is.** The writing is good when the context is good. The real risk is
  in the actions: who receives an email, and when. So I gave the model judgment over the words, and gave
  code the final say over who gets an email and when.
- **Review my own safety claims.** A review of the whole flow found five locks that were weaker than this
  README used to say. For example, a recipient check that only tested whether the address appeared somewhere
  in the To line, and an Apollo deny list that named tools that no longer existed. Each one is now fixed
  and tested.
- **Approval works better on the real artifact.** Reviewing the email in Gmail catches things a Markdown
  preview never shows: the attachment name, the signature, a link that doesn't render.

**Next.** Once I have enough replies, I want to measure what actually works. Reply rates by subject line,
angle, country, company size and recruiter role, compared fairly, since the samples will be small. I'd
like `/resultats` to base its proposed rules on that data rather than on impressions. I'd also like an
evaluation set of past drafts with my corrections, so I can check that a prompt change doesn't undo a
lesson the system already learned.

## Setup

Requires Python 3.11+, Claude Code, a Google account and an Apollo account.

1. **Install.**
   ```bash
   git clone https://github.com/rayhanenouri/SpontaneousAgent.git && cd SpontaneousAgent
   python -m venv .venv && source .venv/bin/activate
   pip install -r requirements-dev.txt && pre-commit install
   ```
2. **Connect Gmail.** In Google Cloud, enable the Gmail API, create an OAuth client of type *Desktop app*,
   save it as `credentials.json` at the root (git-ignored), then run `python scripts/gmail_auth.py`. It
   opens the browser once and writes `token.json` (git-ignored, `chmod 600`).
3. **Local settings.** `cp .env.example .env`, then set `SENDER_EMAIL` and `CV_FILENAME`.
4. **Your private files**, created from the templates (all git-ignored):
   ```bash
   mkdir -p prompts memory/emails_acceptes data inbox reports CV/fr CV/en
   cp templates/prompts/1_prompt_original.example.md   prompts/1_prompt_original.md
   cp templates/prompts/2_infos_et_exemples.example.md prompts/2_infos_et_exemples.md
   cp templates/memory/regles_apprises.example.md      memory/regles_apprises.md
   cp templates/memory/demos.example.md                memory/demos.md
   cp templates/memory/profil.example.md               memory/profil.md
   cp templates/seeds.example.md                       seeds.md
   head -1 templates/data/suivi.example.csv > data/suivi.csv
   ```
   Then put your CV in `CV/fr/` and `CV/en/`, and edit each file.
5. **Run it.** Add the Apollo MCP server to Claude Code (OAuth), start `claude` in the project folder, and
   use `/sourcing seeds` or `/sourcing 20`, then `/candidature`, `/relance` and `/resultats`.

## Limitations

- **Refusal detection is keyword-based** (French, English, German). It flags; it doesn't judge. The skills
  require reading every reply, but a phrasing I didn't anticipate can still be missed.
- **Gmail is the only source of history.** Emails sent from another mailbox are invisible to it.
- **The locks trust local files.** The scripts decide from `data/suivi.csv` and each folder's JSON files, and
  the agent may edit local files without asking. The history check and my review cover most of this, but it
  is a single-user tool that trusts its own working folder.
- **Group domains are not used for refusals.** One site's refusal blocks that site, not the whole group,
  so two sites of a group need distinct names and domains.
- **The LLM parts aren't unit-tested.** Tests cover the deterministic locks. Draft quality is judged by my
  review and by `/resultats`.
- **Single user, no locking** for concurrent runs.
- **Apollo data can be stale.** Only verified emails or official recruiting addresses are used.
- The prompts and skills are in French, the language I built and used the system in.

## License

[MIT](LICENSE)
