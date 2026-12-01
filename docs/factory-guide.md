# Software Factory — usage guide

> How to use the factory day to day: each command, what you give it, what you get back, and what to look for.
> Written for people and for AI agents (§8 is the short version for agents).
> **Install:** [`../workflow/INSTALL.md`](../workflow/INSTALL.md). **One-page map:** [`workflow-overview.md`](workflow-overview.md).
> **Why it's built this way:** [the main README](../README.md). **Files:** [`../workflow/`](../workflow/).
>
> Status: the CLI implements what the commands use; [`workflow/CLI-NOTES.md`](../workflow/CLI-NOTES.md) records
> how each requested change was done. `/factory-pr`, `/factory-status` and `/factory-retro` haven't been through
> the latest refinement round yet.

---

## 1. The building blocks

```mermaid
flowchart LR
    REQ["Your request<br/>+ issues, PRDs, screenshots"] --> PLAN["/factory-plan"]
    PLAN --> BRIEF{{"Plan brief<br/>🟢 / 🟡 / 🔴"}}
    BRIEF -- "/factory-approve (you)" --> RUN["/factory-run<br/>(as many sessions as needed)"]
    BRIEF -- "/factory-adjust (you)" --> PLAN
    RUN -- "blocked: question for you" --> UNB["you answer<br/>/factory-answer"] --> RUN
    RUN --> DONE["done: commits + summary"]
    DONE -.optional.-> PR["/factory-pr"]
    STATUS["/factory-status"] -.anytime.- RUN
    RETRO["/factory-retro<br/>(now and then)"] -.reads.- DONE
```

| Block | You use it to | Who runs it |
|---|---|---|
| `/factory-plan` | turn a request and any materials (issues, PRD/SDD, screenshots) into a right-sized, reviewed plan with a one-screen brief | you, in Claude Code |
| `/factory-approve` / `/factory-adjust` | start implementation (or the next milestone), or send the plan back | **you, typed in the same chat**; a hook records it, and the agent can't |
| `/factory-run` | implement the plan phase by phase as small commits; resume after any break | you, in Claude Code |
| `/factory-answer` | answer a question the agent stopped on | **you, typed in the same chat** |
| `/factory-status` | see where a task stands and what's next | you or the agent |
| `/factory-pr` | optional: package the commits into one or several PRs | you, in Claude Code |
| `/factory-retro` | look back at past tasks and get concrete improvement proposals | you, now and then |
| `factory` CLI | the state machine: checks every step, records the audit trail | the agent (you only for `rename` / `discard`) |
| `factory-claude-reviewer`, `factory-codex-reviewer` | independent reviews of plans and code | spawned by `/factory-plan` and `/factory-run` |

Every block can be used on its own. You can plan with the factory and implement by hand, or run only
`/factory-retro` over normal sessions.

**Three things the factory never does:** it doesn't touch git branches (it works on whatever is checked
out), it never pushes or merges, and it never approves its own plans.

---

## 2. Setup

Full steps, checks and uninstall: [`workflow/INSTALL.md`](../workflow/INSTALL.md). In short:

- **Once per machine:** the `factory` CLI on `PATH`; the commands, the two reviewer agents, templates and
  hooks copied into `~/.claude/`; the hooks merged into `~/.claude/settings.json`. Needs Python 3, git, jq,
  gitleaks. Recommended: semgrep, osv-scanner. Optional: the Codex CLI (second reviewer) and `gh` (GitHub issues, PRs).
- **Once per project:** `tmp/` in `.gitignore`, an `AGENTS.md`, your rules in `ai-rules/*.md`, and
  optionally `.factory/config.json` (test and lint commands) and `.factory/invariants/` (tests the agent can't read).

---

## 3. Three typical journeys

| | Small, detailed fix | Feature from a short request + an issue | Big redesign from two lines + screenshots |
|---|---|---|---|
| You type | `/factory-plan TASK-41 "loss in the header shows 3 decimals; show 2, round half-even"` | `/factory-plan "add a max daily loss check" https://github.com/acme/risk/issues/412` | `/factory-plan "redesign the trader dashboard, it's confusing" ~/Desktop/dash-1.png ~/Desktop/dash-2.png` |
| Task ID | TASK-41 (yours) | `gh-412` (from the issue) | `trader-dashboard-redesign` (made up, and it tells you) |
| Intake | detailed → **no questions** | partial → **1 round**, 3 questions with defaults | vague → **framing round** + 3 scope options, then a detail round |
| Plan | **S**: 1 phase, 4-step checklist, 1 review round (Claude + Codex) | **M**: 4 phases, 2 review rounds | **L**: 18 phases in 4 milestones, 2 review rounds |
| Brief | 🟢 Start now | 🟡 check A-2 and R-STY-3 | 🟡 check scope choice, 3 UI assumptions |
| Run | 1 session, 2 commits | 3 sessions (one resumed after a kill), 9 commits, 1 block | ~12 sessions over several days, pauses at each milestone for you to try the app |

---

## 4. Commands

### 4.1 `/factory-plan [TASK_ID] <request> [issue URLs…] [files…]`

**What it does.** It reads your request and every material you pass, checks how complete they are,
asks only what's missing, writes a plan sized to the change, has it reviewed by two independent reviewers,
and stops with a brief. It never writes product code.

**Inputs**
| Input | Required | Notes |
|---|---|---|
| `TASK_ID` | no | If the first word looks like an ID (`TASK-42`, `JIRA-123`, `loss-limit`) it's used. Otherwise the agent takes the issue key (`PROJ-123`, `gh-412`) or makes a short slug from the request, and tells you. |
| Request text | yes, unless a material carries it | anything from two lines to a full spec |
| Issue URLs | no | GitHub via `gh`; Jira via a Jira tool/MCP if the session has one, else the agent asks you to paste it |
| Files | no | PRD, SDD, spec, notes: read in full |
| Screenshots, designs, Figma links | no | looked at one by one: screens, states, texts, data shown |

**Sample inputs**
```text
/factory-plan TASK-41 "Loss in the header shows 3 decimals; show 2, round half-even, same in the CSV export"
/factory-plan "Add a max daily loss check" https://github.com/acme/risk/issues/412
/factory-plan PRD-7 docs/specs/limits-v2.md docs/specs/limits-sdd.md        # a PRD + SDD as the input
/factory-plan "the rejection dialog should look like this" ~/Desktop/reject.png
```

**If the task ID already exists,** it doesn't plan. It shows the existing task (state, verdict, headline,
confidence, last update) and asks what you want, depending on the state:

| Existing task is… | You can |
|---|---|
| interrupted while planning | continue planning where it stopped |
| waiting for approval | approve it, tweak it (`/factory-adjust`), or use a different ID |
| approved, nothing built yet | tweak it (clears the approval), or use a different ID |
| implementing or done | start a follow-up task that references it, or use a different ID |

A typo? Choose "different ID". Want the old ID back for something else? `factory rename <OLD> <NEW>` or
`factory discard <ID>` (moves it to the archive). Both are yours to run; the agent never deletes a task.

**Materials.** Every issue, file or screenshot becomes `MAT-1, MAT-2…`, copied to `tmp/<ID>/inputs/`
so the plan's basis is kept even if the issue changes later. Each is graded:
- **detailed:** can be built from as is. A detailed PRD can mean no questions at all.
- **partial:** gaps are listed.
- **insufficient:** intent only.

Conflicts between materials, the request and the code become questions. Every requirement in a
material becomes a tracked input point, so the brief can say what was used and what wasn't.

**What you'll be asked (partial / vague only).** All questions come in one block, each with options and a
recommended default. Nothing a material already answers is asked again.
```text
Q-1  The issue says "warn", the PRD says "reject" when the limit is hit. Which one?
     ● Reject the order (recommended, PRD §3)   ○ Warn only   ○ Warn, then reject at 110 %
Q-2  Should closing or reducing a position also be blocked?
     ● No, never block closes (recommended)   ○ Yes, block everything
Q-3  You mentioned "a report"; in scope now?
     ○ Yes   ● No, separate task (recommended)
```
- Each answer that settles a choice is written to `decisions.md` as an **agreed decision** (`D-A1`, `D-A2`…).
  These are sticky: reviewers can't overturn them silently, and `/factory-run` must follow them.
- Answering "use your defaults" is fine. Defaults are recorded as **assumptions** (`A-n`) and shown in the
  brief, not as decisions.
- At most 3 rounds. Anything still unknown that blocks behaviour becomes a blocking question (🔴).

**Reviews.** S plans get 1 round, M and L plans get 2. Each round:
1. `factory-claude-reviewer` and `factory-codex-reviewer` review the plan **in parallel**, without seeing
   each other's output. They check the plan against the code, the materials and your rules.
2. The planning agent checks every finding against the code. It marks each one **Accept / Scope-down / Reject**
   with a reason, merges them into `combined_review_round<N>.md`, applies the accepted ones, and logs them in §11.
3. Round 2: Codex continues its round-1 session, so it checks its own findings; Claude starts fresh with
   the round-1 decisions.

A finding that contradicts an agreed decision is not applied; it's listed in the brief as "worth a look".
If Codex isn't installed, a second Claude reviewer with an adversarial prompt takes its place, and the brief
says "Codex unavailable".

**What you get: the Plan brief** (printed, at the top of `tmp/<TASK_ID>/plan.md`, and in `results/NNN-plan.json`)
```text
gh-412 — Max daily loss check                        🟡 CHECK FIRST (read §3 A-2, §5 R-STY-3)
What you'll get   Orders that open or increase a position are rejected once today's loss reaches the limit.
Size              M · 4 phases · ~3 sessions · touches orders/, risk/
Confidence        behaviour high · data medium (A-2) · estimate medium
Materials         MAT-1 issue #412 · partial · used   MAT-2 limits PRD · detailed · used
You must look at  1. A-2 unrealised loss uses last mid price → changes when rejection kicks in (§3)
                  2. R-STY-3 deviation proposed: error codes as enum, not strings (§5)
Agreed            D-A1 reject (Q-1) · D-A2 never block closes (Q-2)
Assumptions       A-1 limit stored per trader in existing limits table · A-2 mid price for unrealised
Not used          IN-4 "report" → out of scope (your answer to Q-3)
Open questions    none blocking
Security & data   reads trader P&L; no new access paths; no secrets
Rules             follows R-ARCH-1, R-TEST-2 · conflicts none · deviation proposed R-STY-3
Reviews           2 rounds · Claude + Codex · 11 findings: 7 accepted, 2 scoped, 2 rejected (1 worth a look: X1-4)
Biggest risks     close-vs-open detection (I-1); rounding at the limit boundary
Next              /factory-approve gh-412 (you) — or /factory-adjust gh-412 <what to change>
```

**What to look for**
- **The verdict first.**
  - 🟢: you can approve without reading further.
  - 🟡: read only the sections listed under *You must look at*.
  - 🔴: answer the blocking question first; approval is refused until you do.
- **Assumptions** that change user-visible behaviour or data. These are guesses, not your words.
- **Materials:** a material marked `insufficient` that the plan still relies on, or a plan that departs from
  your PRD or screenshots, makes the brief at least 🟡.
- **Not used:** did it drop something you actually wanted?
- **Rules:** any proposed deviation from a strict rule needs your explicit OK.
- **Size vs your gut.** An S for something you know is big, or an L for a small tweak, means the intake
  misread the request. Tell it.
- **Rejected review findings worth a look**, because you may side with the reviewer.

**Then.** Type `/factory-approve gh-412`, or `/factory-adjust gh-412 <what to change>`. You can also just
reply in the session ("A-2 should use bid for longs, ask for shorts"); the agent asks you to confirm with
`/factory-adjust` so the change is recorded. It updates the plan, runs a quick review, and gives you a new
brief. Every adjustment is logged; plan churn is a quality signal for the retro.

**Outputs**
| Where | What |
|---|---|
| `tmp/<ID>/plan.md` | §0 brief · §1 materials + input points · §2 Definition of Ready + Q&A log · §3 behaviour · §4 invariants · §5 rules · §6 agreed decisions · §7 current state · §8 phases · §9 skills · §10 risks · §11 review dispositions |
| `tmp/<ID>/inputs/` | copies of all materials |
| `tmp/<ID>/decisions.md` | `D-A<n>` agreed decisions from your answers |
| `tmp/<ID>/reviews/plan/` | `claude_`, `codex_`, `combined_review_round<N>.md`; Codex prompts, logs, session id |
| `tmp/<ID>/results/NNN-plan.json` | the brief as data |
| `state.json`, `events.jsonl` | state ends at `awaiting_approval` |

---

### 4.2 `/factory-approve | /factory-adjust <TASK_ID>` (you only, typed in the chat)

```text
> /factory-approve gh-412
Recorded human approval of gh-412 (verdict 🟡 CHECK FIRST, plan sha 9f3c…). Next: /factory-run gh-412
```
- **Approval pins the plan hash.** If anyone edits `plan.md` afterwards, `/factory-run` refuses to start
  until you approve again.
- `/factory-adjust gh-412 <what to change>` sends the plan back. It works while the plan waits for approval,
  and also after approval if nothing has been built yet (the approval is then cleared).
- `/factory-approve TASK-50 M2` lets an L task continue into milestone M2 after you've tried the app;
  `/factory-approve TASK-50 all-milestones` approves them all up front.
- **Agents can't run these.** The UserPromptSubmit hook records them from your typed prompt, before the
  model sees it. The CLI refuses them from the agent's shell, and the guard hook denies them too. A 🔴 plan
  can't be approved: the prompt is blocked and you see why.
- Prefer a terminal? `! factory approve gh-412` inside Claude Code, or a separate terminal, works too.

---

### 4.3 `/factory-run <TASK_ID> [--max-phases N] [--plan <file>]`

**What it does.** The main agent implements the approved plan itself, **one phase at a time, each phase
finished before the next one starts**:

```
P01:  build → review 1 → fix → review 2 → fix → gates → done
P02:  (starts only now)  build → review 1 → fix → review 2 → fix → gates → done
…
S task (one phase): build → review 1 → fix → gates → done
```

- **Build:** tests first, then exactly the phase's change list, using the skills the plan names (§9) and the
  materials the phase cites (e.g. the screenshot the UI must match).
- **Each review round:** `factory-claude-reviewer` and `factory-codex-reviewer` in parallel, on exactly this
  phase's commits (`<phase start>..HEAD`), never on your uncommitted work. The agent checks the findings and
  writes `combined_review_round<N>.md`. It then fixes all **Critical** and **Should** items (quick **Nice**
  ones too), commit by commit.
- **After the last round:** a phase can't finish with an unfixed **Critical** item (fixed, rejected with a
  verified reason, or blocked to you). Unfixed **Should/Nice** items are allowed and listed as **open issues**.
- **Gates:** tests, lint, secrets, SAST, dependency scan, your rules' `check:` lines and hidden invariants.
  All must be green; the third red run blocks the phase (`gate-unfixable`).

**How long it runs.** Phase after phase until the task is **done**, a phase is **blocked**, an L task reaches
a **milestone**, or `--max-phases N` is reached. Context compaction or a killed session is fine: run it again
and it resumes from the last checkpoint.

**Your working tree and commits**
- It works on **whatever branch is checked out** and never creates, switches, pushes or merges.
- **Your own uncommitted changes may stay in the tree.** The agent commits only what it changed:
  - files only it touched are committed whole;
  - in files you had already changed, it stages **only its own hunks**;
  - if it can't tell your change from its own, it asks you or leaves the file out, and says so.
  - It never stashes, resets or `git add -A`s your work.
- Commits are small, one per coherent step: `gh-412 P02: limit check in order path`, with
  `Factory-Task / Factory-Phase / Factory-Session` trailers, made via `factory commit`. If the agent uses a
  plain `git commit`, that's not an error: the CLI records it for the phase at the next checkpoint.

**Sample inputs**
```text
/factory-run gh-412                         # continue wherever it is
/factory-run gh-412 --max-phases 1          # do one phase, then stop so I can look
/factory-approve TASK-50 all-milestones     # (you) L task: the run won't pause at milestones
/factory-run PRD-7 --plan docs/plan.md      # implement a plan written elsewhere (imported, then you approve)
```

**After a break.** In a new session the hook tells the agent about the task before you type anything:
```text
FACTORY: a task is in flight. gh-412 · P02 fixing · last checkpoint 14:22:
"applied C-1, C-2 | next: S-2 rounding in risk/loss.py"   → run /factory-run gh-412
```

**What you get when it stops** (printed, and in `results/NNN-run.json`)
```text
gh-412 · session P03-S1 · stopped: BLOCKED (business-rule)
Board     P01 ✔ done · P02 ✔ done · P03 ⏸ blocked · P04 ○ pending
This run  4 commits (d4e5f6a … 7a8b9c0) · decisions D-3 (R-STY-3 deviation, approved in plan)
Reviews   P02 r1: 2 critical, 3 should → fixed · r2: 1 should → fixed, 1 nice → open issue
Gates     P02 tests ✔ lint ✔ secrets ✔ sast ✔ deps ✔ rules ✔ hidden ✔ · your dirty files: config/dev.yaml
Open      P02 N-2 "extract limit lookup into a helper" (not worth it now)
Question  A closing order would be rejected when over the limit; this conflicts with I-1.
          ① Exempt closes and reductions (recommended)   ② Reject all orders
Next      /factory-answer gh-412 P03 exempt closes (you)   then /factory-run gh-412
```

**What to look for**
- **Stop reason.** `blocked` needs you. `milestone` means try the app now. `done` means read `summary.md`.
- **Blocks.** Was the stop justified? If you often answer "just do it", the stop conditions are too tight. The retro tracks this.
- **Decisions** (`decisions.md`): `D-n` entries are what the agent chose that the plan didn't say, including rule deviations.
- **Open issues:** the review findings it chose not to fix, with reasons.
- **At `done`:** `summary.md` lists deviations from the plan, open issues, readiness and the commit list. You're
  asked for two optional 1–5 ratings (plan, implementation); they feed the retro.

**Outputs**
| Where | What |
|---|---|
| git (current branch) | small commits with trailers; only the agent's changes |
| `tmp/<ID>/P0n-Sm/` | `implementation-notes.md` (incl. open issues), `claude_/codex_/combined_review_round{1,2}.md`, `gates.json`, `evidence/gate-*.log`, `checkpoint.md` |
| `tmp/<ID>/decisions.md` | `D-n` decisions added during the run |
| `tmp/<ID>/summary.md` | written at the end |
| `tmp/<ID>/results/NNN-run.json` | written at every stop |

---

### 4.4 `/factory-answer <TASK_ID> [P0n] <answer>` (you only, typed in the chat)

It records your answer word for word in `decisions.md` and the audit trail, and unblocks the phase. Then
run `/factory-run` again. If your answer changes the plan's scope or an invariant, the agent blocks again
with `plan-deviation` rather than editing the approved plan. Change the plan with `/factory-adjust`.

---

### 4.5 `/factory-status [TASK_ID]`

```text
gh-412 Max daily loss check · M · 🟡 approved by alice
P01 ✔ done     · S1    · 3 commits
P02 ✔ done     · S1,S2 · 4 commits · resumed once · 1 open issue
P03 ⏸ blocked  · S1    · business-rule: "exempt closes?"
P04 ○ pending
Next (you): /factory-answer gh-412 P03 <your answer> — exempt closes?
```
It is read only. It adds a Mermaid view of the run with `--mermaid`, and gives the same data as JSON with
`factory status --json`. Without a task ID it lists every task in the repo.

---

### 4.6 `/factory-pr <TASK_ID> [--single | --per-phase | --per-milestone]` (optional, not refined yet)

**What it does.** It collects the task's commits (with or without trailers, plus any of your own commits on
the same files), proposes how to split them, waits for your OK, then opens PRs with a full description.

```text
Proposed split for gh-412 (312 changed lines, 9 factory commits, 1 human commit):
  ● One PR: P01–P04 (312 lines)          ← recommended, under 400 lines
  ○ Per phase: 4 stacked PRs (41 / 84 / 140 / 47 lines)
Human commit 9f8e7d6 "tweak error message" touches orders/validate.py → included and marked as human.
Proceed?
```
**Open point:** splitting into several PRs needs several branches, which conflicts with "the factory doesn't
touch branches". This is decided when `/factory-pr` is refined. One PR from your current branch is unaffected.

**What to look for:** the split, any human commits, and the PR body's *Where to look hardest*. The PR is
labelled `agent-assisted`, you are the author of record, and the agent never approves or merges.

---

### 4.7 `/factory-retro [--since 30d] [--repo <path>]… [--tasks <glob>] [--transcripts <dir>] [--out <dir>]`

**What it does.** It reads past task folders, events, git history and the linked Claude Code transcripts,
then writes `tmp/retro/<date>/retro.md` and `retro.json`. It changes nothing.

```text
/factory-retro                                   # this repo, last 30 days
/factory-retro --since 90d --repo ~/work/order-risk --repo ~/work/health-mvp
```

**Sample output (excerpt)**
```text
6 tasks · S2 M3 L1 · ratings plan 4.2 / impl 3.5 · follow-up after finish in 2 of 6 tasks
gh-412: plan good (1 adjust); P02 needed 41 lines of your own fixes in validate.py two days later → impl miss
Pattern: 3 of 5 plans overturned a rounding assumption later
Proposal 1: factory-plan PHASE 1: always ask about rounding for money values (evidence: TASK-40/42/45)
Candidate rule: "Money uses Decimal, never float" → ai-rules/domain.md, check: semgrep rule
```

**What to look for:** proposals backed by more than one task, follow-up work after finish (the clearest sign
an implementation fell short), and rules that are deviated from all the time (rewrite or drop them).

---

## 5. What's recorded, and where

| Where | What | Why it matters |
|---|---|---|
| `tmp/<TASK_ID>/plan.md` | brief, materials, input points, Q&A log, assumptions, rules, phases, review dispositions | what was agreed, and why |
| `tmp/<TASK_ID>/inputs/` | copies of the issues, PRDs and screenshots the plan was based on | what the plan was built from |
| `tmp/<TASK_ID>/decisions.md` | `D-A*` agreed from your answers; `D-*` taken during implementation, incl. rule deviations and your block answers | every decision, in one place |
| `tmp/<TASK_ID>/reviews/plan/` | plan reviews per round | what the reviewers found and how it was handled |
| `tmp/<TASK_ID>/P0n-Sm/` | notes, code reviews, gate results, evidence, checkpoints per phase × session | what was checked and how |
| `tmp/<TASK_ID>/summary.md` | the end result, deviations, open issues | what you got |
| `tmp/<TASK_ID>/state.json` | current snapshot | where things stand |
| `tmp/<TASK_ID>/events.jsonl` | every step, human action, commit and linked session, hash-chained | the audit trail |
| `tmp/<TASK_ID>/results/*.json` | structured output of every command | what dashboards and the retro read |
| `~/.claude/projects/…/*.jsonl` | Claude Code transcripts (kept 365 days) | the full conversation, linked by session id |
| `~/.factory/` | task index across repos, sessions outside tasks, archives | the cross-repo view |

**Privacy:** hooks store metadata only. Prompt text stays in the transcript. Secrets are blocked from being
read, and the retro never copies sensitive text into its report.

---

## 6. Built for things on top (planned extensions)

The commands and CLI are deliberately **low-level building blocks** that work in a terminal. Everything they
print is also written as versioned JSON ([`workflow/data-contract.md`](../workflow/data-contract.md)), and the
JSON is the source for the terminal text. So other apps can be built on the same data without changing the blocks:

- **Dashboard:**
  - all tasks across repos;
  - a live phase board;
  - Plan brief cards with approve/adjust buttons (which call the CLI, so a human is still required);
  - blocked questions answered in the UI;
  - retro trends over time.
- **IDE panel:** the current task, next action and open question next to the code.
- **PR bot:** posts the brief, run summary and gate table on the PR, and links the archived trail.
- **Team analytics and compliance export:** archived events and results in a central store, queried instead
  of read folder by folder.
- **Notifications:** a block or milestone pings you in Slack.
- **An MCP server** around the same CLI, so agents call `factory_step`, `factory_block` and so on as typed
  tools. Human-only actions wouldn't exist as tools at all.

None of these are in the prototype. The prototype guarantees the data is there, stable and versioned.

---

## 7. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `/factory-plan` shows an existing task instead of planning | that task ID is taken | pick "different ID", or continue/tweak the existing task (§4.1) |
| `/factory-run` refuses to start | plan changed after approval, or not approved | `factory status`; re-approve |
| `start-phase` says another task is implementing here | one task implements per working tree | finish it, or set up a second working tree yourself (`git worktree add …`), move the task there with `factory move <ID> <path>`, and open a new session there |
| A phase never gets past gates in a dirty tree | your uncommitted changes counted as the agent's | until CLI-16 is in, commit or stash your own changes before running |
| Agent keeps asking to checkpoint before stopping | Stop hook: checkpoint older than 5 min | let it checkpoint; it's one command |
| Brief says "Codex unavailable" | Codex CLI missing or not logged in | `codex login`; the second Claude reviewer is used meanwhile |
| "FACTORY GUARD: access to a secrets file" | the agent tried to read `.env`, a key, kube config… | intended. If it's really needed, do it yourself |
| Resumed session redoes work | checkpoint vague or git disagreed | check `decisions.md` for a "discrepancy" entry; the retro counts these |
| Brief says 🟢 but things went wrong | over-confident verdict | rate the plan low at finish; the retro will flag it |

---

## 8. For AI agents using the factory

The short contract. The command files in `~/.claude/commands/factory-*.md` have the full steps.

- **The CLI owns state.** Change state only with `factory …`. Never edit `state.json`, `events.jsonl` or
  `results/`. If the CLI refuses, read its message and fix the cause, or `factory block`. Don't work around it.
- **Humans own the gates.** Never run or simulate approve, adjust, answer, rename or discard. End with the
  exact command the human should type.
- **Never invent business functionality.** Everything traces to the request, a material, the code, a rule
  or a recorded answer; anything else is an assumption shown in the brief.
- **Agreed decisions (`D-A*`) are sticky.** Reviews don't overturn them; only the human does.
- **Branches aren't yours.** Work on the checked-out branch. Never create or switch branches, push, merge or approve PRs.
- **Commit only your own changes.** Stage paths or your own hunks explicitly, never `git add -A`, never
  stash or reset the user's work. Prefer `factory commit`.
- **Checkpoint at every boundary** (`factory checkpoint <ID> "<did> | next: <exact next action>"`) and write
  down every choice the plan didn't make (`factory decide`).
- **Stop when a stop condition hits** (business rule, strict rule, security, ambiguity, plan deviation,
  gates red three times): `factory block`, give options and a recommendation, and wait.
- **Read the results, not the terminal**, if you are a tool built on top: `factory status --json`,
  `results/*.json`, `~/.factory/index.jsonl` ([`data-contract.md`](../workflow/data-contract.md)).
