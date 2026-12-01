---
description: Optional. Turn a finished task's commits into one or more small, evidenced pull requests.
argument-hint: <TASK_ID> [--range <base>..<head>] [--single | --per-phase | --per-milestone]
---

# /factory-pr

Optional and separate from implementation. `/factory-run` only commits. This command looks at what
was committed and proposes how to package it for reviewers. It can also be skipped: the user may
push the commits themselves.

1. `factory status <TASK_ID>` should show `done` (or the user explicitly asks for a PR of the phases
   finished so far: then `factory pr-opened … --partial`).
   **Work done without the factory** (by hand, or in older sessions): if `<TASK_ID>` doesn't exist, wrap
   the commits first with `factory adopt <TASK_ID> --range <base>..<head> --title "…"`. The rest of this
   command then works the same, without plan or gate evidence (say so in the PR body).
2. Collect the commits: `git log --format='%h %s%n%(trailers:key=Factory-Phase,valueonly)' <base>..HEAD`
   filtered by `Factory-Task: <TASK_ID>`, plus diff stats per phase. Note any commits **without** the
   trailer that touch the task's files (human follow-up work): mention them, never drop them silently.
3. **Propose a split** and ask the user to confirm:
   - total diff ≤ ~400 changed lines or size S → **one PR**;
   - otherwise group by milestone (L) or by phase (M), stacked in dependency order, each ≤ ~400 lines
     where possible; never split a phase across PRs.
   Show the proposed groups with line counts. The user can override (`--single` etc.).
4. For each PR, fill `~/.claude/factory/templates/pr-body.md` from the task folder: what / how / why, invariants and
   rules touched, evidence and `gates.json`, deviations (links to `decisions.md`), review dispositions,
   where to look hardest, commit list, and the trail path `tmp/<TASK_ID>/` + plan approver.
5. Create with `gh pr create` (branches per group if stacked). Label `agent-assisted`. The plan approver
   is the author of record. **Never** approve or merge, never request the author as reviewer.
6. `factory pr-opened <TASK_ID> <url>` per PR, then `factory report <TASK_ID> pr --file <tmp json>`
   (split, PRs, commits, untracked human commits), `factory archive <TASK_ID>`, and print the links.
