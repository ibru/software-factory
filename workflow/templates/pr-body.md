## <TASK_ID> · <P01–P03 | M1> — <title>

> Agent-assisted change. **Author of record:** @<plan approver>. Plan approved <date> (brief verdict 🟢/🟡). Trail: `tmp/<TASK_ID>/` (archived at `~/.factory/archive/<repo>/<TASK_ID>/`)

### What
<3–6 lines, plain language>

### How
<3–6 lines: approach, key files, why this shape>

### Why
<link to plan goal; what it enables>

### Invariants and rules touched
| ID | What | Protected by / status |
|---|---|---|
| I-1 | Closing a position is never blocked | `test_close_never_blocked`, hidden invariants ✅ |
| R-ARCH-1 | Domain has no framework imports | `rules` gate ✅ |
| R-STY-3 | … | deviated, approved: D-4 |

### Evidence
| Gate | Result |
|---|---|
| tests | ✅ 48 passed |
| lint | ✅ |
| secrets (gitleaks) | ✅ none |
| sast (semgrep) | ✅ 0 findings |
| deps (osv-scanner) | ✅ 0 known vulns |
| rules | ✅ |
| hidden invariants | ✅ |

<screenshots / log excerpts from evidence/>

### Deviations from the approved plan
- D-3: … (why), or "none"

### Reviews
Round 1: 9 findings → 6 accepted, 1 scoped down, 2 rejected. Round 2: 2 findings → 2 accepted.
Rejected, and worth a second look: …

### Commits
- `a1b2c3d` TASK-42 P01: loss calculation
- `d4e5f6a` TASK-42 P02: limit check in order path
- `9f8e7d6` (human, no factory trailer): tweak error message

### Where to look hardest
1. `orders/validate.py:35-60`: close-vs-open detection (I-1)
