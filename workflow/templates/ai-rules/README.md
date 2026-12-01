# ai-rules/ — project rules the factory reads

Every project keeps `AGENTS.md` (overview, commands, domain notes) and an `ai-rules/` folder with one
markdown file per area (`architecture.md`, `testing.md`, `security.md`, `style.md`…). `/factory-plan`,
`/factory-run` and both reviewers read all of them. Give every rule an ID so plans, reviews and
decisions can cite it.

```markdown
## R-ARCH-1 — Domain logic has no framework imports
severity: strict          # strict = never violated without a human's OK; default = may deviate with a recorded reason
applies-to: src/domain/**
check: semgrep --config ai-rules/checks/no-framework-in-domain.yml --error   # optional; becomes part of the `rules` gate
Why: keeps the domain testable without the web stack.
Example: ✅ `from domain.money import Money`  ❌ `from fastapi import Depends`
```

- **strict:** a violation is a stop condition (`factory block --reason rule`). If the human agrees,
  it is recorded as an exception (`rule_exception` event) and listed in the summary and PR.
- **default:** the agent may deviate, but records why (`factory decide`). Deviations show in the brief
  and the summary, and `/factory-retro` counts them (a rule that is always deviated from needs rewriting).
- **check:** if a machine can verify the rule, say how. `factory rules-check` runs every `check:` line.
