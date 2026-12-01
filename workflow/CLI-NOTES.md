# CLI notes — requested changes and how they were done

Changes the commands now expect from the CLI, collected while refining each command.
Mark each item ✅ (done), ✏️ (done differently, note how) or ❌ (dropped, note why).

**Status 2026-12-01:** all items handled. 22 done (6 of them differently, noted), 1 dropped (CLI-17), as planned. Tests: `python3 -m unittest discover -s tests -v`, 19 scenarios.

Also fixed, found while checking the commands against the CLI:
- `factory clarified --rounds` (used by `/factory-plan`) didn't exist.
- `factory status --all` (used by `/factory-status`) didn't exist.
- `factory watch` was in the data contract but not built.
- `state.json.last_event_hash` was in the contract but not written.
- The hook bound `/factory-plan` sessions to the *last* word. The id is now the optional *first* argument; without one, `init` claims a pending marker.
- The question-round counter was miscounted.

## From `/factory-plan` (refined 2026-12-01)

### Task ID
- **CLI-1 · Validate IDs, don't generate them.** The user may give a TASK_ID. If not, the agent derives
  one from the title (`<KEY>-<n>` from an issue URL, else a short kebab slug ≤ 40 chars). The CLI should
  check the charset (`[A-Za-z0-9._-]`, no `/`, not starting with `.`) and say why an ID was refused.
  → ✅ `id_problem()` says why: slash, leading dot, the bad characters, length, reserved (`retro`, `*.moved`). Ids may now start with a digit (`412`). Test 11.

### When the task already exists
- **CLI-2 · Machine-readable refusal.** `factory init <ID>` already refuses an existing task. It should
  exit with a distinct code (e.g. `3`) and, with `--json`, print what the agent needs to offer choices:
  `state`, `title`, `size`, `verdict`, latest plan `headline` and `confidence`, `updated`, `next_action`.
  (Or: the agent calls `factory status <ID> --json` first. Pick one and say which in `factory-plan.md`.)
  → ✏️ Both. The command uses `factory status <ID> --json`, which returns `{"exists": false}` for an unknown id, and for a known one adds `brief` {headline, verdict, confidence, what_you_get}. `init` on an existing id exits **3** with a pointer to `status --json`. Test 11.
- **CLI-3 · What the user can do with an existing ID**, by state:
  | State | Offer |
  |---|---|
  | `intake` … `in_review` (planning was interrupted) | **continue planning** from the recorded state |
  | `awaiting_approval` | show the brief; **approve**, **tweak** (`/factory-adjust`), or use another ID |
  | `approved` (nothing built yet) | **tweak** needs `approved → drafting` (human), which clears the approval |
  | `implementing` / `done` | no re-planning; use another ID, or a follow-up task that references this one |
  → ✅ Every state in the table is covered: continue planning (state as recorded), approve/adjust, adjust after approval (CLI-6), follow-up for implementing/done (rename refused there). Tests 11, 12.
- **CLI-4 · `factory rename <OLD> <NEW>`** (moves the folder, rewrites `task_id` in state, emits `rename`,
  updates the index and session bindings). For the typo case and "I want this ID for something else".
  → ✏️ `factory rename <OLD> <NEW>` is **human-only** (`/factory-rename` in the chat), like discard, because the command says renaming is the user's step. It only works before implementation, since commits carry the id. It keeps the history intact (a `rename` event; `verify` still passes), leaves `tmp/<OLD>.moved` saying "renamed to …", and updates bindings and the index. Test 12.
- **CLI-5 · Removing a task is human-only.** `factory discard <ID>` → moves the folder to the archive with
  `discarded: true` (never `rm`). Refused from the agent's shell, like approve. The guard should also deny
  `rm -rf tmp/<ID>` from the agent.
  → ✅ `factory discard <ID> [--reason]` and `/factory-discard` move the folder to `~/.factory/archive/<repo>/<ID>-discarded-<time>/` with `discarded: true`. Human-only. The guard denies `rm -r …tmp…`. Tests 12, 19.
- **CLI-6 · `approved → drafting` by human** (`/factory-adjust` on an approved but not started task).
  Today `adjust` only works from `awaiting_approval`.
  → ✅ `/factory-adjust` also works from `approved` (no phase started). It clears the approval and milestone go-aheads and records the cleared approval in the event. Test 12.

### Input materials (issue URLs, screenshots, PRD/SDD files)
- **CLI-7 · Register materials.** `factory material <ID> add <path|url> [--kind issue|prd|sdd|design|screenshot|other]`
  copies a local file into `tmp/<ID>/inputs/` (URLs: the agent saves the fetched text there as
  `inputs/<n>-<slug>.md`), records `{id: MAT-n, kind, source, file, sha256}` in `state.json`, emits `material`.
  So the trail shows exactly what the plan was based on, even if the issue changes later.
  → ✅ `factory material <ID> add <path|url> --kind … [--file <saved copy>] [--title]` and `factory material <ID> list`. Files go to `inputs/<n>-<slug><ext>` with sha256. URLs need `--file`. Only while planning. `inputs/` is CLI-owned (guard). Test 13.
- **CLI-8 · `materials` in the plan result** (added to `data-contract.md`): validate the shape and render a
  "Materials" line in the brief (e.g. `MAT-1 PRD · detailed · used`, `MAT-3 screenshot · partial`).
  → ✅ Validated and rendered (`Materials` line). Every registered material must be listed, and unregistered ids are refused. `kind/source/file/sha256` are copied from state. Test 13.
- **CLI-9 · Readiness rules.** A material marked `insufficient` that the plan still relies on should force
  at least 🟡 (add to `brief_verdict.yellow`).
  → ✅ `insufficient` + `used_in` → at least 🟡. Also `deviation` (the plan departs from a material) → 🟡, which the command's verdict rules mention. In `brief_verdict.yellow`. Test 13.

### Reviews
- **CLI-10 · Plan review = two reviewers, like code review.** `plan_review_rounds()` now counts any
  `*round<N>*.md`. It should require, per round, `claude_review_round<N>.md` + `codex_review_round<N>.md`
  + `combined_review_round<N>.md` in `reviews/plan/`, like `review_round_ok()` does for phases.
  → ✅ `round_ok()` is shared by plan and code reviews: two reviewer files + `combined_review_round<N>.md` per round. Tests 04, 13.
- **CLI-11 · Record reviewer fallback.** If Codex is unavailable, the second file is
  `claude2_review_round<N>.md`. The CLI accepts it and records `reviewers: ["claude", "claude2"]` in the
  plan result, and the brief shows "Codex unavailable".
  → ✅ Reviewers are read from the files; the plan result gets `reviews.rounds/reviewers/codex_unavailable`, and the brief says "Codex unavailable". Test 13.

### Decisions
- **CLI-12 · Answers become decisions.** `factory question-round` should take the answers
  (`--answers <json>`) and append each answer that settles a choice to `decisions.md` as `D-A<n>`
  (kind `agreed`, source `Q-n`, verbatim). Today the agent writes the plan's §6 by hand; one source would be better.
  `decisions.md` is then the single log: `D-A*` from planning, `D-*` from `factory decide` during the run.
  → ✅ `factory question-round <ID> --answers <json>` writes `D-A<n> · decision · source: Q-n ("answer") · round r` for answers with a `decision`; `default_used` answers aren't decisions. `decisions.md` is now CLI-only (guard). `clarified --rounds` is checked against the recorded rounds. Test 13.

### Branches: the factory doesn't touch them
- **CLI-13 · No branch handling.** The user picks the branch; the factory works on whatever is checked out.
  - `factory worktree` creates branch `task/<ID>`. Drop it, or make it opt-in with `--branch <name>` given
    by the user. Keep the "one task implementing per working tree" lock.
  - Keep `repo.branch` in results as **metadata only**.
  - `/factory-pr` "branches per group if stacked": revisit when refining that command.
  → ✏️ `factory worktree` removed. Replaced by `factory move <ID> <path>` into a working tree the user created (CLI-22). `repo.branch` stays metadata. `/factory-pr` stacking left for that command's refinement. Test 06 checks the user's branch is used and `main` is untouched.

### Portability
- **CLI-14 · `factory install [--dry-run]`.** Copies `commands/`, `agents/`, `templates/` and `hooks/` into
  `~/.claude/…`, merges the hook settings, and checks dependencies: `python3`, `git`, `jq`, `codex`
  (optional), `gitleaks`, `semgrep`, `osv-scanner`. Print what is missing and what that disables.
  The factory then has no dependency on agents or scripts outside this folder (e.g. `~/.claude/bin/cdx`).
  → ✏️ `factory install [--dry-run] [--force] [--claude-dir] [--bin-dir]`, aligned with `INSTALL.md`: the CLI goes to `~/.local/bin`, and files that differ are kept unless `--force`. Settings are merged (own hooks kept, `settings.json.bak.<time>`), and dependencies are reported with what each disables. `factory_hook.sh` also finds `~/.local/bin/factory`. Test 18.

## From `/factory-run` (refined 2026-12-01)

Decided: the main Claude agent writes the code (no `codex-implementer`); one run goes until done, blocked,
milestone or `--max-phases`; unfixed Critical findings block a phase, unfixed Should/Nice become open issues;
the tree may be dirty with the user's own work, and the agent commits only its own changes.

### Dirty working tree
- **CLI-15 · `factory commit` commits only what is staged.** Today, with nothing staged it runs
  `git add -A` (minus `tmp/`), which would sweep the user's uncommitted work into a task commit. Instead:
  nothing staged → refuse with "stage your own changes first (git add <paths> / git apply --cached)".
  Still refuse if anything under `tmp/` is staged.
  → ✅ Commits only what's staged; nothing staged → refused with how to stage; `tmp/` staged → refused. Tests 01, 14.
- **CLI-16 · Gates and a dirty tree.** `factory gates` sets `all_green=false` when the tree is dirty, and
  `step gates→done` refuses `dirty`, so a run in a dirty tree could never finish a phase. Proposal:
  `start-phase` stores a baseline: `git status --porcelain` plus `git diff` per dirty file, in
  `P0n-Sm/baseline.json`, CLI-owned. `gates` counts as dirty only changes **beyond** the baseline: new
  dirty files, or a baseline file whose remaining diff differs from its baseline diff (compare hunk bodies,
  ignore line numbers). The user's own dirty files are listed in `gates.json` as `preexisting_dirty`,
  since the tests ran with them present. Same check in `step gates→done`.
  → ✅ As proposed, in `P0n-S1/baseline.json` (CLI-owned). Fingerprints: the changed lines of `git diff HEAD` without hunk headers for tracked files, a content hash for untracked ones. `gates.json` gets `dirty_files` (beyond the baseline, which fails), `preexisting_dirty`, and `baseline_gone` (a warning: the user's change may have been committed). The same check runs in `step gates→done`. Limit: the baseline is taken once per phase, so edits the user makes between sessions count as the agent's. Test 14.
- **CLI-17 · Later, only if the agent's own judgement proves unreliable:** `factory my-changes <ID>` lists
  the files the agent edited in this phase, from the hook's `agent_edit` events (PostToolUse Edit|Write;
  Bash edits aren't caught). Not needed for v1.
  → ❌ Not built, as noted (v1 relies on the agent's judgement). `agent_edit` events are already recorded, so it can be added later.

### Reviews
- **CLI-18 · Expose the phase range.** `factory status <ID> --json` → `current.base_sha` (already stored as
  `phase.base_sha`), so the reviewers get `RANGE=<base_sha>..HEAD` and never review uncommitted work.
  → ✅ `status --json` → `current.step`, `current.base_sha`, `current.range`. `resume` also sets `current.base_sha`. Test 17.
- **CLI-19 · Fallback reviewer file.** `review_round_ok()` already accepts any two `*_review_round<N>.md`, so
  `claude2_review_round<N>.md` works; record `reviewers` in the event/result (same as CLI-11).
  → ✅ Reviewer names are recorded in the step event leaving `review_r1`/`review_r2`.

### Run result and stopping
- **CLI-20 · `open_issues` in the `run` result**: validate as a list of `{phase, id, severity, text, why_not_fixed}`.
  Optional: `step review_r2→gates` / `fixing→gates` (S) refuses if `combined_review_round<last>.md` still has
  an unchecked Critical item. Needs a fixed format for items in the combined file (e.g. `- [ ] C-1 …`).
  → ✅ `open_issues` validated; a Critical is refused as an open issue. The optional gate check is done too: the step to gates is refused while the last combined review has `- [ ] C-…`. The format is now in `factory-run.md` step 8. Test 16.
- **CLI-21 · `stop_reason`**: drop `budget` (no flag drives it) or add `--budget` later; add `max_phases`.
  → ✅ `budget` dropped (CLI and data contract); `max_phases` kept. Test 16.

### Branches (follow-up to CLI-13)
- **CLI-22 · `start-phase` tree-lock message** says "use `factory worktree <ID>`", which creates a branch.
  Change it to: "another task is implementing here; set up a second working tree yourself
  (`git worktree add …`), then move this task there with `factory move <ID> <path>`" (moves the folder only).
  → ✅ New message points to `git worktree add …` + `factory move`. Test 06.

### Commits made without `factory commit` (decided 2026-12-01: lenient, no guard)
- **CLI-23 · Pick up plain `git commit`s; don't forbid them.** The guard does **not** deny `git commit`.
  Instead, `factory checkpoint`, `step` and `finish` scan `<phase base_sha>..HEAD` for commits not yet
  recorded and record a `commit` event for each, with `via: "git"` and `trailers: true|false`.
  - Commits without trailers made during an active phase count for that phase (`phase_commit_count`
    should use the recorded events, not only `--grep` on trailers), so `building → review_r1` isn't refused.
  - History is never rewritten to add trailers. Instead, `/factory-pr`, `metrics` and the retro read the
    task's commit list from the events, with trailers as a second source. Then such commits aren't counted
    as human follow-up work.
  - Print a one-line notice ("2 commits without factory trailers recorded for P02"), not an error.
  - Open question: a commit by the **user** during an active phase looks the same. Record it the same
    way, but mark it `author_kind: "unknown"`. The agent can say in its checkpoint which commits were its own.
  → ✅ `checkpoint`, `step`, `finish` (and `commit`) record unknown commits in `<base_sha>..HEAD` as `{via: git, trailers, author_kind: unknown}` with a one-line notice. Phase counts use events ∪ trailers. Metrics and follow-up detection use the recorded list. History is never rewritten. Test 15.
