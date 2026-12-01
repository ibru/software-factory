---
description: HUMAN gate. Send a plan back with what to change. Typed by the user; recorded by the hook.
argument-hint: <TASK_ID> <what to change>
disable-model-invocation: true
---

# /factory-adjust

The hook has already recorded the adjustment and moved the task back to `drafting`.

1. `factory status <TASK_ID>`. Read the user's note in this prompt.
2. Update `tmp/<TASK_ID>/plan.md` accordingly. If the note raises new questions, ask them.
3. Continue `/factory-plan` from PHASE B (self-check): `factory plan-written` → a quick review → new brief
   (`factory report … plan`) → `factory plan-reviewed`. Keep the previous brief in the Q&A log.
