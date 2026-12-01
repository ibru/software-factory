---
description: Implement an approved factory plan phase by phase as small commits, resuming exactly where the last session stopped. (Evolves /implement-plan.)
argument-hint: <TASK_ID> [--max-phases N] [--plan <file>]
---

# /factory-run

Carry an **approved** plan forward, **one phase at a time, each phase finished before the next starts**:
build → review 1 → fix → review 2 → fix → gates (S, a single phase: one review round), committing as you go. **You (the main agent) write the code**; subagents only review. It never pushes and
never opens PRs; that is `/factory-pr`'s optional job later. It can be started any number of times. The
task folder `tmp/<TASK_ID>/`, not your context window, is the source of truth.

## Inputs
| Input | Required | How it's used |
|---|---|---|
| **TASK_ID** | yes | The task to continue. Must be `approved` or `implementing`. |
| `--max-phases N` | no | Stop after N phases finish in this run. Default: no limit. |
| `--plan <file>` | no | Only when the task doesn't exist: import an outside plan (see *Partial use*). |
| `plan.md` | yes | brief, §4 invariants, §5 rules that apply, §6 agreed decisions, §8 the current phase, §9 skills |
| `decisions.md` | yes | `D-A*` agreed at planning (sticky) and `D-*` from earlier sessions |
| `inputs/` (materials) | if any | The PRD, issue text and screenshots the plan cites as `MAT-n`. Open the ones the current phase cites, e.g. to match a screenshot's UI. |
| Current phase's session folders | on resume | the newest `checkpoint.md`, `implementation-notes.md`, `combined_review_*.md` |
| Repo | yes | `AGENTS.md`, `ai-rules/`, the code, `.factory/config.json` (gates), git log and status |
| Human, mid-run | when asked | `/factory-answer <ID> <answer>` for a block; `/factory-approve <ID> M<n>` at an L milestone |

**How long one run goes:** it keeps going phase after phase until the task is **done**, a phase is
**blocked**, an L task reaches a **milestone**, or `--max-phases` is reached. Context compaction is fine:
checkpoints and the SessionStart hook bring you back to the exact next action.

## Outputs
| Where | What |
|---|---|
| Git, on the current branch | Small commits `<ID> P0n: <summary>` with `Factory-Task/Phase/Session` trailers. Only your own changes. Never pushes. |
| `tmp/<ID>/P0n-Sm/` (one per phase × session) | `implementation-notes.md`, `claude_/codex_/combined_review_round{1,2}.md`, `gates.json`, `evidence/gate-*.log`, `checkpoint.md` |
| `decisions.md` | `D-n`: choices the plan didn't dictate, rule deviations, checkpoint/git discrepancies |
| `summary.md` | at the end: done, deviations, open issues (unfixed Should/Nice), readiness, evidence index, commits |
| `results/NNN-run.json` | every time the run stops; `stop_reason`: `done`, `blocked`, `milestone`, `max_phases`, `error` |
| `state.json` / `events.jsonl` (CLI) | phase states, `finish_sha`, ratings |
| Terminal | board line, this run's commits and decisions, the blocker question if any, the exact next command |

**Partial use:** the plan doesn't have to come from `/factory-plan`. If `<TASK_ID>` doesn't exist and the
user gives a plan file (`--plan docs/plan.md`, or a plan from an earlier session), run
`factory import <TASK_ID> <file> --skip-review`, show the brief it prints, and stop: the user approves
with `/factory-approve <TASK_ID>`, then runs `/factory-run` again.

**Branches and parallel work:** the factory doesn't touch branches; work on whatever is checked out.
One task implements per working tree. If `start-phase` says another task is implementing here, tell the
user to set up a second working tree themselves (e.g. `git worktree add ../<dir> <their branch>`), then
move the task there with `factory move <TASK_ID> <path>` (moves the task folder only) and open a new
Claude Code session in that tree.

## Rules (hold these in every step)
- **The CLI owns state.** Change state only with `factory …`. If it refuses a transition, don't work
  around it: read its message and fix the cause, or `factory block`.
- **Project rules are part of the plan.** Re-read `AGENTS.md` and `ai-rules/` at the start of every
  session. Before each commit, check the diff against the plan's "Rules that apply". A **strict**
  rule you would break → `factory block --reason rule`. A **default** rule you choose to deviate from →
  `factory decide "<D-n: deviate from R-x because …>"`.
- **Use the plan's skills.** Load the skills §9 names for the areas this phase touches before you write
  code there; don't load the ones it lists as not applicable.
- **Commit only your own changes.** The tree may already be dirty when you start: that's the user's work
  and stays out of your commits. Before every commit, look at `git status` / `git diff` and judge which
  changes you made in this task:
  - files only you changed → `git add <path>`;
  - files the user had already changed that you changed too → stage **only your hunks** (write your
    hunks as a patch and `git apply --cached <patch>`), then check `git diff --cached <path>` holds
    nothing of theirs;
  - if you can't tell your change apart from theirs (same lines, or you lost track after a resume),
    don't guess: ask the user, or leave that file out and say so in the checkpoint.
  Then `factory commit <ID> -m "<summary>"`. It commits what you staged and adds the trailers.
  Prefer it, but a plain `git commit` isn't an error: the CLI records such commits for the current phase
  at the next checkpoint. Mention them in that checkpoint.
  Never `git add -A` / `git add .`, never `git stash` or reset the user's changes, never commit `tmp/`.
- **Small commits.** One coherent step (tests + code) per commit, at least one per phase.
- **Checkpoint at every boundary.** After each commit, state change, and before anything risky:
  `factory checkpoint <TASK_ID> "<what I just did> | next: <exact next action>"`. Name the files you
  changed that were dirty before you started, so a resumed session knows which hunks are yours.
- **Decisions are written down.** Any choice not dictated by the plan: `factory decide`. Agreed
  decisions (`D-A*`) are sticky.
- **Stop conditions are not optional.** Business-rule conflict, strict-rule violation, security-sensitive
  change, real ambiguity, deviation from the phase's change list, or gates red a third time:
  `factory block <TASK_ID> --reason <category> "<question>"`, print the question with your options
  and recommendation, and **stop**. The user answers by typing `/factory-answer <TASK_ID> <answer>`;
  you can't unblock yourself.
- Keep `/implement-plan`'s review discipline: verify every finding against the code; no over-engineering;
  ask before any big refactor.

## STEP 0 — Resume
1. `factory resume <TASK_ID>` prints the task state, size, current phase and step, the last checkpoint,
   open blockers, and the new session id (e.g. `P02-S2`). If the next phase is `pending`, start it with
   `factory start-phase <TASK_ID> <P>` (refused unless approved, plan hash matches, deps done, and the
   milestone isn't paused).
2. Read: the plan's brief, Agreed decisions, Invariants, Rules that apply, Skills, and the current phase;
   `decisions.md`; the materials the phase cites; the latest `checkpoint.md` and `combined_review_*.md`
   of the current phase.
3. Note what was already dirty: `git status --porcelain`. On a fresh phase, everything listed is the user's.
4. Verify the checkpoint against reality (`git status`, `git log -5 --format='%h %s %(trailers:key=Factory-Phase)'`,
   the files it names). If they disagree, trust git, `factory decide` the discrepancy, continue from what is real.

## STEP 1 — Build (`building`)
5. Tests first, then exactly the phase's change list (S: the step checklist). Run tests and lint.
   Commit per step (see *Commit only your own changes*).
6. Write `<session>/implementation-notes.md` (done, deviations and why, assumptions, user-dirty files you touched).
   `factory step <TASK_ID> review_r1`.

## STEP 2 — Review round 1 (`review_r1`)
7. In parallel: `factory-claude-reviewer` and `factory-codex-reviewer` with `MODE=code`, `ROUND=1`, `PHASE`,
   `OUT_DIR` = the session folder, `RANGE` = `<phase base_sha>..HEAD` (from `factory status <ID> --json`),
   `PLAN`, and `RULES` (strict marked). They review your commits only, not the user's uncommitted work.
   Give them the phase section, invariants and rules, not your notes. Codex missing → second Claude
   reviewer (`claude2_review_round1.md`), as in `/factory-plan`.
8. Triage yourself into `combined_review_round1.md`: verify each finding against the code, then
   **Critical / Should / Nice / Rejected (reason)**, one checkbox line per item:
   `- [ ] C-1 <finding> (file:line)`; mark it `- [x]` when fixed, or move it to *Rejected* with the verified
   reason. The CLI refuses the step to gates while a `- [ ] C-…` line remains in the last round's file.
   `factory step <TASK_ID> fixing`.

## STEP 3 — Fix (`fixing`)
9. Fix all Critical and Should items (quick Nice too); commit and checkpoint per item.
   Size S: this was the last review round, go to *Leftovers*, then `factory step <TASK_ID> gates`.
   M/L: `factory step <TASK_ID> review_r2`.

## STEP 4 — Review round 2 (`review_r2`, M/L only)
10. As step 2 with `ROUND=2` and `PREVIOUS` = `combined_review_round1.md`: are round-1 items really fixed,
    anything new. Triage → `combined_review_round2.md`, then fix it the same way as round 1: all Critical
    and Should items (quick Nice too), commit and checkpoint per item. Then *Leftovers*. There is no third
    review round; the gates are the final check on the round-2 fixes.

**Leftovers after the last review round.** A phase can't go to gates with an unfixed **Critical** item:
fix it, reject it with a verified reason, or `factory block`. Unfixed **Should** and **Nice** items are
allowed: list each in `implementation-notes.md` under "Open issues" (ID, why not fixed). They go to
`summary.md` and the run result's `open_issues` as `{phase, id, severity, text, why_not_fixed}`.

## STEP 5 — Gates (`gates`)
11. `factory gates <TASK_ID>` runs every gate (incl. `rules-check` and hidden invariants) and writes
    `gates.json`. Red → `fixing` (third red → the CLI blocks `gate-unfixable`). Green → `factory step <TASK_ID> done`.
    Uncommitted changes that are yours fail the gates; the user's own dirty files don't, but they're listed.

## STEP 6 — Next phase, milestone pause, or finish
12. Continue with the next phase unless `--max-phases` is reached. **L tasks:** when `start-phase` says a
    new milestone starts, stop and ask the human to try the app; they continue it by typing
    `/factory-approve <TASK_ID> M2` (or approved `all-milestones` up front).
13. All phases done: write `summary.md` (what was done, deviations and why, rule deviations and
    exceptions, open issues from every phase, readiness, evidence index, commit list), `factory finish <TASK_ID>`
    (records `finish_sha`). Then ask the user two optional quick ratings and record them:
    `factory feedback <TASK_ID> --plan 1-5 --impl 1-5 "<one line>"`.
    Tell them `/factory-pr <TASK_ID>` is available if they want PRs.

## Report (whenever you stop: done, blocked, milestone, max_phases, error)
Write a `run` result (see `~/.claude/factory/data-contract.md`) and `factory report <TASK_ID> run --file <tmp json>`;
print what it renders. It contains:
- Board line from `factory status <TASK_ID> --short`; this run's commits and decisions.
- Open issues (unfixed Should/Nice) so far.
- If blocked: the question, the options, your recommendation.
- Next action: the exact command to continue.
