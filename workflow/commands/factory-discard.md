---
description: HUMAN step. Discard a task. It moves to the archive marked discarded, never deleted. Typed by the user; recorded by the hook.
argument-hint: <TASK_ID> [reason]
disable-model-invocation: true
---

# /factory-discard

The hook has already moved `tmp/<TASK_ID>/` to `~/.factory/archive/<repo>/<TASK_ID>-discarded-<time>/`
with `discarded: true` and the reason. The id is free again. Commits already made stay in git.

1. Confirm in one line what was discarded and where it is kept.
2. Never delete task folders yourself; this command is the only way to remove one.
