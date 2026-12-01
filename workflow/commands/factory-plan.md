---
description: Turn any request, from two vague lines to a detailed spec, into a right-sized, reviewed plan with a one-screen brief, then stop for human approval. (Evolves /plan-with-review.)
argument-hint: [TASK_ID] <request text> [issue URL…] [file or screenshot paths…]
---

# /factory-plan

Produce `tmp/<TASK_ID>/plan.md`: a **Plan brief** on top, then the spec and a plan sized to the work.
Review it independently, then stop at the human gate. This command never writes product code.

Everything from `/plan-with-review` still holds: **we own the design**, **verify, don't trust**,
**analyze before applying**, **keep it boring and safe**, **preserve agreed decisions**, and
**leverage the right skills**.

**Never invent business functionality.** Every part of the plan must trace to the user's input,
the code, a rule, or a recorded answer. Anything else is an **assumption** and must appear in the brief.

## Inputs
| Input | Required | How it's used |
|---|---|---|
| **TASK_ID** | no | First argument, if it looks like an ID (`TASK-42`, `JIRA-123`, `loss-limit`). If none is given: use the issue key if there's an issue URL (`PROJ-123`, `gh-412`), else derive a short kebab slug from the request. Say which ID you chose. |
| **Request text** | yes, unless a material carries it | Split into input points `IN-n`. |
| **Issue URLs** (GitHub, Jira) | no | GitHub: `gh issue view <url> --comments`. Jira: the available Jira tool/MCP, else ask the user to paste it. Title, body, comments, acceptance criteria, linked images. |
| **Files** (PRD, SDD, spec, notes) | no | Read in full. |
| **Screenshots, designs, Figma links** | no | Look at each one; note what it shows (screens, states, text, data). |
| **Repo** | yes | `AGENTS.md`, `ai-rules/*.md`, the code, `.factory/config.json` (gates, hidden invariants). |
| **Your answers** | during PHASE 1 | Asked with AskUserQuestion; logged word for word. |

Everything the user provided besides the request text is a **material** `MAT-n` (see PHASE 0 step 3).

**Branches:** the factory doesn't touch git branches. Work on whatever is checked out; never create,
switch or rename branches.

## Outputs
| Where | What |
|---|---|
| `tmp/<TASK_ID>/plan.md` | §0 brief (rendered by the CLI), §1 input points + materials, §2 Definition of Ready + Q&A log, §3–§11 spec, plan, review dispositions |
| `tmp/<TASK_ID>/inputs/` | a copy of every material (fetched issues saved as `.md`) |
| `tmp/<TASK_ID>/decisions.md` | `D-A<n>` entries: each answer that settled a choice (agreed decisions, sticky) |
| `tmp/<TASK_ID>/reviews/plan/` | `claude_review_round<N>.md`, `codex_review_round<N>.md`, `combined_review_round<N>.md`, Codex prompts/logs/session |
| `tmp/<TASK_ID>/results/<NNN>-plan.json` | the brief as data (`~/.claude/factory/data-contract.md` → `plan`) |
| `state.json` / `events.jsonl` (CLI) | intake → clarifying → drafting → in_review → **awaiting_approval** |
| Terminal | the brief exactly as the CLI rendered it, and the next step |

## Protocol
Every state change goes through the CLI (`factory …`). Never edit `state.json` or `events.jsonl` by hand.
Human gates are typed by the user in this chat (`/factory-approve`, `/factory-adjust`) and recorded by a
hook; you can't run them, and you never need a second terminal.

**Partial use:** if the user hands you a plan that already exists (e.g. from an earlier session or a PRD)
and wants it reviewed rather than rewritten, use `factory import <TASK_ID> <file>` instead of PHASE 0–A,
then continue at PHASE B. With `--skip-review` it goes straight to the human gate with a 🟡 brief.

## PHASE 0 — Intake: how much do we know, and how big is it?
1. **Does the task exist already?** `factory status <TASK_ID> --json`. If it exists, **don't plan**.
   Show one short block: title, state, size, verdict and the brief's headline + confidence, last update.
   Then ask (AskUserQuestion) with the options that fit its state:
   - planning was interrupted (`intake`…`in_review`) → **continue planning** from where it stopped;
   - `awaiting_approval` → **approve it** (`/factory-approve <ID>`), **tweak it** (`/factory-adjust <ID> <what>`);
   - `approved`, nothing built → **tweak it** (needs `/factory-adjust`, clears the approval);
   - `implementing` / `done` → no re-planning; offer a **follow-up task** that references it;
   - always: **use a different ID** (typo, or a new task). Renaming or discarding the old task is the
     user's own step (`factory rename` / `factory discard`); never delete `tmp/<ID>/` yourself.
   Stop until they choose.
   New ID → `factory init <TASK_ID> --title "<title>"` (creates `tmp/<TASK_ID>/` and `decisions.md`, state `intake`).
2. Read the rules: `AGENTS.md` and every file in `ai-rules/`. Note rule IDs and which are `strict`.
3. **Materials.** Collect everything the user gave besides the request text: issue URLs, PRD/SDD/spec
   files, screenshots, designs. Fetch or read each one in full, save a copy (`factory material <ID> add …`,
   which stores it in `tmp/<TASK_ID>/inputs/`) and give it an ID `MAT-n`. For each, record in §1:
   - **what it covers** (goal, behaviour, UI, data, acceptance…),
   - **how detailed it is:** `detailed` (can be built from as is), `partial` (gaps: list them),
     `insufficient` (only intent), and
   - **conflicts** with the request, another material or the code. Each conflict becomes a question.
   A detailed PRD can make the whole request `detailed`. Don't re-ask what a material already answers.
   Cite it instead (`MAT-1 §4`).
4. Split the request **and the materials** into **input points** `IN-1…IN-n` (each distinct thing the
   user asked for or said; for materials, each requirement, e.g. `IN-7 (MAT-1 §3.2)`).
   They are tracked to the end, so the brief can say what was used, changed or not used.
5. Explore the code enough to judge scope. Then fill the **Definition of Ready** grid in the plan
   (`~/.claude/factory/templates/plan.md` §2): for each item (goal, actors, behaviour, edge cases, data touched, UI,
   non-functional, constraints, out of scope, acceptance) mark **given (IN-n / MAT-n) / inferred from
   code (cite it) / missing**.
6. Classify:
   - **Detail:** `detailed` (nothing important missing), `partial` (some gaps), `vague` (goal or scope unclear).
     Judge request + materials together.
   - **Size:** `S` (one phase, one session), `M` (2–6 phases), `L` (7+ phases, grouped into milestones).
     Size by the change, not the request length: two lines can be an L ("redesign the app").
7. `factory intake <TASK_ID> --detail <d> --size <s> --questions <n>`.

## PHASE 1 — Clarify, scaled to the gaps
- **detailed:** no questions. List what you inferred as assumptions for the brief. Go to PHASE A.
- **partial:** one round with **only** the missing items that change behaviour, data or scope.
  Every question has 2–4 options and a **recommended default**. Ask them together (AskUserQuestion).
- **vague:** first a **framing round**: the goal behind the request, what is in and out, what matters
  most. Then propose **2–3 scope options** (e.g. "minimal / recommended / full") with rough size.
  After the user picks one, run a detail round like *partial*.
- Max 3 rounds. If the user says "use your defaults", the defaults become **assumptions** (A-1…),
  not facts. Anything still unknown that blocks behaviour becomes a **blocking question** in the brief.
- Record every question and answer verbatim in the plan's **Q&A log**, and record each round with the CLI:
  write the round as JSON, `[{"id": "Q-1", "question": "…", "answer": "<verbatim>", "decision": "<what it
  settles>"}, {"id": "Q-2", …, "answer": "use your default", "default_used": true}]`, then
  `factory question-round <TASK_ID> --answers <file>`. After the last round:
  `factory clarified <TASK_ID> --rounds <n> --assumptions <n>`.
- **Answers become decisions.** For every answer with a `decision`, the CLI appends
  `D-A<n> · <decision> · source: Q-n ("<answer>") · round <r>` to `decisions.md`. These are the
  **Agreed decisions**: sticky for reviewers and for `/factory-run`. "Use your default" answers
  (`default_used: true`) are not decisions; they go to assumptions (A-n). §6 of the plan lists the `D-A`
  IDs; `decisions.md` holds the text. `decisions.md` is written only by the CLI (`question-round`, `decide`).

## PHASE A — Draft, sized to the work (use `~/.claude/factory/templates/plan.md`)
8. Spec: goal, behaviour (Gherkin where useful), **invariants** (I-1…), out of scope. Where a material
   already specifies something (a PRD flow, a screenshot's states), follow it and cite `MAT-n`.
   Deviating from a material is a decision for the user: ask, or list it as an assumption.
9. **Rules that apply:** table of rule IDs from `AGENTS.md`/`ai-rules` and where they bite. If the
   requested behaviour conflicts with a **strict** rule, don't plan around it silently: make it a
   blocking question (or a proposed exception) in the brief.
10. Plan body by size:
   - **S:** one phase with an ordered step checklist, tests to write first, how to verify.
   - **M:** phase table (depends on, change list, tests first, verify, done means). One phase = one
     session-sized unit that ends in one or more commits.
   - **L:** the same table, phases grouped into **milestones** (M1…). Each
     milestone leaves the app working. A human looks at the app at every milestone boundary.
11. Fill **Agreed decisions** (the `D-A` IDs from `decisions.md`), **Skills to leverage**, **Risks & open questions**.

## PHASE B — Self double-check
12. Re-read against the code: real files and types; every invariant has a test or check; every
    `IN-n` is mapped to a section or marked "not used: why"; every `MAT-n` is reflected or set aside
    with a reason; no phase touches more than it lists.
13. `factory plan-written <TASK_ID>`.

## PHASE C–F — Independent review rounds: S = 1 round, M/L = 2 rounds, two reviewers each
Agents (shipped in `workflow/agents/`): `factory-claude-reviewer` and `factory-codex-reviewer`, `MODE=plan`,
`OUT_DIR=tmp/<TASK_ID>/reviews/plan/`, plus `TASK_ID`, `ROUND`, `PLAN`, and `RULES` (rule IDs, strict marked).

14. **Round 1:** spawn both reviewers **in parallel**. They don't see each other's output or your reasoning,
    only the plan, the materials in `inputs/`, the code and the rules.
15. **Triage (you, not a subagent):** verify each finding against the code, de-duplicate across reviewers,
    and mark it **Accept / Scope-down / Reject** with a one-line reason. A finding that contradicts a
    `D-A` agreed decision is **not** applied: keep the decision and list the finding in the brief as
    "worth a look". Write `combined_review_round1.md` (Critical / Should / Nice / Rejected with reasons),
    apply the accepted ones to `plan.md`, and add the rows to §11.
16. **Round 2 (M/L only):** both reviewers again with `ROUND=2` and `PREVIOUS` = §11. Codex **resumes the
    same session** as round 1 (so it remembers its findings), and Claude runs as a fresh reviewer. Triage the
    same way → `combined_review_round2.md`, apply, update §11, re-run the PHASE B checks on what changed.
17. **Codex missing or failed** (`CODEX_UNAVAILABLE` / `CODEX_NO_REVIEW`): run `factory-claude-reviewer`
    a second time with the instruction "be adversarial: look for what a first reviewer would miss",
    write it as `claude2_review_round<N>.md`, and say "Codex unavailable" in the brief's Reviews line.

## PHASE G — The Plan brief, then the human gate
18. Write §0 **Plan brief** at the top of `plan.md` (format in the template). It must let the user
    decide in one minute whether to start, or what to read. Verdict rules:
    - 🔴 **Not ready**: any blocking question, unresolved strict-rule conflict, or a scope the user
      hasn't chosen. Approval is refused by the CLI.
    - 🟡 **Check first**: assumptions that change user-visible behaviour or data, security flags,
      proposed rule exceptions, a rejected review finding a human may disagree with, or the plan relies
      on a material marked `insufficient` or departs from one. The brief lists exactly which sections to read.
    - 🟢 **Start now**: none of the above.
19. Write the brief as JSON (`plan` result, see `~/.claude/factory/data-contract.md`, including `materials`) and run
    `factory report <TASK_ID> plan --file <tmp json>`. The CLI validates it, stores it as
    `results/<NNN>-plan.json`, renders §0 of `plan.md` from it and prints it. Print exactly that, so
    the terminal, the file and any dashboard show the same thing. Then
    `factory plan-reviewed <TASK_ID> --verdict <green|yellow|red>`.
    End with: *"To start, type `/factory-approve <TASK_ID>`. To change something, type
    `/factory-adjust <TASK_ID> <what to change>` or just tell me."*
20. **Stop.** Do not approve on the user's behalf, and do not start `/factory-run`.
    If the user asks for changes in plain words, ask them to confirm with `/factory-adjust` (so the
    adjustment is recorded); then update the plan, re-run PHASE B and the brief, and keep the old brief
    in the Q&A log (plan churn is a quality signal).
