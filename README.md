# Software Factory

**An open, file-based workflow for building software with AI agents, with a human in control.**
It takes a task of any size, from two vague lines to a detailed spec, through a right-sized plan, independent
reviews by different models, and small reviewed commits, across as many agent sessions as it needs.

[![Watch the 3-minute overview of the Software Factory](media/software-factory-promo-poster.png)](media/software-factory-promo.mp4)

▶ **[Watch the 3-minute overview](media/software-factory-promo.mp4)** (MP4, 3:26, with narration) ·
📊 **[See the dashboard](media/dashboard-preview.md)**: plan quality, gate results, rework and token cost per task

> ⚠️ **Alpha.** The full workflow is here: slash commands, reviewer agents, the protocol CLI, hooks,
> templates and docs. It is **not fully tested yet**. The CLI has an end-to-end test suite on a synthetic repo,
> but the commands haven't been run through many real projects yet ([`workflow/CLI-NOTES.md`](workflow/CLI-NOTES.md)
> records the latest CLI changes). Expect rough edges and breaking changes. Feedback and issues are very welcome.

## What's in this repository

| Path | What |
|---|---|
| [`README.md`](README.md) | This page: what the factory is, why it's designed this way, and how to roll it out (below) |
| [`workflow/`](workflow/) | The factory itself: everything you install |
| ├ [`workflow/INSTALL.md`](workflow/INSTALL.md) | **Installation guide**, for people and for AI agents doing the install |
| ├ `workflow/commands/` | Claude Code slash commands: `/factory-plan`, `/factory-run`, `/factory-status`, `/factory-pr`, `/factory-retro`, the human gates `/factory-approve`, `/factory-adjust`, `/factory-answer`, and the human steps `/factory-rename`, `/factory-discard` |
| ├ `workflow/agents/` | Reviewer agents: `factory-claude-reviewer`, `factory-codex-reviewer` |
| ├ `workflow/bin/factory` | The protocol CLI (Python 3 standard library + git, one file) |
| ├ `workflow/hooks/` | Global Claude Code hooks: session binding, resume pointer, checkpoints, guard |
| ├ `workflow/templates/` | Plan, checkpoint, PR body, retro report, per-repo config, project-rule format |
| ├ `workflow/factory.workflow.yaml` | The protocol in readable form: states, guards, stop conditions, gates |
| ├ `workflow/data-contract.md` | The JSON other tools can read (state, events, results) |
| └ `workflow/tests/` | End-to-end tests of the CLI on a synthetic repo |
| [`dashboard/`](dashboard/) | Local read-only dashboard over a project's factory history, including token cost: `python3 dashboard/serve.py` ([preview](media/dashboard-preview.md)) |
| [`docs/factory-guide.md`](docs/factory-guide.md) | **Usage guide:** every command, sample inputs and outputs, what to look for, troubleshooting, rules for agents |
| [`docs/workflow-overview.md`](docs/workflow-overview.md) | One-page map of the full cycle |
| [`media/`](media/) | The 3-minute promo video and the [dashboard preview](media/dashboard-preview.md) |

## Quick start

1. **Install:** follow [`workflow/INSTALL.md`](workflow/INSTALL.md). You need Claude Code, Python 3, git, jq and
   gitleaks; the Codex CLI is optional (it's the second reviewer).
2. **In a project:** add `tmp/` to `.gitignore`, write an `AGENTS.md`, and optionally your rules in `ai-rules/`.
3. **In Claude Code:**
   ```text
   /factory-plan "add a max daily loss check" https://github.com/acme/risk/issues/412
   /factory-approve gh-412          # you, after reading the brief
   /factory-run gh-412
   ```
   Everything else: [`docs/factory-guide.md`](docs/factory-guide.md).

## See how your sessions went

Every command leaves structured, hash-chained records. The local dashboard reads them: what is waiting on you,
how often plans were approved as written, gates green on the first try, why the agent stopped to ask, rework
after finish, and the Claude cost per task.

![Factory dashboard on the synthetic demo project](docs/images/dashboard-demo.png)

<sub>Synthetic demo data from [`dashboard/make_demo.py`](dashboard/make_demo.py). Try it yourself: [`dashboard/README.md`](dashboard/README.md).</sub>

---

# The design

> **In one sentence:** a shared, versioned set of agent workflows that takes a task of any size, from two vague lines to a detailed spec, through a right-sized plan, independent reviews and small reviewed commits, across as many sessions as it needs. A human stays in control at every decision point and remains accountable for the result.

---

## 1. Definition

### What it is

A software factory is a **set of building blocks that orchestrates AI agents with different roles** (planner, implementer, reviewers) to help people build the software they need, in the way they want to work. It has three parts:

| Part | What it does | Why it is separate |
|---|---|---|
| **Workflows** (slash commands) | Carry the *judgement*: how to clarify a request, plan, implement, review, package and look back | They are prompts the agent follows and teams can adapt |
| **The protocol engine** (a small CLI) | Holds the *rules of the road*: which step may come next, what must exist before a step counts as done, who may approve. It writes the task's state and its history | Deterministic and testable, whatever the model does |
| **Hooks** in the agent tool | Act as the *safety net and recorder*: tell a new session where to resume, force checkpoints, block secrets and production access, record human decisions | They run outside the model's control |

It has to go deep enough for a senior engineer changing a small, critical part of a production system, such as a trading platform. Later, it also has to give enough guidance and guardrails that people outside engineering can safely build simple tools for their daily work.

**Several factories, one core.** Developers, team leads and business people need different workflows. They should all share one common layer: which data may be used, how work is traced and measured, and the security rules. The engineering workflow below is the first factory built on that core.

### Where it sits on the range

The design sits **in the middle, leaning towards "how agents talk to each other"**.

```mermaid
flowchart LR
    A["Protocol only<br/><i>how agents hand off,<br/>share context, report</i>"] --- B(("<b>This factory</b><br/>explicit protocol +<br/>human gates")) --- C["Fully automated<br/><i>tasks in,<br/>shipped changes out</i>"]
    style B fill:#0b7a3e,color:#fff,stroke:#0b7a3e
```

- **The core is a protocol.** A written workflow definition says which step comes next, what must exist before it counts as done, when an agent must ask another agent for review, and when it must stop and ask a human. The protocol engine enforces it. The flow is deterministic and every step leaves a trace.
- **On top of that sits a practical pipeline:** clarify → plan → review → approve → implement → verify → commit, with optional PRs. Humans start it, steer it and approve it at fixed points.
- **Workflows are files, not magic.** The definitions live in a shared repository as readable markdown and YAML. They can be shown as diagrams, so anyone can see what the agents will do and what they did.

### What it is deliberately not

- **Not a black box.** You don't drop in a vague task and get finished code back with no idea how the agent got there, what it decided or what to double-check.
- **Not the product owner.** It never invents business functionality. Everything in a plan traces back to what the user said, the code, a project rule, or an answer the user gave. Anything else is labelled as an assumption for the human to confirm.
- **Not an architecture police.** Teams keep their own architecture, patterns and testing style, written down as project rules. A team may decide to deviate from them; the deviation is recorded, not prevented. Security gates are the exception and cannot be bypassed (see §6).
- **Not a replacement for human accountability.** The human who starts the work owns the result.

---

## 2. Problems and people

### Problems it addresses, and how

| # | Problem (who has it) | Factory answer |
|---|---|---|
| 1 | Agents quietly break invariants that are hard to spot *(senior trading engineer)* | Plans name the invariants up front. Breaking one, or a strict project rule, stops the agent. Independent review rounds and invariant checks owned by humans, which the agent never sees, back this up |
| 2 | Large agent PRs that reviewers approve without reading *(early adopter, reviewers)* | Work is split into phases and small commits. PRs are optional and cut to a reviewable size, each with "what changed, how, why" and evidence |
| 3 | Tests written by the same agent that wrote the code *(early adopter)* | An independent testing strategy in the plan, separate reviewer agents, and human-owned invariant tests the implementing agent cannot read |
| 4 | Scattered personal setups that leave when people leave *(team lead)* | One shared, versioned set of workflows, plus project rules kept in each repository. Improvements come back through PRs instead of living in private prompts |
| 5 | "I can't tell if we're faster" *(team lead)* | Every task keeps a structured event history. From it the factory computes cycle time, rework, blocks, failed checks and follow-up fixes after "done" (see §6) |
| 6 | Long tasks lose context between sessions *(long-task engineer)* | **The multi-session harness:** the task folder, not the context window, is the memory. Any new session resumes exactly where the last one stopped (deep dive in §3) |
| 7 | Agents run on laptops with personal credentials, no record, no cost view *(platform engineer)* | No production credentials for agents; anonymised or synthetic data only; secrets and production access blocked. Every session is linked to its task, with token use. Sandboxed runners come later |
| 8 | Who is the author, who approves, was a secret leaked? *(security & compliance)* | The human who starts the work is the author. Approvals are recorded from the human's own input. A different human approves the merge. Secret and vulnerability scanning cannot be bypassed |
| 9 | Unregistered tools built on production data *(operations analyst)* | Mostly out of scope for the first phase. Only minimal rules now (see §7) |

### In what order

```mermaid
flowchart LR
    P1["<b>1. Shared workflow<br/>+ traceable sessions</b><br/>problems 4, 6"] --> P2["<b>2. Review &<br/>quality gates</b><br/>problems 1, 2, 3, 8"] --> P3["<b>3. Measurement,<br/>learning, safe runtime</b><br/>problems 5, 7"] --> P4["<b>4. Non-engineer<br/>path</b><br/>problem 9"]
```

1. **Shared workflow and traceable sessions first.** It is the foundation everything else builds on. It gives immediate value to people already using agents, and every later step (metrics, audit, gates) reads from the same records.
2. **Review and quality gates.** These make agent output trustworthy enough for the skeptics and pull the early adopters up to standard.
3. **Measurement, learning and a safe runtime:** metrics and retrospectives from the records, then sandboxed execution and team-level views.
4. **Non-engineers.** Only once the engineering path is proven and governed.

### What it leaves alone

- **Engineers who prefer to write code by hand.** The factory must earn its place through value, not mandates (see §8).
- **Business decisions.** What the product should do stays with people.
- **Non-engineer app building**, beyond minimal safety rules, until the engineering path works.

---

## 3. The design

### The flow of one change

The same skeleton works for a one-line fix and for a redesign of a whole app. What changes is how deep each step goes.

```mermaid
flowchart TD
    I["💡 Request<br/><i>two lines … full spec</i>"] --> K["<b>1. Intake</b><br/>how detailed is it? how big is it?<br/>project rules read"]
    K --> Q["<b>2. Clarify</b><br/>0–3 rounds of questions,<br/>only for real gaps"]
    Q --> P["<b>3. Plan, sized to the change</b><br/>S: one step list · M: phases ·<br/>L: phases in milestones"]
    P --> R["<b>4. Independent reviews</b><br/>1–2 rounds, different models"]
    R --> B{{"<b>Plan brief</b><br/>🟢 start · 🟡 check these · 🔴 answer first"}}
    B --> H1{{"👤 approve<br/>or adjust"}}
    H1 -- adjust --> P
    H1 -- approve --> IM["<b>5. Implement, phase by phase</b><br/>build → parallel reviews → fix → checks<br/>small commits · any number of sessions"]
    IM -. "business rule, strict rule,<br/>security, ambiguity" .-> ASK["👤 stop and ask"] -.-> IM
    IM -. "L: end of milestone" .-> MS["👤 try it, continue"] -.-> IM
    IM --> D["<b>6. Done</b><br/>summary · deviations · readiness"]
    D -. optional .-> PR["<b>7. Pull request(s)</b><br/>split to reviewable size"]
    PR --> H3{{"👤 reviewer ≠ author<br/>approves merge"}}
    H3 --> PROD["🚀 Production<br/>(existing CI/CD)"]
```

**1. Intake.** The factory first works out *how much it already knows* and *how big the change is*. It reads the request and any materials the user passes (issue links, PRDs, design docs, screenshots), grades how detailed each one is, splits them into the points the user made, and checks the essentials (goal, users, behaviour, edge cases, data, UI, constraints, what is out of scope, acceptance). Each is marked as given, inferred from the code, or missing. Feasibility, security implications and the domain knowledge base come in here.

**2. Clarify.** Questions scale with the gaps. A detailed spec gets none. A partial request gets one round about the missing pieces. A vague one gets a framing round with two or three scope options first. Every question comes with a recommended default. Defaults the user accepts become **assumptions**, which stay visible and are never quietly treated as facts.

**3. Plan.** The plan is sized to the change, not to the length of the request:
- **small:** one step list, done in one session;
- **medium:** a few phases;
- **large:** many phases grouped into milestones, each of which leaves the app working.

The plan says *what* will change, *where*, roughly *how*, and *which rules and invariants must hold*. Decisions agreed with the user are **sticky**: later steps and reviewers may not silently overturn them.

**4. Independent reviews.** One or two rounds by agents on different models (e.g. Claude and Codex). The planner checks each finding against the real code and accepts, scopes down or rejects it, with a reason.

**The Plan brief.** The planner's output starts with a one-screen summary, so the user can decide **without reading the whole plan**:
- a verdict: 🟢 *start now*, 🟡 *check these sections first*, 🔴 *answer these questions first*;
- what they'll get, size and confidence;
- the assumptions made, and anything from the request that was left out (with the reason);
- open questions, security and data notes, and conflicts with project rules;
- what the reviewers found.

The verdict follows fixed rules rather than the agent's mood, and a 🔴 plan cannot be approved.

**Human gate: approve.** Implementation is deliberately **not automatic**. There is one clear moment where a person has seen the brief and decides to build. Approval locks the plan: if it changes afterwards, it has to be approved again.

**5. Implement.** Phase by phase, each phase is built tests-first, reviewed in parallel by independent reviewers, fixed and checked by the quality gates. The result is **small commits**, tagged with the task and phase. When the agent hits something it must not decide alone (a business rule, a strict project rule, security-sensitive code, real ambiguity, a deviation from the plan, or a gate it cannot get green), it **stops and asks**. For large plans it also pauses at each milestone, so the human can try the result before it continues.

**6. Done.** A final summary covers what was done, deviations from the plan and why, rule exceptions, open review items and production readiness. The user can rate the plan and the implementation, and keep improving the result before anything is shared.

**7. Pull requests (optional).** Implementation never decides how work is shared. Afterwards, the factory can look at the commits and propose one PR or several (per phase or milestone), each explaining what changed, how and why, with evidence. People who prefer to push themselves simply skip this step.

**Static checks** run wherever they make sense for the codebase: tests, linters, secret scanning, static security analysis, dependency vulnerabilities, machine-checkable project rules, and invariant tests owned by humans.

### Project rules

Every repository keeps its own rules next to the code: an `AGENTS.md` overview and a folder of rule files. Each rule has an ID and a level:
- **Strict rules** can only be broken with a human's explicit OK, and the exception is recorded.
- **Default rules** may be deviated from, but the reason is written down.
- Rules a machine can verify carry the check that verifies them, and those checks become part of the quality gates.

The planner, the implementer and the reviewers all read the same rules. The plan lists which rules apply, and the summary lists every deviation.

### How the parts fit, and how agents talk

```mermaid
flowchart LR
    W[("Shared workflows<br/>+ project rules")] --> O["Agent session<br/><i>follows a workflow</i>"]
    O -- "plan / review / phase" --> SUB["Planner · reviewers<br/>(Claude, Codex…) · implementer"]
    SUB -- write --> T[("Task folder<br/>plan · reviews · decisions ·<br/>checkpoints · evidence")]
    T -- read --> O
    O -- "every step" --> E["Protocol engine<br/><i>allows or refuses</i>"]
    E -- writes --> S[("State + event history<br/>+ structured results")]
    U["👤 Human<br/>(same chat)"] -- "approve · adjust · answer" --> HK["Hook records it"] --> E
```

- **Agents don't chat freely.** They communicate **through files in the task folder**, following the transitions in the workflow, so every hand-off is a readable artifact.
- **Every step goes through the protocol engine.** It refuses steps that break the rules, such as building an unapproved plan, calling a phase done with red checks, or continuing past an unanswered question. It writes the state and an append-only history.
- **Human decisions happen in the same chat window.** The user simply types *approve*, *adjust* or *answer* for a task. A hook records it from the user's own input, which the agent cannot produce. Nobody needs a second tool, and the agent cannot approve its own work.

### Use any part on its own

The building blocks don't have to be used as a full pipeline:
- **plan only**, and implement by hand;
- **review a plan written elsewhere**, or **implement a ready-made plan** from an earlier session;
- **only package existing commits into PRs**, for work done by hand;
- **come back to an old task** at any time.

**Parallel work** follows git's own rules. The factory never creates or switches branches: it works on whatever is checked out. Many tasks can be planned side by side. Two tasks are implemented at the same time in separate working trees the user sets up, so their changes never mix, and each agent session stays bound to its own task.

### Reviewing other people's PRs

The factory does not stop at producing changes. Agents can review each other's work endlessly, but **humans are the ones who raise a solution to real quality**. So the factory also helps the *reviewer*: it breaks a PR into digestible pieces, explains intent and risk areas, links to the task's records, and leaves the decision to the reviewer's own experience. This is the next building block after the harness.

### Building blocks first, interfaces on top

The core is a set of **low-level building blocks** that work in the terminal. Each one also writes its results, progress and decisions as structured, versioned data, which is part of the audit trail too. That makes the factory ready for interfaces built on the same data, without changing the blocks. These are possible extensions, not the starting point:
- a dashboard across teams and repositories;
- an IDE panel;
- a PR bot;
- team analytics and compliance exports;
- notifications when a task needs a human;
- an MCP server that gives agents typed tools instead of shell commands.

---

### Deep dive: the multi-session harness

**Why this part.** It is both the most valuable and the riskiest piece. Long tasks are where agents add the most leverage, and also where they lose the thread, repeat work or drift from the plan. It is also the foundation for audit, metrics and learning.

**The idea.** The task folder, not the agent's context window, is the source of truth. Any new session starts by reading it and knows exactly where it is, whether it follows a crash, a full context window or the next morning. It lives where teams already keep agent work, in a `tmp/` folder of the working copy, and is archived when the task is shared.

```
tmp/<TASK_ID>/
├── plan.md                 # brief on top · spec · invariants · rules that apply · sticky decisions · phases
├── inputs/                 # copies of the issues, PRDs and screenshots the plan was built from
├── reviews/plan/           # independent plan reviews and their dispositions
├── state.json              # ← protocol engine only: where every phase stands, who approved what
├── events.jsonl            # ← protocol engine only: append-only, tamper-evident history of every step
├── results/                # ← structured output of every command (for dashboards and the retro)
├── decisions.md            # decisions taken along the way, incl. human answers and rule deviations
├── P02-S1/  P02-S2/        # one folder per phase × session: notes, reviews, check results, evidence,
│                           #   checkpoints ("did X | next: Y")
└── summary.md              # done, deviations, rule exceptions, open issues, readiness
```

```mermaid
sequenceDiagram
    participant H as 👤 Engineer
    participant S1 as Session 1
    participant F as Task folder + engine
    participant S2 as Session 2 (fresh)
    H->>S1: run TASK-42
    S1->>F: resume → phase P02, session P02-S1
    S1->>F: commit · checkpoint "limit check done | next: review"
    Note over S1: context runs out / terminal closed
    H->>S2: (new session)
    F-->>S2: hook: "TASK-42 · P02 · last checkpoint: … next: review"
    H->>S2: run TASK-42
    S2->>F: resume → P02-S2, verify checkpoint against git
    S2->>F: same loop · stop and ask if needed
    S2->>H: phase done · summary when all phases are done
```

**Rules that make it work:**

- **One phase = one reviewable unit.** Phases are sized to fit a session and end in one or more small commits.
- **Checkpoint after every step.** After each commit and before anything risky, the agent writes what it did and the exact next action. A session that dies loses minutes, not hours, and the agent cannot end a turn with a stale checkpoint.
- **The engine owns the state, and git is the truth.** On resume, the checkpoint is checked against the actual commits; if they disagree, git wins and the discrepancy is recorded.
- **Sticky decisions and a locked plan.** Agreed decisions are re-read at every session start, and the approved plan cannot change without new approval.
- **Verify, don't trust.** Reviewer findings are checked against the real code and accepted, scoped down or rejected with a reason. A phase counts as done only with green checks on the current code, not on the agent's say-so.
- **Explicit stop conditions.** Business-rule conflicts, strict-rule violations, security-sensitive changes, real ambiguity, deviations from the plan, and checks that stay red all stop the agent and ask the human.

**Risks and limits.** Plans can be wrong in ways reviewers don't catch, which is what the brief and the human gate are for. The engine can check that reviews and checks exist and are green, but not that a review was *good*. Local hooks are guard rails, not a security boundary: real boundaries are a sandbox, managed permissions, and the same checks enforced in CI.

---

## 4. The people using it, day to day

| | |
|---|---|
| **Where they start** | In the agent tool they already use, in one chat window, with a handful of commands: plan, run, status, and optionally PR and retro. Later on: IDE integrations, a dashboard or a PR bot on top of the same data. A developer, a team lead and an analyst will use different entry points onto the same core. |
| **How they steer** | Answering clarifying questions, reading the brief, approving or adjusting the plan, answering "stop and ask" questions, and trying the result at milestones, all in the same chat. |
| **How they review** | The Plan brief first, and the full plan only where the brief points. Then the per-phase review syntheses, the final summary, and PR descriptions with evidence. |
| **Why they trust it** | They can see everything: what the agents did, why, which checks passed, what reviewers flagged and what was assumed. Trust is earned over time. If gut feeling says "less trust", that is a signal the factory needs another iteration. |
| **When it goes wrong** | Gates should catch most problems before anything is shared. If something still slips through, the task's history and the linked agent sessions show what the agent saw, decided and skipped, so we can find the root cause and fix the workflow. |
| **How we know it works** | Usage is the first signal: people only keep using it if it helps them. On top of that come the ratings given at the end of each task, regular feedback rounds and the retrospective signals in §6. |

---

## 5. Delegate, review, own

| Delegate to agents | A human must review | A human must own |
|---|---|---|
| Drafting specs and plans from a stated intent | The Plan brief, and the plan where it points, before implementation starts | **What** gets built: business behaviour, scope, priorities |
| Exploring code, mapping impact | Any "stop and ask" decision (business rule, strict rule, security, deviation) | Architecture, project rules and invariants of critical systems (e.g. order handling) |
| Implementation of approved phases, as small commits | Milestone results on large plans, and the final summary | **Accountability for the change**, as its author |
| Writing tests and gathering evidence | Every PR, by someone other than the author | Merge approval and production release |
| Independent reviews and synthesis of findings | Changes to hard gates or shared workflows | Security exceptions and compliance sign-off |

**Why the line sits there:** agents are good at volume, consistency and tireless checking. They are not accountable, they don't know which business trade-offs are acceptable, and in a regulated environment someone must be able to answer "who decided this and why". Everything that requires judgement about *what* and *whether* stays human. Everything about *how*, once agreed, can be delegated, and is visible.

---

## 6. Quality, security and governance

**Hard gates (no bypass):**

- **Secret detection and vulnerability scanning** (static analysis and dependencies) block a phase from being done and block a PR. They are not warnings.
- **Approver ≠ author.** The human who started the agent work is the accountable author. A different human approves the merge. Agents can never approve, neither their plan nor a merge.

**Strong defaults (configurable per team):**

- Agents get no production credentials and work with anonymised or synthetic data. Access to secrets files and production targets is blocked. Sandboxed runners with scoped, short-lived credentials are a later milestone.
- Critical invariants are protected by tests that humans own and the implementing agent cannot see.
- Project rules that can be checked by a machine are part of the gates. The rest are checked by the reviewers.
- Small commits, and PRs cut to a reviewable size with explanation and evidence.

**Authorship, approval and audit.** Every task keeps:
- its plan with the brief, assumptions and answers to questions;
- the approval, recorded from the human's own input together with the exact plan it approved;
- decisions and rule exceptions;
- reviews and their dispositions;
- check results and evidence;
- the summary.

Every step is an entry in an append-only history that shows whether it was tampered with. Each agent session is linked to the task, so the full conversation can be inspected later. Together with Git history and the separate human approver, this gives compliance a traceable answer to *who asked for it, what was decided, who checked it and who approved it*. To be honest about the limits: the local records can be reconstructed but not proven untouched, so for regulated changes they are archived to central storage, and the gates run again in CI.

**Learning from every task (self-improvement).** A periodic retrospective, run manually for now, reads past tasks and the linked agent sessions. It reports where plans or implementations fell short, and proposes concrete changes to workflows, templates or rules. It never applies them itself: a human decides. The signals it reads:
- **Plan quality:** how many questions and adjustments were needed, how much the human edited the plan, and assumptions that later proved wrong.
- **Implementation quality:** corrections during the run, unnecessary stops, failed checks, and above all **follow-up work after "done"**, which is the clearest sign the job wasn't finished.
- **The harness itself:** resumes, lost context, time and cost per phase.
- **Explicit:** the users' own ratings.

**Measuring quality beyond "it looks right":**

- Review time per PR and PR size
- Follow-up fixes after "done"; defects, rollbacks and incidents traced back to tasks
- How often gates and reviewers catch real issues, and how many findings get rejected as noise
- How many tasks finish without human rescue, and how often agents correctly stop and ask
- Cycle time from approved plan to finished work, compared with the team's baseline
- Developer ratings, feedback and voluntary usage
- Whether people use it because it helps them, or only because they feel they have to

---

## 7. Apps built by non-engineers

**Mostly out of scope for the first phase.** The engineering path should be proven and governed before opening it to people who cannot judge the code. Until then, two minimal rules apply:

- **Register it.** Any internal tool that colleagues depend on is registered, so engineering knows it exists and who owns it.
- **No production data on laptops.** Only anonymised or synthetic samples, for a defined use case.

Later, the same flow (clarify → plan → review → brief) can be wrapped into a guided path. It would start from approved templates on internal hosting, and an engineering sponsor would approve the app before it touches real data. The factory's main job there is guidance strong enough that a non-engineer cannot make a critical mistake.

---

## 8. Adoption without a mandate

- **Built from small blocks.** Planning, implementation, PR packaging and review help are separate tools, each usable alone. A skeptical senior engineer can adopt *only* the planning step, or run one phase at a time and review in between, and judge for themselves whether it saves time.
- **The engineer stays in control.** Seniors write their own project rules, architecture patterns and testing style. The factory follows them, and records deviations instead of overriding them.
- **Shared standards, agreed together.** A small set of company-wide guidelines, agreed among the developers, applies everywhere. The factory promotes them by default, which brings the early adopters' habits up to standard without policing.
- **Open to contributions.** Anyone can improve the shared workflows through a PR, and the retrospective suggests where to improve. A good personal setup becomes team knowledge instead of leaving with the person.
- **Respect for the craft.** Some engineers will keep writing code by hand even if it is slower. They often bring qualities other than speed. Whether that fits is a company decision, not the factory's.

---

## 9. Rolling it out: the first 90 days

This is how to introduce the factory in an engineering organisation. The principle is **very short cycles from the first week**, not a long build before anyone uses it.

```mermaid
gantt
    dateFormat  X
    axisFormat  Day %s
    section Start
    Interviews + first workflows for the most common problems :0, 3
    Find enthusiastic early users                             :1, 4
    section Iterate with early users
    Early users work with the factory                         :4, 90
    Check-ins every couple of days → adjust the workflows     :4, 90
    section Widen
    Talk to more colleagues, teams, departments, use cases    :3, 90
    Cover more use cases and user groups step by step         :14, 90
    section Govern & measure
    Hard gates in CI (secrets, vulns, approver≠author)        :10, 40
    Retrospectives on recorded sessions                       :20, 90
```

- **Days 1–3: listen and build at once.** Interview developers, team leads and other roles. In parallel, build the first workflows for the most common problems, and find a few enthusiastic people willing to try them.
- **From day 4–5: real use.** The early users work with the factory on real tasks. Check in with them **every couple of days**: does the current shape fit their needs, and what should change? Each answer becomes the next small iteration.
- **Throughout: widen step by step.** Keep talking to more colleagues, departments and use cases. Cover more and more scenarios and user groups, and let the factory find a shape that fits all of them, not one person's workflow.
- **Compliance from day one:** identify the regulatory and audit requirements early, so every iteration stays within them.

**What to learn along the way:**
- **Motivation.** Are developers and other roles motivated to use it? Do they feel it improves their work, or that it is just an obligation from the company? Do they find it useful?
- **Hard data on plan and implementation quality.** Use the recorded task history and the linked agent sessions to see whether plans are good enough, and whether implementation finishes the job or people still redo a lot of it afterwards. The signals are adjustments, corrections, unnecessary stops and follow-up fixes after "done".
- **Adoption:** which blocks people adopt first, and which they skip.
- **The brief:** how often its verdict matches what actually happened.
- **Outcomes:** whether review time, follow-up fixes and defect rates move.
- **The harness:** how often agents need rescuing, and where sessions still lose the thread.
- **Gates:** which ones are valuable and which are just noise.

---

*Details of each command, its inputs and outputs: [usage guide](docs/factory-guide.md) · one-page map: [workflow overview](docs/workflow-overview.md) · install: [INSTALL.md](workflow/INSTALL.md) · the files: [`workflow/`](workflow/).*
