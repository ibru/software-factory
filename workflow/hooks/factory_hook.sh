#!/usr/bin/env bash
# Thin wrapper for every factory hook: all logic lives in `factory hook <kind>` (testable, one place).
# Usage in settings.json: factory_hook.sh prompt | session-start | stop | log <event_type>
# Finds the CLI on PATH, else where `factory install` put it. Hooks never break a session: no CLI → no-op.
FACTORY="$(command -v factory 2>/dev/null || true)"
[ -z "$FACTORY" ] && [ -x "$HOME/.local/bin/factory" ] && FACTORY="$HOME/.local/bin/factory"
[ -z "$FACTORY" ] && exit 0
exec "$FACTORY" hook "$@"
