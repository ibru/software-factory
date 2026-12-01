---
description: HUMAN step. Rename a task that has no commits yet (typo, or to free the id). Typed by the user; recorded by the hook.
argument-hint: <OLD_ID> <NEW_ID>
disable-model-invocation: true
---

# /factory-rename

The hook has already renamed the task: the folder moved to `tmp/<NEW_ID>/`, the history kept, and the
session bindings updated. Refused once implementation started (commits carry the id): use a follow-up task.

1. `factory status <NEW_ID>` and confirm the rename in one line.
2. Continue with whatever the user was doing, using the new id.
