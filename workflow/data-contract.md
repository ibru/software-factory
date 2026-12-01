# Factory data contract (v1)

The slash commands and the `factory` CLI are **building blocks**. Everything they produce is also written as
structured, versioned files, so that other tools can sit on top without scraping the terminal:
a dashboard, an IDE panel, a PR bot, team analytics, or `/factory-retro` itself.

**Principle:** the JSON is the source; the terminal output and the markdown views are rendered from it.
The terminal, the files and any dashboard therefore always show the same thing.

## 1. What is where

| File | What | Written by | Mutable? |
|---|---|---|---|
| `tmp/<TASK_ID>/state.json` | Current snapshot: task and phase states, size, verdict, approver, plan hash, sessions, `finish_sha` | CLI | Overwritten on every transition |
| `tmp/<TASK_ID>/events.jsonl` | Full history, one event per line, hash-chained | CLI (incl. events forwarded by hooks) | Append-only |
| `tmp/<TASK_ID>/results/<NNN>-<kind>.json` | The structured output of each command run (`plan`, `run`, `pr`) | CLI `factory report` (validates first) | Never changed after writing |
| `tmp/<TASK_ID>/*.md`, `P0n-Sm/*` | Human documents: plan, decisions, reviews, checkpoints, summary, evidence | Agents (state files: CLI) | Referenced from results and events by path + sha256 |
| `tmp/retro/<date>/retro.json` | Retro result | `/factory-retro` | Never changed |
| `~/.factory/index.jsonl` | One line per task across all repos: repo path, task id, title, state, verdict, updated | CLI | Append-only (latest line per task wins) |
| `~/.factory/sessions.jsonl` | Claude Code sessions with no active task | Hooks | Append-only |
| `~/.factory/archive/<repo>/<TASK_ID>/` | Archived copy of the task folder | `factory archive` | Read-only |

**Rules for consumers:**
- **Read the files; never write them.** All changes go through the CLI, so guards and the audit trail hold. A UI that wants to approve calls `factory approve` on behalf of a signed-in human (TTY or an authenticated service), never on behalf of an agent.
- Every JSON file carries `"schema": "factory.<kind>/v1"`. Fields may be added within v1; renames or removals bump the version.
- **Live views:** `factory status <ID> --json` (snapshot plus `exists`, `brief` {headline, verdict, confidence}, `current.step`, `current.base_sha`, `current.range`, `next_action`; `{"exists": false}` for an unknown id), `factory status --all --json` (every task in a repo), `factory watch <ID> --json` (streams new events as they are appended), `factory metrics --json` (retro metrics).

## 2. Common envelope (every `results/*.json`)

```json
{
  "schema": "factory.result.plan/v1",
  "task_id": "TASK-42",
  "kind": "plan",
  "seq": 3,
  "ts": "2026-12-03T10:14:02Z",
  "actor": {"type": "agent", "claude_session": "5e1c…", "model": "claude-opus-5-5"},
  "repo": {"path": "/Users/me/work/order-risk", "branch": "task-42", "head": "a1b2c3d"},
  "outcome": "awaiting_approval",
  "headline": "🟡 M · 4 phases · check A-2 and R-STY-3 before starting",
  "data": { "…": "kind-specific, below" },
  "artifacts": [{"path": "plan.md", "sha256": "9f…"}, {"path": "reviews/plan/codex_review_round2.md", "sha256": "1c…"}],
  "next_action": {"by": "human", "command": "/factory-approve TASK-42", "why": "or /factory-adjust TASK-42 <what to change>"}
}
```

When the CLI stores a result, it appends a `result` event carrying the file's sha256. That event is what puts the result into the audit trail.

## 3. Kind-specific `data`

### `plan` (from `/factory-plan`), which is the Plan brief
```json
{
  "verdict": "yellow",
  "verdict_reason": "One assumption changes what traders see; one rule deviation proposed.",
  "detail": "partial", "size": "M",
  "estimate": {"phases": 4, "sessions": 3, "areas": ["orders/", "risk/"]},
  "what_you_get": "Orders that open or increase a position are rejected once today's loss reaches the trader's limit.",
  "confidence": {"behaviour": "high", "data": "medium", "ui": "n/a", "estimate": "medium"},
  "must_look_at": [{"ref": "A-2", "section": "§3", "why": "changes the rejection message"}],
  "materials": [{"id": "MAT-1", "kind": "prd", "source": "docs/loss-limit-prd.md", "file": "inputs/1-loss-limit-prd.md",
                 "sha256": "…", "covers": ["goal", "behaviour", "acceptance"], "detail": "detailed", "conflicts": [], "used_in": ["§3", "P01"]},
                {"id": "MAT-2", "kind": "issue", "source": "https://github.com/…/issues/412", "detail": "partial",
                 "conflicts": ["says warn; MAT-1 says reject → Q-1"]}],
  "input_points": [{"id": "IN-1", "text": "block orders past the daily loss limit", "status": "used", "where": ["§3", "P02"]},
                   {"id": "IN-4", "text": "PDF export", "status": "not_used", "why": "out of scope (Q-2)"}],
  "questions": {"rounds": 1, "asked": 3, "log": [{"id": "Q-1", "q": "…", "options": ["…"], "default": "…", "answer": "…", "verbatim": true}]},
  "assumptions": [{"id": "A-2", "text": "Unrealised loss uses the last mid price", "changes_behaviour": true}],
  "open_questions": [{"id": "Q-3", "blocking": false, "text": "…", "default": "…"}],
  "security": [{"area": "data", "note": "Reads trader P&L; no new access paths", "severity": "info"}],
  "rules": {"apply": ["R-ARCH-1", "R-TEST-2"], "conflicts": [], "deviations_proposed": [{"rule": "R-STY-3", "why": "…"}]},
  "reviews": {"rounds": 2, "reviewers": ["codex", "claude"], "findings": 11, "accepted": 7, "scoped": 2, "rejected": 2,
              "worth_a_look": ["R1-F4: …"]},
  "risks": ["…"],
  "phases": [{"id": "P01", "title": "Loss calculation", "milestone": "M1", "depends_on": [], "done_means": "…"}]
}
```

Filled in or checked by the CLI when the brief is reported:
- **`materials`**: every material registered with `factory material` must be listed, and only those. `kind`, `source`, `file` and `sha256` are copied from `state.json`. The agent gives `detail` (`detailed` · `partial` · `insufficient`), `covers`, `conflicts`, `used_in`, and `deviation` (text) when the plan departs from the material.
- **`reviews.rounds`, `reviews.reviewers`, `reviews.codex_unavailable`**: taken from the files in `reviews/plan/`. A `claude2_review_round<N>.md` instead of `codex_…` means Codex was unavailable, and the brief says so.
- **`verdict`**: may be stricter than the rules require, never softer (`factory.workflow.yaml` → `brief_verdict`).

### `run` (from `/factory-run`, written whenever it stops)
```json
{
  "session": "P02-S2", "resumed_from": {"session": "P02-S1", "checkpoint": "applied 3/5 critical, next: rounding in loss.py", "matched_git": true},
  "stop_reason": "blocked",
  "phases": [{"id": "P01", "state": "done"}, {"id": "P02", "state": "done"}, {"id": "P03", "state": "blocked"}],
  "commits": [{"sha": "d4e5f6a", "phase": "P02", "subject": "TASK-42 P02: limit check in order path", "lines": 84}],
  "decisions": [{"id": "D-3", "text": "…", "kind": "rule_deviation", "rule": "R-STY-3"}],
  "reviews": [{"phase": "P02", "round": 1, "critical": 2, "should": 3, "nice": 1, "rejected": 2}],
  "gates": [{"phase": "P02", "attempt": 1, "results": {"tests": "pass", "lint": "pass", "secrets": "pass", "sast": "pass", "deps": "pass", "rules": "pass", "hidden_invariants": "pass"}}],
  "block": {"phase": "P03", "reason": "business-rule", "question": "A closing order would be rejected over the limit; this conflicts with I-1. Exempt closes?",
            "options": ["Exempt closes and reductions (recommended)", "Reject all orders"], "recommendation": 0},
  "open_issues": [],
  "usage": {"wall_clock_s": 2710, "input_tokens": 412000, "output_tokens": 38000}
}
```
`usage` is optional and filled in by the agent where it knows it. The authoritative token counts are in the
Claude Code transcripts of the task's `claude_sessions`. The dashboard (`dashboard/usage.py`) reads them and
prices them per model, so the factory doesn't need to record tokens itself.

`stop_reason` is one of `done` · `blocked` · `milestone` · `max_phases` · `error`. `open_issues` items are `{phase, id, severity, text, why_not_fixed}`. Severity is never Critical, because Critical items must be fixed, rejected or blocked.

### `pr` (from `/factory-pr`)
```json
{
  "split": "single", "proposed_split": "single", "user_override": false,
  "prs": [{"url": "https://github.com/…/pull/17", "phases": ["P01", "P02", "P03", "P04"], "lines": 312, "commits": ["a1b2c3d", "…"], "label": "agent-assisted"}],
  "untracked_commits": [{"sha": "9f8e7d6", "author_kind": "human", "files": ["orders/validate.py"], "note": "tweak error message"}]
}
```

### `retro` (from `/factory-retro`)
```json
{
  "schema": "factory.retro/v1", "window": {"since": "2026-11-01", "until": "2026-12-01"}, "repos": ["…"],
  "overview": {"tasks": 6, "by_size": {"S": 2, "M": 3, "L": 1}, "verdicts": {"green": 3, "yellow": 3, "red": 0},
               "rating": {"plan": 4.2, "impl": 3.5}, "follow_up_rate": 0.33},
  "tasks": [{"task_id": "TASK-42", "story": "…", "biggest_miss": "…", "signals": {"adjust_cycles": 1, "corrections": 2, "follow_up_lines": 41}}],
  "patterns": ["…"],
  "proposals": [{"rank": 1, "file": "commands/factory-plan.md", "change": "…", "evidence": ["…"], "success_signal": "overturned assumptions ↓"}],
  "candidate_rules": [{"rule": "…", "seen_in": ["TASK-40", "TASK-42"], "check": "semgrep …"}]
}
```

## 4. `state.json` (snapshot)
```json
{
  "schema": "factory.state/v1", "task_id": "TASK-42", "title": "Max daily loss check",
  "state": "implementing", "size": "M", "detail": "partial", "verdict": "yellow",
  "approved": {"by": "alice", "at": "2026-12-03T10:20:11Z", "plan_sha256": "9f…"},
  "phases": [{"id": "P02", "state": "fixing", "milestone": null, "sessions": ["P02-S1", "P02-S2"], "attempts": {"gates": 1}}],
  "current": {"phase": "P02", "session": "P02-S2", "step": "fixing", "checkpoint": "…", "checkpoint_at": "…"},
  "blockers": [], "finish_sha": null, "updated": "2026-12-03T14:22:10Z", "last_event_hash": "c0ffee…"
}
```

## 5. `events.jsonl` (one line each)
```json
{"seq": 57, "ts": "2026-12-03T14:22:10Z", "type": "checkpoint", "task_id": "TASK-42", "phase": "P02", "session": "P02-S2",
 "actor": {"type": "agent", "claude_session": "5e1c…"}, "data": {"text": "applied C-1, C-2 | next: S-2 rounding"},
 "prev_hash": "ab12…", "hash": "c0ffee…"}
```
- `type` values are listed in `factory.workflow.yaml` → `events`.
- `actor.type` is `agent`, `human`, `hook` or `ci`.
- `hash` = sha256 of the line without `hash`, which chains to `prev_hash`. `factory verify` checks the chain.
- Hook events contain metadata only. Prompt and response text stays in the Claude Code transcript, referenced by `claude_session` and `transcript_path`.

## 6. What this enables (extensions, not part of the prototype)

- **Dashboard:**
  - every task across repos from `index.jsonl`;
  - a live board from `status --json` and `watch`;
  - the Plan brief rendered as a card with approve/adjust buttons that call the CLI;
  - retro trends over time.
- **IDE panel:** the current task, next action and open blocker beside the code.
- **PR bot:** posts the `plan` and `run` results and the gate table on the PR, and links the archived trail.
- **Team analytics and audit export:** archived results and events shipped to a central store. Compliance answers "who asked, what was decided, who checked, who approved" with a query, not by reading folders.
- **Notifications:** a `block` or `milestone` event pings the human in Slack or by e-mail.
- **MCP server:** the same CLI exposed as typed tools (`factory_step`, `factory_checkpoint`, `factory_block`, `factory_report`…). Structured arguments replace shell parsing, and the human-only actions (approve, adjust, answer) simply aren't tools, so no guard regex is needed for them.
