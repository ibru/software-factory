# Factory workflow — prototype

The working prototype of the software factory described in the [main README](../README.md).

- **Install:** [`INSTALL.md`](INSTALL.md) (for people and for agents doing the install)
- **Use:** [`../docs/factory-guide.md`](../docs/factory-guide.md) · **one-page map:** [`../docs/workflow-overview.md`](../docs/workflow-overview.md)
- **CLI changes:** [`CLI-NOTES.md`](CLI-NOTES.md) records each requested change and how it was done.

```
workflow/
├── bin/factory               # the CLI: deterministic protocol, Python 3 standard library + git, one file
├── tests/test_factory.py     # end-to-end tests on a synthetic repo (agent and human sides)
├── factory.workflow.yaml     # the protocol, readable: states, guards, entry points, parallel rules, gates, events
├── data-contract.md          # JSON that dashboards and other apps can read (v1)
├── commands/                 # → ~/.claude/commands/
│   ├── factory-plan.md       #   adaptive intake, S/M/L plan, Plan brief; or import an existing plan
│   ├── factory-approve.md    #   HUMAN: approve plan / milestone (recorded by the hook)
│   ├── factory-adjust.md     #   HUMAN: send the plan back
│   ├── factory-answer.md     #   HUMAN: answer a blocked phase
│   ├── factory-rename.md     #   HUMAN: rename a task without commits
│   ├── factory-discard.md    #   HUMAN: archive a task as discarded
│   ├── factory-run.md        #   resume-first, small commits, rules, checkpoints; or run an imported plan
│   ├── factory-pr.md         #   optional: one or several PRs from the commits; or adopt existing commits
│   ├── factory-status.md
│   └── factory-retro.md      #   manual: past tasks + transcripts → what to improve
├── agents/                   # → ~/.claude/agents/ (self-contained; no dependency on agents outside this folder)
│   ├── factory-claude-reviewer.md  #   MODE=plan | code; writes claude_review_round<N>.md
│   └── factory-codex-reviewer.md   #   Codex CLI runner; plan round 2 resumes the round-1 session
├── INSTALL.md                # machine + project setup, checks, update, uninstall
├── CLI-NOTES.md              # CLI changes the commands asked for, and how each was done
├── templates/                # → ~/.claude/factory/templates/: plan.md (brief markers), checkpoint, pr-body, retro-report, config.json, ai-rules format
└── hooks/                    # → ~/.claude/factory/hooks/ + merge settings.json into ~/.claude/settings.json
    ├── settings.json         #   global hooks; keeps transcripts 365 days
    ├── factory_hook.sh       #   one wrapper: `factory hook prompt | session-start | stop | log <type>`
    └── guard.sh              #   PreToolUse: secrets, prod, hidden tests, CLI-owned files, human-only commands (needs jq)
```

## Try it

```bash
cd workflow
python3 -m unittest discover -s tests -v     # 19 scenarios, ~35 s, no network, no API calls
export PATH="$PWD/bin:$PATH"; factory --help
```

What the tests cover, all on a toy *order-risk* repo with `AGENTS.md`, an `ai-rules` file with a `check:`, gate config and a hidden invariant test:

| # | Scenario | Shows |
|---|---|---|
| 01 | Full M cycle | partial intake → 🟡 brief rendered into `plan.md`; agent can't approve, human approves in chat; deps; plan edit after approval caught; P02 session killed → new session told where to resume → `P02-S2`; Stop hook; red gates (leaked key + hidden invariant broken); business-rule block answered in chat; finish; human follow-up commit found by `metrics`; PR result; archive; hash chain verified and tampering detected |
| 02 | Small detailed task | no questions, S plan without table → one phase, one review round; strict rule's `check:` fails the gates until fixed |
| 03 | Ready-made plan, implementation only | `import --skip-review` → 🟡 "not reviewed"; milestone M2 waits for `/factory-approve PRD-7 M2` |
| 04 | Existing plan, with review | `import` → review rounds → brief → gate |
| 05 | PR only | `adopt --range HEAD~2..HEAD` for commits made by hand → `/factory-pr` path |
| 06 | Parallel | two tasks planned in one tree; second implementation refused; the user creates a worktree on their own branch → `factory move` → runs there; the main tree's branch untouched; sessions bound per task |
| 07 | Verdict rules | blocking question forces 🔴; 🔴 can't be approved (prompt blocked); `/factory-adjust`; max 3 question rounds |
| 08 | Gate-unfixable | third red gate run blocks automatically; human answer resumes |
| 09 | Guard hook | secrets, hidden tests, CLI-owned files, human-only commands, merge |
| 10 | Sessions outside tasks | logged to `~/.factory/sessions.jsonl` for the retro |
| 11 | Task ids | charset/slash/dot/reserved refused with the reason; existing id → exit 3; `status --json` for unknown ids |
| 12 | Existing tasks | `/factory-adjust` after approval clears it; `/factory-rename` (history kept); `/factory-discard` → archive; rename refused once implementing |
| 13 | Materials, answers, reviewers | `material add` (file, URL + saved copy); answers → `D-A` decisions, defaults → not; brief must list every material; insufficient material → 🟡; `claude2` → "Codex unavailable" |
| 14 | Dirty tree | the user's uncommitted files (incl. a shared file) stay out of commits; gates green with them listed as `preexisting_dirty`; the agent's own uncommitted change → red; nothing staged / `tmp/` staged refused |
| 15 | Plain `git commit` | recorded at the next checkpoint (`via: git`), counts for the phase, not mistaken for follow-up work |
| 16 | Open Criticals, run result | `- [ ] C-1` blocks the step to gates; `open_issues` shape; Critical can't be an open issue; `budget` gone |
| 17 | Status, watch, binding | `current.base_sha/range/step`, brief headline; `watch --json`; `/factory-plan` with/without an id binds or leaves a pending marker that `init` claims |
| 18 | Install | dry run writes nothing; files, executable CLI, settings merged (own hooks kept, backup); changed files kept unless `--force` |
| 19 | Guard additions | `rm -r tmp/…`, `decisions.md`, `inputs/`, rename/discard denied; plain `git commit` allowed |

## Install

See [`INSTALL.md`](INSTALL.md): prerequisites, copying the CLI, commands, agents, templates and hooks into
`~/.claude/`, merging the hooks into `settings.json`, per-project setup, checks, update and uninstall.

## Not verified yet

- **Not run inside a live Claude Code session.** The tests feed the hooks the JSON Claude Code would send. One thing to check live: that `UserPromptSubmit` receives a custom slash command as typed (`/factory-approve TASK-42`). If it receives the expanded text instead, the hook should match a plain phrase such as `approve TASK-42`.
- **Real scanners.** gitleaks, semgrep and osv-scanner were not installed. The tests use a grep-based secrets check and show sast/deps as *skipped*.
- `/factory-retro` is a prompt over `factory metrics --json` plus transcripts. Only the metrics part is tested.
