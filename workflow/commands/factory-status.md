---
description: Show where a factory task stands, and what happens next.
argument-hint: [TASK_ID]
---

# /factory-status

1. `factory status <TASK_ID>`, or `factory status --all` (every `tmp/*/state.json` in this repo).
2. Print, in this order:
   - **Brief verdict** of the approved plan (🟢/🟡/🔴), size, detail level.
   - **Board**: one line per phase: `P02 ▸ fixing · S2 · 3 commits · 3/5 critical fixed · blocked: —`
     (L: grouped by milestone).
   - **Next action**: the exact command a human or agent should run next.
   - **Waiting on a human?** Approval, an open blocker (with its question), or a milestone check.
   - **Run view**: Mermaid from `factory status --mermaid`, to paste into a PR or doc.
3. Read only: never changes state. Other apps get the same data from `factory status --json`.
