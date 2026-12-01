# Installing the software factory

How to bring the factory onto a new machine and into a project. Written for **people and for AI agents**:
every step is a command you can run as is, followed by a check. If you are an agent doing the install,
read *Rules for agents installing this* first.

The factory is self-contained in this `workflow/` folder. Besides the tools under *Prerequisites*, it needs
nothing else on the machine: no other agents, slash commands or wrapper scripts.

> **Status:** the CLI implements everything the commands use (`CLI-NOTES.md` records how each item was done).
> `factory install` automates parts 2–3. The manual steps below do the same thing by hand.

---

## 0. Rules for agents installing this

- **Show the plan first, then act.** List every file you will create or change in `~/.claude/` and wait for
  the user's OK.
- **Never overwrite the user's files.** If `~/.claude/commands/factory-*.md` or `~/.claude/agents/factory-*.md`
  already exist and differ, show the diff and ask. Everything the factory installs is prefixed `factory-` or
  lives under `~/.claude/factory/`, so it doesn't collide with other commands or agents.
- **Merge `settings.json`, never replace it.** Back it up first. Add the factory hooks next to existing ones.
- **Don't install system packages without asking** (`brew install …`). Report what is missing and what that
  disables (table in part 1).
- **Finish with the checks in part 5** and report each result.

---

## 1. Prerequisites

| Tool | Needed for | Required? | Check | Install (macOS) |
|---|---|---|---|---|
| Claude Code | running the commands | **yes** | `claude --version` | see claude.com/claude-code |
| Python ≥ 3.9 | the `factory` CLI (standard library only) | **yes** | `python3 --version` | `brew install python` |
| git | commits, trailers, gates | **yes** | `git --version` | `xcode-select --install` |
| jq | the guard hook | **yes** | `jq --version` | `brew install jq` |
| gitleaks | `secrets` gate; can't be skipped | **yes** (phases can't finish without it) | `gitleaks version` | `brew install gitleaks` |
| semgrep | `sast` gate | recommended; can be set to *skip if missing* per repo | `semgrep --version` | `brew install semgrep` |
| osv-scanner | `deps` gate | recommended; can be set to *skip if missing* per repo | `osv-scanner --version` | `brew install osv-scanner` |
| Codex CLI | second reviewer (plan and code reviews) | optional; without it a second Claude reviewer is used and the brief says so | `codex --version` and `codex login status` | `npm i -g @openai/codex`, then `codex login` |
| GitHub CLI | issue URLs as `/factory-plan` input; `/factory-pr` | optional | `gh auth status` | `brew install gh`, then `gh auth login` |

Jira issue URLs are read through whatever Jira tool or MCP server the Claude Code session has. Without one,
the agent asks you to paste the issue.

---

## 2. Install on the machine (once)

**Automated (recommended):**

```bash
workflow/bin/factory install --dry-run     # shows every file (new / unchanged / differs) and the settings merge
workflow/bin/factory install               # copies, merges settings.json (backup kept), checks dependencies
```

It follows the rules in part 0: files that differ from yours are **kept** and listed, and `--force` overwrites
them; `settings.json` is merged, never replaced; missing tools are reported, never installed. Options:
`--claude-dir` (default `~/.claude`) and `--bin-dir` for the CLI (default `~/.local/bin`). That covers parts
2 and 3; continue with part 4.

**By hand:** from the folder that contains `workflow/`:

```bash
SRC="$PWD/workflow"          # adjust if you are elsewhere
mkdir -p ~/.claude/commands ~/.claude/agents ~/.claude/factory/hooks ~/.local/bin

# 1. The CLI
cp "$SRC/bin/factory" ~/.local/bin/factory && chmod +x ~/.local/bin/factory
#    make sure ~/.local/bin is on PATH (zsh):
grep -q '.local/bin' ~/.zshrc || echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc

# 2. Slash commands and agents
cp "$SRC"/commands/factory-*.md ~/.claude/commands/
cp "$SRC"/agents/factory-*.md   ~/.claude/agents/

# 3. Templates, protocol and data contract (the commands read them from here)
cp -R "$SRC/templates" ~/.claude/factory/
cp "$SRC/factory.workflow.yaml" "$SRC/data-contract.md" ~/.claude/factory/

# 4. Hooks
cp "$SRC"/hooks/*.sh ~/.claude/factory/hooks/ && chmod +x ~/.claude/factory/hooks/*.sh
```

Installed layout:

```
~/.local/bin/factory                     the CLI
~/.claude/commands/factory-*.md          /factory-plan, -run, -status, -pr, -retro, -approve, -adjust, -answer, -rename, -discard
~/.claude/agents/factory-*-reviewer.md   factory-claude-reviewer, factory-codex-reviewer
~/.claude/factory/templates/             plan.md, checkpoint.md, pr-body.md, retro-report.md, config.json, ai-rules/
~/.claude/factory/data-contract.md       JSON formats of results, state and events
~/.claude/factory/factory.workflow.yaml  the protocol in readable form
~/.claude/factory/hooks/                 factory_hook.sh, guard.sh
~/.factory/                              created by the CLI: task index, sessions outside tasks, archive
```

---

## 3. Register the hooks (merge into `~/.claude/settings.json`)

The hooks are **global**: they work in every repo with no per-project init. In a repo with no active task
they only run the guard and write a one-line session log. They do nothing if `factory` isn't on `PATH`.

```bash
S=~/.claude/settings.json
[ -f "$S" ] || echo '{}' > "$S"
cp "$S" "$S.bak.$(date +%Y%m%d%H%M%S)"
jq -s '
  .[0] as $mine | .[1] as $f
  | $mine
  | .cleanupPeriodDays = ([($mine.cleanupPeriodDays // 0), $f.cleanupPeriodDays] | max)
  | .hooks = reduce ($f.hooks | keys[]) as $k (($mine.hooks // {});
      .[$k] = ((.[$k] // []) + [$f.hooks[$k][] | select(tostring | test("claude/factory/hooks")) ] | unique))
' "$S" "$SRC/hooks/settings.json" > "$S.tmp" && mv "$S.tmp" "$S"
```

This adds the factory's entries for `UserPromptSubmit`, `SessionStart`, `Stop`, `SessionEnd`, `PreCompact`,
`PostToolUse` and `PreToolUse`, keeps all your existing hooks, and keeps Claude Code transcripts for 365 days
(`cleanupPeriodDays`) so `/factory-retro` can read them. Running it twice is safe.

What each hook does:

| Hook | Script | Does |
|---|---|---|
| UserPromptSubmit | `factory_hook.sh prompt` | records the human steps you type (`/factory-approve`, `/factory-adjust`, `/factory-answer`, `/factory-rename`, `/factory-discard`); binds the session to the task you name |
| SessionStart | `factory_hook.sh session-start` | tells a new or compacted session which task is in flight and the exact next action |
| Stop | `factory_hook.sh stop` | won't let a turn end with a stale checkpoint during implementation |
| SessionEnd, PreCompact, PostToolUse | `factory_hook.sh log …` | metadata events for the audit trail and the retro (no prompt text) |
| PreToolUse | `guard.sh` | denies reading secrets or hidden invariant tests, production targets, writing CLI-owned files, running human-only commands, merging PRs |

Restart Claude Code after changing `settings.json`.

---

## 4. Set up each project (once per repo)

| What | Required? | How |
|---|---|---|
| `tmp/` in `.gitignore` | **yes** | `grep -qx 'tmp/' .gitignore \|\| echo 'tmp/' >> .gitignore`. Task folders live in `tmp/<TASK_ID>/` and are never committed. |
| `AGENTS.md` | **yes** | What the project is, how to run tests and lint, domain notes. |
| `ai-rules/*.md` | recommended | Your rules with IDs and `severity: strict \| default`, optionally a `check:` line. Format: `~/.claude/factory/templates/ai-rules/README.md`. |
| `.factory/config.json` | recommended | Copy `~/.claude/factory/templates/config.json`. Set the `tests` and `lint` commands (defaults are `make test` / `make lint`). Set `sast` / `deps` to `"if_missing": "skip"` if those scanners aren't installed. `secrets` can't be skipped. |
| `.factory/invariants/` | optional | Tests you own that the agent can't read; the `hidden_invariants` gate runs them and reports pass or fail only. Set their command in `config.json`. |

Branches are up to you. The factory works on whatever branch is checked out and never creates or switches
branches. Uncommitted changes of yours may stay in the tree: the agent commits only its own changes.

---

## 5. Check the install

```bash
factory --help                                  # CLI on PATH
ls ~/.claude/commands/factory-*.md | wc -l      # 10
ls ~/.claude/agents/factory-*.md | wc -l        # 2
jq '.hooks | keys' ~/.claude/settings.json      # includes the 7 hook events
echo '{"tool_name":"Read","tool_input":{"file_path":".env"}}' | ~/.claude/factory/hooks/guard.sh; echo "exit $?"   # FACTORY GUARD … exit 2
```

Optional: the CLI's own tests (synthetic repo, no network, ~20 s):

```bash
cd "$SRC" && python3 -m unittest discover -s tests -v
```

Then a first task in a real repo, in Claude Code:

```text
/factory-status                                  # "no tasks" — the commands are found
/factory-plan "rename the 'Save' button to 'Save draft'"
```

---

## 6. Update and uninstall

**Update:** `factory install --dry-run` from a newer `workflow/` folder, review what differs, then `factory install --force`. (By hand: repeat part 2; part 3 only if `hooks/settings.json` changed.)
Tasks already in progress keep working: task folders are versioned (`schema: factory.*/v1`).

**Uninstall:**
```bash
rm ~/.local/bin/factory ~/.claude/commands/factory-*.md ~/.claude/agents/factory-*.md
rm -r ~/.claude/factory
# remove the factory hook entries from settings.json (or restore the .bak copy):
jq '.hooks |= (with_entries(.value |= map(select(tostring | test("claude/factory/hooks") | not))) | with_entries(select(.value | length > 0)))' \
  ~/.claude/settings.json > ~/.claude/settings.json.tmp && mv ~/.claude/settings.json.tmp ~/.claude/settings.json
```
`~/.factory/` (index and archive) and the `tmp/<TASK_ID>/` folders in your repos stay. Delete them yourself
if you don't want the history.
