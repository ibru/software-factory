# Factory workflow — full-cycle overview

> A one-page map of the commands as they stand now (files in [`workflow/`](../workflow/)): the order, the inputs and outputs, how the commands connect, and which can be used on their own. Per-command details are in [`factory-guide.md`](factory-guide.md); installation in [`workflow/INSTALL.md`](../workflow/INSTALL.md).

## 1. The full cycle

```mermaid
flowchart TD
    R["Request + materials<br/>(text, issue URLs, PRD/SDD, screenshots)"] --> P["/factory-plan [TASK]"]
    P -- "questions (0–3 rounds)" --> U1(("👤 answers"))
    U1 --> P
    P --> B{{"Plan brief<br/>🟢 / 🟡 / 🔴"}}
    B -- "change something" --> ADJ["👤 /factory-adjust"] --> P
    B -- "👤 /factory-approve" --> RUN["/factory-run TASK"]
    RUN -- "session ends / dies" --> RUN
    RUN -- "blocked" --> UB["👤 /factory-answer"] --> RUN
    RUN -- "L: milestone pause" --> MS(("👤 tries the app")) --> RUN
    RUN -- "all phases done" --> D["done:<br/>commits + summary.md<br/>+ 1–5 ratings"]
    D -. optional .-> PR["/factory-pr TASK"]
    D -. or .-> SELF["👤 push / merge yourself"]
    PR --> AR["factory archive"]
    ST["/factory-status"] -. any time .- RUN
    RE["/factory-retro"] -. now and then, over many tasks .- AR
    H["Global hooks<br/>(every session)"] -. "link session, resume pointer,<br/>checkpoint, guard, log" .- RUN
```

## 2. Step by step

| # | Step | Who / where | Input | Output (terminal + files) | Leads to |
|---|---|---|---|---|---|
| 1 | `/factory-plan [TASK-42] "<request>" [issue URLs] [files]` | you, Claude Code | request text (two lines to a full spec), GitHub/Jira issues, PRD/SDD files, screenshots; reads `AGENTS.md`, `ai-rules/` and the code. Task ID optional (made up if missing); an existing ID is shown, not re-planned | clarifying questions (only if needed), 1–2 review rounds by Claude + Codex, then the **Plan brief**. Files: `tmp/TASK-42/plan.md`, `inputs/`, `decisions.md` (`D-A*`), `reviews/plan/*`, `results/NNN-plan.json`. State → `awaiting_approval` | 2 |
| 2 | `/factory-approve TASK-42` or `/factory-adjust TASK-42 <what>` | **you, in the same chat** (recorded by the hook; the agent can't) | the brief's verdict (🔴 can't be approved) | approver + plan hash recorded. State → `approved` (or back to planning) | 3 (or 1) |
| 3 | `/factory-run TASK-42` | you, Claude Code; repeat as often as needed | the approved plan, materials, decisions; resumes from `state.json` + last checkpoint. Works on the checked-out branch; your uncommitted changes may stay | per phase, finished before the next: build → review 1 → fix → review 2 → fix → gates (S: one review). Small commits of the agent's own changes only, with `Factory-*` trailers; checkpoints; decisions; open issues. On each stop a **run report** (`results/NNN-run.json`): `done`, `blocked`, `milestone`, `max_phases` or `error` | 3 again, 4, or 5 |
| 4 | `/factory-answer TASK-42 P03 <answer>` | **you, in the same chat** | the question from the run report | answer recorded; phase continues | 3 |
| 5 | (end of the last run) | automatic | all phases green | `summary.md`, `finish_sha`, optional ratings. State → `done` | 6 or nothing |
| 6 | `/factory-pr TASK-42` *(optional)* | you, Claude Code | the task's commits (+ your own commits on the same files) | proposed split → you confirm → PR(s) with full body, `results/NNN-pr.json`, archive | — |
| — | `/factory-status [TASK]` | anyone, any time | `state.json` | board, next action, what's waiting on you. Read only; `--json` for other apps | — |
| — | `/factory-retro` | you, now and then | task folders, events, git, Claude Code transcripts, sessions outside tasks | `tmp/retro/<date>/retro.md` + `retro.json`: per-task stories, patterns, ranked proposals, candidate rules. Changes nothing | edits *you* choose to make |

## 3. How the commands connect

Commands never call each other. They connect through four things:

1. **The task folder `tmp/<TASK_ID>/`**, the single shared memory. Each command reads what the previous one wrote (plan → run → pr → retro).
2. **`state.json`, owned by the `factory` CLI.** Each command checks the state before acting and refuses if it's wrong. For example, `/factory-run` refuses an unapproved plan, or one edited after approval. This is what enforces the order.
3. **`next_action` in every result.** Each output ends with the exact next command and who runs it (agent or human). The terminal shows it; a dashboard can turn it into a button.
4. **Global hooks.** They tie each Claude Code session to the active task, tell a fresh session where to resume, force a checkpoint before a turn ends, block secrets and human-only commands, and log metadata for the retro.

The human steps (`/factory-approve`, `/factory-adjust`, `/factory-answer`) are typed in the same chat. The UserPromptSubmit hook records them from the user's own prompt, which the agent can't produce. They are the only way past the gates, and no second terminal is needed.

## 4. Using commands on their own

| Use | How | Tested |
|---|---|---|
| **Plan only**, implement by hand or with plain `/implement-plan` | `/factory-plan`, stop at the brief | ✅ |
| **Review an existing plan** (PRD, earlier session) | `factory import TASK file.md` → review rounds → brief → `/factory-approve` | ✅ test 04 |
| **Implement a ready-made plan** | `/factory-run TASK --plan file.md` → `factory import --skip-review` (🟡 "not reviewed") → `/factory-approve` → `/factory-run` | ✅ test 03 |
| **Run in small portions** | `/factory-run TASK --max-phases 1` | — |
| **PR only, for work done earlier or by hand** | `/factory-pr TASK --range main..HEAD` → `factory adopt` → PR | ✅ test 05 |
| **Come back to an old task** | tasks stay in `tmp/` (and the archive): `/factory-status`, `/factory-pr`, `/factory-retro` work on them any time | ✅ |
| **Skip `/factory-pr`** | push yourself; the trailers and the recorded commit events still let the retro follow the commits | ✅ |
| **Parallel tasks** | plan any number in one tree. To implement two at once, set up a second working tree yourself (`git worktree add …`, on a branch you choose), move the task there (`factory move`, CLI-22) and open a second Claude Code session in it. Each session is bound to its own task | ✅ test 06 |

Two sessions implementing in the **same** working tree are refused, because they would share the git index and could commit each other's files. `--force-shared-tree` exists, is logged, and isn't recommended.

## 5. Typical order in practice

- **Small fix:** `/factory-plan` (no questions, 🟢) → `/factory-approve` → `/factory-run` (one session) → push yourself or `/factory-pr`.
- **Feature:** `/factory-plan` (1 question round, 🟡: read 2 sections) → `/factory-approve` → `/factory-run` ×2–3 (one resume, one `/factory-answer`) → `/factory-pr` (one PR).
- **Big redesign:** `/factory-plan` with screenshots (framing + scope choice + detail round, L with milestones) → `approve` → `/factory-run` over days, pausing at each milestone → `/factory-pr`.
- **Monthly:** `/factory-retro --since 30d` → pick 1–2 proposals → change a command, template or rule.
