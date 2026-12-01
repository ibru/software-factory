# Factory dashboard

A local, read-only web page over the audit files the factory commands write. Pick a project and see how
your factory sessions went: what is waiting on you, how good the plans were, where gates failed, why the
agent stopped to ask, and how much you had to fix by hand afterwards.

![The dashboard on the synthetic demo project](../docs/images/dashboard-demo.png)

```bash
python3 dashboard/serve.py                 # opens http://127.0.0.1:8765
python3 dashboard/serve.py ~/work/other    # also list a project the factory hasn't indexed yet
```

Python 3.9+, standard library only, no build step. Refreshes every 5 seconds while the tab is open, so you can
keep it beside a Claude Code session. Deep links: `/?project=<path>&task=<TASK_ID>`.

## What it reads (never writes)

| Source | Used for |
|---|---|
| `~/.factory/index.jsonl`, `~/.factory/sessions.jsonl` | the project picker; Claude sessions outside tasks |
| `<repo>/tmp/<TASK>/state.json` | task and phase states, size, verdict, counters, ratings |
| `<repo>/tmp/<TASK>/events.jsonl` | timeline, activity per day, gate runs, blocks, waits; the hash chain is re-verified |
| `<repo>/tmp/<TASK>/results/*.json` | the Plan brief (headline, what you get, look-at items, security) and code-review counts |
| `~/.factory/archive/<repo-name>/` | archived and discarded tasks |
| `git log <finish_sha>..HEAD` | rework: later commits without a `Factory-Task` trailer touching the task's files |
| `~/.claude/projects/*/<session>.jsonl` and `<session>/subagents/*.jsonl` | tokens and cost: Claude Code transcripts of the sessions bound to each task, including reviewer subagents |

## Tokens and cost

Every Claude Code response records its token usage in the session transcript. A task lists the Claude sessions
bound to it, so the dashboard adds up those sessions' responses while the task was the bound one: from the
`/factory-*` command that led to the binding (at most 30 minutes before it), until another task is bound in the
same session or 60 minutes after the task's last event. Each response is assigned to a stage: planning until
the first phase starts, then the phase that last started or resumed, then "after finish". Subagents, such as
the reviewers, are shown separately.

Cost uses Anthropic API list prices per model:
- input, output and cache reads at the model's rates;
- cache writes at 1.25× input (5-minute cache) or 2× input (1-hour cache);
- fast mode at 2× all rates.

The table is in `usage.py` (`PRICES`, as of 2026-11). Override or add models in `~/.factory/prices.json`, for
example `{"claude-opus-5-5": [4, 20, 0.2]}` for input, output and cache read per million tokens.
**On a Claude subscription this is the API-equivalent cost, not your bill.** Codex's own tokens (the Codex
reviewer runs outside Claude Code) aren't counted; only the Claude subagent that drives it is.

"All Claude Code use in this project" scans every transcript for the project folder in the background. It
shows how much of your Claude work goes through the factory.

The task's text files (plan, reviews, checkpoints, summary) open in the page. The server binds to
127.0.0.1 only, refuses other `Host` headers, and serves files only from inside a task folder.

## What the numbers mean

| Tile | Meaning | Good sign |
|---|---|---|
| Waiting on you | tasks whose next step is a human one (approve, answer, clarify) | short list |
| Plans approved as written | approved without `/factory-adjust` | high |
| Gates green first try | phases whose first gate run was all green | high |
| Agent stopped to ask | `factory block` events by reason, and your median answer time | few, and answered fast |
| Rework after finish | done tasks whose files you changed afterwards | low; the strongest quality signal |
| Your ratings | optional 1–5 after `factory finish` | high |
| Claude sessions | sessions bound to tasks; resumes and compactions | resumes ≈ long or interrupted phases |

## Demo data

```bash
python3 dashboard/make_demo.py /tmp/factory-demo   # synthetic repo: 8 tasks, real git commits
FACTORY_TRANSCRIPTS=/tmp/factory-demo/.transcripts python3 dashboard/serve.py /tmp/factory-demo
```

The demo is made up (a toy order-risk service). It uses the CLI's event shapes and hash chain, and never touches
`~/.factory` or `~/.claude`. Its synthetic transcripts go to `/tmp/factory-demo/.transcripts`.
`FACTORY_TRANSCRIPTS` adds that folder to the places the dashboard looks for transcripts.

## Limits

- Activity counts audit events, not time spent.
- Token attribution is by time window. If you use a bound session for unrelated work within an hour of a
  task's last event, that work is counted for the task.
- Haiku 5.5's higher rate for prompts above 100K tokens isn't modelled.
- Rework is measured from git on the current branch only.
- Read-only by design: approve/adjust stay in the chat. A button that calls the CLI on behalf of a signed-in
  human is the next step (see `workflow/data-contract.md` §6).
