#!/usr/bin/env bash
# PreToolUse: block obvious secret / production access and protect the factory's own records.
# A guard rail, NOT a security boundary (the real boundaries are a sandbox, managed permission rules,
# and CI + branch protection). Reads the tool call as JSON on stdin; exit 2 = deny, stderr goes to the agent.
# Needs jq.
set -uo pipefail
payload=$(cat)
tool=$(jq -r '.tool_name // empty' <<<"$payload")
cmd=$(jq -r '.tool_input.command // empty' <<<"$payload")
path=$(jq -r '.tool_input.file_path // .tool_input.path // empty' <<<"$payload")

deny() { echo "FACTORY GUARD: $1. If this is truly needed, stop and ask the human." >&2; exit 2; }
# Here-strings, not `echo | grep -q`: with pipefail, grep -q exiting early can SIGPIPE echo and hide a match.
has() { grep -qiE "$1" <<<"$2"; }

SECRETS='(^|/)\.env($|\.(local|prod|production|staging))|id_rsa|id_ed25519|\.pem$|\.p12$|credentials\.json|(^|/)\.aws/|kubeconfig|(^|/)\.netrc$'
HIDDEN='(^|/)\.factory/invariants(/|$)'                         # human-owned tests the agent must not see
OWNED='(^|/)tmp/[^/]+/(state\.json|events\.jsonl|results/|progress\.md|brief\.md|decisions\.md|inputs/|P[0-9]+-S[0-9]+/(baseline|gates)\.json)|(^|/)tmp/\.factory-(sessions|lock)'  # written only by the CLI

# File tools: check the target path (writing a doc that merely *mentions* a command is fine).
if [ -n "$path" ]; then
  has "$SECRETS" "$path" && deny "access to a secrets file ($path)"
  has "$HIDDEN"  "$path" && deny "hidden invariant tests are human-owned"
  case "$tool" in Edit|Write|MultiEdit|NotebookEdit)
    has "$OWNED" "$path" && deny "$path is owned by the factory CLI; change it through 'factory …' commands" ;;
  esac
fi

# Shell: check the command line.
if [ "$tool" = "Bash" ] && [ -n "$cmd" ]; then
  has '(\.env\b|id_rsa|id_ed25519|\.pem\b|credentials\.json|\.aws/|kubeconfig|\.netrc)' "$cmd" \
    && ! has '\.env\.(example|sample|template)' "$cmd" && deny "access to a secrets file"
  has "$HIDDEN" "$cmd" && deny "hidden invariant tests are human-owned (factory gates runs them)"
  has '(prod(uction)?[-_.]?(db|database|config|secrets)|--context[= ]prod|PROD_[A-Z_]*TOKEN)' "$cmd" && deny "production target"
  has '\bfactory\s+(approve|adjust|answer|rename|discard|hook|bind)\b' "$cmd" && deny "human steps are typed by the user in the chat (/factory-approve, /factory-adjust, /factory-answer, /factory-rename, /factory-discard)"
  has '\brm\s+(-[a-zA-Z]*[rR][a-zA-Z]*\s+)+([^ ]*/)?tmp(/|\s|$)' "$cmd" && deny "task folders are never deleted; the user discards a task with /factory-discard"
  has '(>|>>|\btee\b|sed\s+-i|\bmv\b|\bcp\b|\brm\b|\btruncate\b|python[0-9.]*\s+-c).*(state\.json|events\.jsonl|decisions\.md|baseline\.json|tmp/[^ ]*/(results|inputs)/|\.factory-sessions|\.factory-lock)' "$cmd" \
    && deny "factory records are written only by the factory CLI"
  has 'gh\s+pr\s+(merge|review\b.*--approve)' "$cmd" && deny "agents never approve or merge"
fi
exit 0
