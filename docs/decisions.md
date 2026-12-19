# Design decisions

Short records of the choices that are not obvious from the code, with the alternatives considered.

## 1. Gmail drafts, not direct sending

**Decision.** `send.py` creates a Gmail **draft**; a separate script, `send_draft.py`, sends that draft with
`users.drafts.send`, after a second explicit approval (`ACCEPTED`).

**Why.**
- The human reviews the *real* email (rendered HTML, attachment, Gmail signature, clickable demo link) in
  the client the recruiter's reply will land in, not a Markdown preview.
- The human can fix a word directly in Gmail. Sending the draft by id guarantees that what was approved
  is exactly what leaves: nothing is regenerated between review and send.
- Email-tracking extensions (Mailsuite) attach to drafts natively, so opens and clicks are measured without
  custom code.
- Two gates (`BROUILLON`, `ACCEPTED`) mean one mistaken keystroke cannot send an email.

**Rejected.** Sending from the script after a terminal "yes": the human would approve text, not the email.

## 2. Checking Gmail history case by case, before every draft

**Decision.** Before writing anything for a person, `check_history.py` queries Gmail for every email sent
to them and every message received from them **or from any domain of their company**, and the agent reads
the replies.

**Why.**
- `data/suivi.csv` can be wrong: emails sent before the system existed, from the Gmail UI, or a refusal
  that arrived yesterday. Gmail is the source of truth; the CSV is a cache.
- A refusal often comes from someone else (HR mailbox, another recruiter) at a group domain. Searching all
  domains (`Domaines :` in `recruiter.md`) catches it.
- Refusal detection is keyword-based, so it is a **signal**, not a verdict: the skill requires reading the
  text and checking that a reply from the domain concerns the same site. Webmail domains are never searched
  (`from:@gmail.com` would match everyone).
- The same history decides between a first email, a relance (and its number and date), a stop, or a
  question to the human, which keeps that logic in one place.

**Cost.** A few read-only API calls per person, which is negligible at tens of emails per day.

## 3. Opus for the `redacteur` subagent

**Decision.** The subagent that researches the company and writes the email runs on Opus
(`model: opus` in `.claude/agents/redacteur.md`); orchestration runs in the main session.

**Why.**
- Output quality is the whole point: one email per recruiter, and a generic one burns the contact. The
  task is research-heavy (recent projects, current internship offers, which team fits the CV) and
  judgment-heavy (tone, length, whether to mention a visa, which demo proves the proposed topic).
- Volume is low (tens of emails a day), so the larger model's cost is small next to the value of a reply.
- Running in a subagent gives it a clean context: it reads only the prompts, the learned rules, the
  accepted emails, the CV and the folder, not the whole orchestration transcript.
- `meta.md` forces it to justify each choice, which makes the human review fast and the rules learnable.

## 4. Memory rules always carry their "why"

**Decision.** Every human correction that applies beyond the current email is written to
`memory/regles_apprises.md` as a rule **plus its reason**, in the human's words. Validated emails are kept in
`memory/emails_acceptes/`. Learned rules override the base prompts.

**Why.**
- A rule without a reason is applied mechanically and fails on the next new situation. With the reason, the
  agent applies the *principle* (e.g. "mention the visa only if it is a likely objection here", because a
  useless sentence creates an objection that did not exist).
- Precedence is explicit (learned rules > examples > base prompt), so recent corrections win conflicts.
- Rules are only added after the human validates them (`/resultats` proposes; the human decides), which
  keeps memory from drifting.

## 5. Locks in code, not only in prompts

**Decision.** Every rule whose violation cannot be undone (contacting someone who refused, double emails,
early follow-ups, invented links) is enforced by the scripts and covered by tests, in addition to being
stated in the skills.

**Why.** Prompts are instructions; models can misread them, and contexts get summarized. A refusal from
the script is deterministic, explained, and the skills forbid working around it. Claude Code permission
rules add a third layer: sending scripts are `ask`, and risky Apollo tools are `deny`.

## 6. Personal data never enters the repository

**Decision.** CVs, prompts, memory, recruiters, tracking data and credentials are git-ignored (anchored
paths), the scripts read personal values from `.env`, `templates/` holds anonymized examples, and gitleaks
runs in pre-commit and in CI.
