---
description: Look back at past factory tasks and sessions, score how well planning and implementation went, and propose concrete improvements to the factory. Run manually, now and then.
argument-hint: [--since 30d] [--repo <path>]... [--tasks <glob>] [--transcripts <dir>] [--out <dir>]
---

# /factory-retro

Read what actually happened in past tasks, find where the plan or the implementation fell short, and
propose small, concrete changes to the factory (commands, templates, rules, gates). **Read only**: it
writes one report and never edits the workflow itself. The human decides what to adopt.

## Inputs (defaults in brackets)
- **Tasks:** `tmp/*/` in each `--repo` [current repo], plus `~/.factory/archive/**` [if it exists].
  Each has `state.json`, `events.jsonl`, `plan.md`, `decisions.md`, session folders, `summary.md`.
- **Sessions outside tasks:** `~/.factory/sessions.jsonl` (written by the global hooks).
- **Transcripts:** `--transcripts` [`~/.claude/projects/<repo path with / → ->/`]. Each event carries
  `claude_session` and `transcript_path`, so you can open exactly the right `.jsonl`.
  Transcripts hold the prompts, answers, tool calls and token `usage` per message.
- **Git:** commit trailers `Factory-Task` / `Factory-Phase`, and `finish_sha` from `state.json`.
- **Window:** `--since` [30d]. **Output:** `--out` [`tmp/retro/<date>/`].

## STEP 1 — Hard numbers (deterministic)
Run `factory metrics --since <window> --json > <out>/metrics.json`. Per task it computes the signals
below from events, state and git. Don't recompute them by hand; quote them.

| Area | Signal | Suggests |
|---|---|---|
| Intake | detail level vs question rounds; questions asked; assumptions made | intake too chatty, or too trusting |
| Plan | `adjust` cycles before approval; diff size of `plan.md` between `plan_reviewed` and `approve` (human edits) | plan wasn't right first time |
| Plan | assumptions later overturned (decisions/blocks that cite A-n); phases added, split or dropped during the run | guessed too much, or sized wrongly |
| Plan | brief verdict vs outcome (🟢 plans that then needed blocks or rework) | brief is over-confident |
| Implementation | blocks per category, and how the human answered ("just do it" = unnecessary stop) | stop conditions too loose or too tight |
| Implementation | review findings per phase by severity; accepted vs rejected; gate reds per phase; rule deviations | where quality is produced late |
| Implementation | **follow-up work after `finish_sha`:** commits without `Factory-Task` touching the task's files, and ad-hoc sessions (from `sessions.jsonl`) in that repo within 7 days | implementation was incomplete |
| Harness | resumes, checkpoint mismatches (`decide` "discrepancy"), compactions, sessions per phase | where the harness loses the thread |
| Cost | wall-clock and tokens per phase (from transcript `usage`) | expensive steps |
| Explicit | `feedback` ratings (plan / impl) and their comments | ground truth to calibrate the rest |

## STEP 2 — Read the story behind the numbers (LLM judgement)
For each task, and for each linked transcript (largest outliers first, max ~10 transcripts per run):
1. Classify every **user prompt** after approval: *answer to a block*, *correction* ("you missed",
   "that's wrong", "redo"), *new scope*, *manual takeover* ("I'll do it"), *approval / thanks*, *other*.
   Corrections and takeovers count against implementation; new scope against intake.
2. For follow-up work after finish: which plan items or acceptance criteria did it complete or fix?
   Map it to `IN-n` / phase / step when possible.
3. Note recurring friction: questions the agent always asks, findings reviewers always raise, gates
   that are always red first, rules often deviated from.

Quote short evidence (≤ 2 lines) with the file and line or transcript timestamp. Never copy secrets or
personal data into the report; if you see some in a transcript, say so as a finding without repeating it.

## STEP 3 — Report (`~/.claude/factory/templates/retro-report.md` → `<out>/retro.md`)
- **Overview:** tasks, sizes, verdicts, ratings, median time per phase, follow-up rate.
- **Per task:** 3–5 lines: how it went, the biggest miss, the signal behind it.
- **Patterns:** what repeats across tasks.
- **Proposals (max 5, ranked by impact):** each names the file to change (a command, a template, an
  `ai-rules` file, a gate), the exact change as a short diff or text, the evidence, and how the next
  retro will tell whether it worked.
- **Candidate rules:** recurring review findings that should become an `ai-rules` entry (with a
  `check:` if a machine can verify it).

Also write the same content as a `retro` result (`~/.claude/factory/data-contract.md`) to `<out>/retro.json`, so
trends can be compared across retros or charted by a dashboard.

End by printing the overview and the proposals, and the report path. Do not apply anything.
