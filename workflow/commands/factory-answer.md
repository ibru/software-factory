---
description: HUMAN gate. Answer the question a blocked phase is waiting on. Typed by the user; recorded by the hook.
argument-hint: <TASK_ID> [P0n] <answer>
disable-model-invocation: true
---

# /factory-answer

The hook has already recorded the user's answer verbatim (also in `decisions.md`) and unblocked the phase.

1. `factory status <TASK_ID>` to see the phase and its restored step.
2. Continue with `/factory-run <TASK_ID>`, applying the answer. If the answer changes the plan's scope or
   an invariant, don't edit `plan.md`: block again with `plan-deviation` and say so.
