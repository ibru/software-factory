# <TASK_ID> — <title>

**State:** drafting · **Size:** S | M | L · **Detail at intake:** detailed | partial | vague
**Approval:** recorded in `state.json` (approver, time, plan sha256) when the user types `/factory-approve`

## 0. Plan brief (read this first; the rest is reference)

Rendered by `factory report <TASK_ID> plan --file brief.json` from the structured brief (see
`data-contract.md` → `plan`). Don't edit between the markers; change the JSON and report again.

<!-- factory:brief:start -->
<!-- factory:brief:end -->

## 1. Materials and input points (traceability)
### Materials (everything provided besides the request text; copies in `inputs/`)
| ID | Kind | Source | Covers | Detail | Conflicts / gaps | Used |
|---|---|---|---|---|---|---|
| MAT-1 | PRD | `docs/loss-limit-prd.md` | goal, behaviour, acceptance | detailed | — | §3, P01–P03 |
| MAT-2 | issue | github.com/acme/risk/issues/412 | goal, 2 edge cases | partial | says "warn", PRD says "reject" → Q-1 | §3 |
| MAT-3 | screenshot | `inputs/3-rejection-dialog.png` | rejection message UI | partial | no error state shown | §3 (A-3) |

### Input points
| ID | What you asked / said | Where in the plan | Status |
|---|---|---|---|
| IN-1 | "block orders past the daily loss limit" | §3, P02 | used |
| IN-4 | "and a PDF export" | — | not used: out of scope (Q-2) |
| IN-7 | MAT-1 §3.2 "closing orders always allowed" | §4 I-1 | used |

## 2. Definition of Ready
| Item | Given / inferred / missing | Source |
|---|---|---|
| Goal | given | IN-1 |
| Actors | inferred | `orders/models.py:12` (Trader) |
| Behaviour · Edge cases · Data touched · UI · Non-functional · Constraints · Out of scope · Acceptance | … | … |

### Q&A log
Round 1 (2026-12-03): Q-1 … → answer (verbatim) · Q-2 … → "use your default" → becomes A-2.

## 3. Behaviour
```gherkin
Scenario: order rejected once the daily loss limit is reached
  Given a trader with a daily loss limit of 1,000
  And realised + unrealised loss today of 1,000
  When they submit an order that opens or increases a position
  Then the order is rejected with reason "daily-loss-limit"
```

## 4. Invariants (must stay true; breaking one is a stop condition)
| ID | Invariant | Protected by |
|---|---|---|
| I-1 | Closing or reducing a position is never rejected by this check | `test_close_never_blocked`, hidden invariants |

## 5. Rules that apply (from `AGENTS.md` and `ai-rules/`)
| Rule | Strict? | Where it bites | Plan |
|---|---|---|---|
| R-ARCH-1 Domain logic has no framework imports | strict | `risk/loss.py` | pure module |
| R-STY-3 … | default | … | deviate: why (needs your OK) |

## 6. Agreed decisions (sticky; reviews may not silently overturn these)
Full text in `decisions.md` (one `D-A<n>` per answer that settled a choice).
- D-A1 (Q-1): closing and reducing orders are exempt from the check

## 7. Current state
Relevant files, types and seams (with paths). Scenarios the change must keep supporting.

## 8. Plan
**S — steps:**
1. [ ] Write `test_…` · 2. [ ] Implement … · 3. [ ] Verify by …

**M / L — phases** (one phase = one session-sized unit ending in ≥ 1 commit; L groups phases into milestones, each leaving the app working):

| Milestone | # | Phase | Depends on | Change list | Tests first | Verify | Done means |
|---|---|---|---|---|---|---|---|
| M1 | P01 | Loss calculation | — | `risk/loss.py` (new) | `test_loss_*` | unit tests | realised+unrealised per trader/day |
| M1 | P02 | Limit check in order path | P01 | `orders/validate.py` | `test_limit_*`, I-1 | unit + integration | §3 holds; I-1 green |

## 9. Skills to leverage
| Area | Skill | Why |
|---|---|---|

## 10. Risks & open questions
-

## 11. Design review — analysis & resolutions
| Round | Finding | Verdict | Resolution |
|---|---|---|---|
