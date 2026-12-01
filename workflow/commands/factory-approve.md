---
description: HUMAN gate. Approve a plan (or let an L task continue into the next milestone). Typed by the user; recorded by the hook.
argument-hint: <TASK_ID> [M2 | all-milestones]
disable-model-invocation: true
---

# /factory-approve

**The approval has already been recorded** by the UserPromptSubmit hook before this prompt reached you.
The hook ran `factory hook prompt`, which saw the user's own typed text. If the approval was refused
(for example the brief is 🔴), the prompt never arrives here: the user saw the reason instead.

You never approve anything yourself, and `factory approve` is blocked for you.

1. Run `factory status $ARGUMENTS` and confirm in one line what was approved: the plan with its verdict, or a milestone.
2. Plan approved → offer to start: `/factory-run <TASK_ID>`. Milestone approved → continue the run.
