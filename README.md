# SpontaneousAgent

<a href="https://rayhanenouri.github.io/SpontaneousAgent/"><img src="https://img.shields.io/badge/%E2%96%B6%20Live%20demo-FFD60A?style=for-the-badge" alt="▶ Live demo" height="48"></a>

**An AI system that helps me find the recruiters who are actually looking for my profile, and write to
each of them about their real needs. I correct, modify and tailor every email before I approve it.**

[![CI](https://github.com/rayhanenouri/SpontaneousAgent/actions/workflows/ci.yml/badge.svg)](https://github.com/rayhanenouri/SpontaneousAgent/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

## Why I built this

I'm a final-year engineering student looking for my end-of-studies internship in AI, abroad. I started the
usual way: spontaneous applications by hand, 10 to 15 a day. Most of them went to people who were never
going to hire someone like me. They didn't recruit interns, or they couldn't take on interns
at the time.

The problem wasn't writing more emails. It was writing to the right people, about the right thing.
So I built a system that does what I was doing badly by hand:

- **Find the recruiters who search for my profile.** They hire interns directly, their company works on AI
  or is hiring in AI right now, and they take international interns. Everyone else is ranked lower or left
  out, so I don't spend time on people who were never looking for me.
- **Understand what each company needs.** Before writing, the agent reads about the company's recent
  projects and open positions, and matches one of them to something I have actually done.
- **Match my profile to that need.** Find what in my profile can serve the company's need, work out how I
  would work on it, and start brainstorming.

## "So your applications are written by AI?"

That's a fair question, and it's the first one I'd ask. Here's my honest answer.

- **I approve every email, twice.** First the text in my terminal, then the real email in my Gmail, where I
  can still change any word. The only script that sends can only send a draft I have already seen, and it
  runs only after my `ACCEPTED` and a permission prompt I click myself.
- **It's built from my real profile.** The agent works from my CV and my profile, and I check every claim
  before approving. Demo links must come from my own list, or the script refuses to create the draft.
- **The model drafts; the choices are mine.** Who to contact, what to propose, what I can honestly claim,
  what tone I want. When I correct a draft, the correction is saved with its reason, so the next drafts
  follow it.
- **Fewer, better emails, not mass mailing.** The point is to stop writing to people who aren't hiring
  someone like me, and to make each email specific to the person reading it.

I designed and directed this system: the workflow, the rules, the safety checks and what each test must
prove. I built it with [Claude Code](https://docs.claude.com/en/docs/claude-code) as my coding agent, and I
reviewed the plan, the evidence and the tests for every change.

## Demo

<!-- DEMO GIF: record a /candidature run (draft shown → BROUILLON → Gmail draft → ACCEPTED),
     save it as docs/demo.gif and uncomment the next line.
![Demo](docs/demo.gif)
-->
> 🎬 *Demo GIF coming soon.*

## How it works

```mermaid
flowchart LR
    A[(Apollo)] --> B["/sourcing<br/>rank recruiters"]
    B --> C[check_history.py<br/>Gmail, read-only]
    C -->|refused / do not contact| X[stop]
    C -->|already replied| Q[ask me]
    C -->|first email or follow-up due| D[writer subagent<br/>research + draft]
    D --> E{{my review<br/>in the terminal}}
    E -->|remarks| D
    E -->|BROUILLON| F[send.py<br/>Gmail draft]
    F --> G{{my review<br/>in Gmail}}
    G -->|ACCEPTED| H[send_draft.py<br/>sends that draft]
    H --> I["/resultats<br/>replies → rules"]
    I --> M[(memory)]
    M --> D
```

1. **Sourcing** ranks recruiters from Apollo by how likely they are to hire someone with my profile.
2. **History check**: before writing anything, the system reads my Gmail for that person and their company.
   A refusal stops everything, and a reply comes to me.
3. **Writing**: a subagent researches the company, writes the email and explains each choice in `meta.md`.
4. **Two approvals**: `BROUILLON` turns my reviewed text into a Gmail draft, and `ACCEPTED` sends that
   exact draft.
5. **Learning**: replies feed `/resultats`, which proposes new rules. I keep only the ones I agree with.

It runs as Claude Code skills (`/sourcing`, `/candidature`, `/relance`, `/resultats`), one writer subagent,
and four small Python scripts that do everything with side effects. Details are in
[docs/architecture.md](docs/architecture.md).

## Design decisions

**The model writes; code decides who gets an email.** Prompts can be misread, and long contexts get
summarized. So every rule whose violation can't be undone is checked in code: contacting a company that
refused, a second first email, an early follow-up, an invented link, a changed recipient. The model has
freedom over the words, and none over who receives them.

**Gmail drafts and two approvals.** `send.py` can only create a draft. `send_draft.py` sends that draft by
its id, so what leaves is exactly what I saw in Gmail, including any edit I made there. It costs me one
extra step per email.

**Check Gmail per contact, right before writing.** I don't extract my mailbox in bulk. The tracking file can
be out of date: an email sent from the Gmail app, or a refusal that arrived yesterday. So a few read-only queries
run per person, just before each draft. They also catch a refusal from someone else at the same company.

**A strong model for the writer.** One generic email burns the contact, and the volume is small, so I use
Opus for the research and writing. It runs as a subagent with a clean context: my CV, my rules, my past
approved emails and the recruiter's folder.

**Every learned rule keeps its "why".** "Mention the visa only if it's a likely objection here" works in new
situations. "Don't mention the visa" doesn't. The reason is what lets the model apply the principle.

More in [docs/decisions.md](docs/decisions.md).

## Safety, reliability and governance

What the code does today, with where it does it:

- **Approval gates.** `BROUILLON`, then `ACCEPTED`, per folder, plus a Claude Code permission prompt on each
  run of the two send scripts ([`.claude/settings.json`](.claude/settings.json)).
- **No contact after a refusal.** Refusals and "do not contact" requests are flagged, even inside an
  out-of-office reply. A refused person, or anyone at the same company (same name or same site domain), is
  then refused by both scripts (`scripts/send.py:191`).
- **No double sends.** A folder is drafted once and sent once, and a second first email to the same person is
  refused (`scripts/send.py:280`, `:329`, `scripts/send_draft.py:121`).
- **Fresh history.** No draft unless the Gmail history check is for this recipient and under 24 hours old
  (`scripts/send.py:243`).
- **Exact recipients.** The draft must go to exactly one validated address, with no Cc or Bcc beyond the ones
  I planned (`scripts/send_draft.py:75`).
- **Follow-ups that respect people.** A new email with a new subject, never a `Re:`, after 14, then 21, then
  30 days.
- **Least privilege.** 63 Apollo tools that could write data, spend credits or start agents are denied
  outright, and a test checks that list.
- **Audit trail.** Each contact has a folder with why they were chosen, what Gmail showed, the writer's
  sources and reasons, the approved text, and the Gmail ids. `data/suivi.csv` tracks every status change.
- **Privacy.** My CV, prompts, contacts and credentials are git-ignored, gitleaks scans every commit, and
  commits use a GitHub noreply address.

## Testing and CI

- **181 tests** with `pytest`, against an in-memory fake Gmail client. No network, no real data.
- **Every safety check has tests** in [`tests/`](tests/), one file per script. The last five
  fixes were written test-first: I saw each test fail on the old code, then pass after the fix
  ([PR #1](https://github.com/rayhanenouri/SpontaneousAgent/pull/1)).
- **CI** on every push and pull request: ruff and pytest on Python 3.11, 3.12 and 3.13, plus gitleaks on the
  full git history. Pre-commit runs the same checks locally.

## What I learned

- **The risk is in the actions, not the words.** A good draft is mostly about good context. Most of the
  work went into deciding who gets an email, and when.
- **Check your own safety claims.** Reviewing the whole flow, I found five checks weaker than this README
  used to say. One recipient check only tested whether the address appeared *somewhere* in the To line. Each
  is now fixed and tested.
- **Approve the real thing.** Reviewing the email in Gmail shows what a text preview hides: the attachment,
  the signature, how a link renders.

**Next:** once I have enough replies, measure what works (subject, angle, country, company size, recruiter
role), carefully, since the samples will be small. Then base `/resultats` on that data rather than on
impressions.

## Setup

Requires Python 3.11+, Claude Code, a Google account and an Apollo account.

1. **Install:** clone the repo, create a virtual environment, then
   `pip install -r requirements-dev.txt && pre-commit install`.
2. **Gmail:** create a *Desktop app* OAuth client in Google Cloud with the Gmail API enabled, save it as
   `credentials.json`, then run `python scripts/gmail_auth.py`.
3. **Settings:** `cp .env.example .env`, then set `SENDER_EMAIL` and `CV_FILENAME`.
4. **Private files:** copy each file from `templates/` to its place (`prompts/`, `memory/`, `data/`,
   `seeds.md`), add your CV to `CV/fr/` and `CV/en/`, and edit them. All of it is git-ignored.
5. **Run:** add the Apollo MCP server to Claude Code, start `claude` in the folder, and use `/sourcing`, then
   `/candidature`.

## Limitations

- Refusal detection is keyword-based (French, English, German). The skills require reading every reply, but
  an unusual phrasing can be missed.
- Gmail is the only history source. Emails sent from another mailbox are invisible.
- The scripts trust local files that the agent may edit. It's a single-user tool, not a shared service.
- One site's refusal doesn't block a whole group. Group domains are left out on purpose.
- Draft quality isn't unit-tested. It's judged by my review and by the replies.
- The prompts and skills are in French, the language I built and use it in.

## License

[MIT](LICENSE)
