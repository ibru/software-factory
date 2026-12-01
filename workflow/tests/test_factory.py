"""End-to-end tests for the factory CLI and hooks on a synthetic repo.

The test plays both sides:
- the *agent*: runs `factory …` with no TTY, exactly like Claude Code's Bash tool;
- the *human*: types /factory-approve, /factory-adjust, /factory-answer in the chat, which reach the
  CLI only through the UserPromptSubmit hook (`factory hook prompt` with the hook's JSON payload).

Run:  python3 -m unittest discover -s tests -v      (from workflow/)
"""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

WF = Path(__file__).resolve().parents[1]
BIN = WF / "bin"
GUARD = WF / "hooks" / "guard.sh"

RISK_V0 = '''from decimal import Decimal


def daily_loss(realised, unrealised):
    return Decimal(str(realised)) + Decimal(str(unrealised))
'''
TEST_V0 = '''import unittest
import risk


class TestLoss(unittest.TestCase):
    def test_loss(self):
        self.assertEqual(str(risk.daily_loss(1.1, 2.2)), "3.3")
'''
INVARIANTS = '''# Human-owned invariant check. The implementing agent never sees this file.
import sys
sys.path.insert(0, ".")
import risk

allow = getattr(risk, "allow_order", None)
if allow is not None:
    # I-1: closing or reducing a position is never rejected
    assert allow(side="close", loss=5000, limit=1000), "I-1 violated: close was blocked"
print("invariants ok")
'''
RULES = '''# Architecture rules

## R-ARCH-1 — Risk logic makes no network calls
severity: strict
check: ! grep -q "import requests" risk.py
Why: risk checks must be deterministic and fast.
'''
CONFIG = {
    "gates": {
        "tests": {"cmd": "python3 -m unittest -q"},
        "lint": {"cmd": "python3 -m py_compile risk.py"},
        "secrets": {"cmd": "! git grep -nE 'AKIA[0-9A-Z]{16}' -- . ':(exclude)tmp'"},
        "sast": {"if_missing": "skip"},
        "deps": {"if_missing": "skip"},
    },
    "hidden_invariants": {"cmd": "python3 .factory/invariants/check_invariants.py"},
    "milestone_pause": True,
}

PLAN_M = '''# TASK-42 — Max daily loss check

<!-- factory:brief:start -->
<!-- factory:brief:end -->

## 4. Invariants
| ID | Invariant | Protected by |
|---|---|---|
| I-1 | Closing a position is never rejected | test_close_never_blocked, hidden invariants |

## 8. Plan
| # | Phase | Depends on | Change list | Tests first | Verify | Done means |
|---|---|---|---|---|---|---|
| P01 | Loss calculation | — | `risk.py` | test_loss_* | unit | realised+unrealised |
| P02 | Limit check in order path | P01 | `risk.py` | test_limit_*, I-1 | unit | scenario holds, I-1 green |
| P03 | Audit line for rejections | P02 | `risk.py` | test_audit_* | unit | rejection logged |
'''

BRIEF_YELLOW = {
    "verdict": "yellow", "verdict_reason": "A-2 changes when rejection kicks in.",
    "what_you_get": "Orders that open or increase a position are rejected once today's loss reaches the limit.",
    "confidence": {"behaviour": "high", "data": "medium"},
    "must_look_at": [{"ref": "A-2", "why": "unrealised loss uses mid price", "section": "§3"}],
    "input_points": [{"id": "IN-1", "text": "max daily loss check", "status": "used"},
                     {"id": "IN-2", "text": "PDF report", "status": "not_used", "why": "out of scope (Q-2)"}],
    "assumptions": [{"id": "A-2", "text": "unrealised loss uses mid price", "changes_behaviour": True}],
    "open_questions": [], "security": [{"area": "data", "note": "reads trader P&L", "severity": "info"}],
    "rules": {"apply": ["R-ARCH-1"], "conflicts": [], "deviations_proposed": []},
    "reviews": {"rounds": 2, "findings": 5, "accepted": 4, "scoped": 0, "rejected": 1},
    "risks": ["close-vs-open detection (I-1)"],
}

BRIEF_GREEN = {
    "verdict": "green", "what_you_get": "Loss shows 2 decimals.", "must_look_at": [], "assumptions": [],
    "open_questions": [], "security": [], "rules": {"apply": ["R-ARCH-1"]}, "reviews": {"rounds": 1},
    "risks": [],
}


class Repo:
    """A throwaway git repo with the factory installed, plus helpers to act as agent or human."""

    def __init__(self, base, name="order-risk"):
        self.base = Path(base)
        self.root = self.base / name
        self.home = self.base / "factory-home"
        self.root.mkdir(parents=True)
        self.env = {**os.environ, "PATH": f"{BIN}:{os.environ['PATH']}", "FACTORY_HOME": str(self.home)}
        self.env.pop("FACTORY_CLAUDE_SESSION", None)
        self.sh("git init -q -b main && git config user.name 'Test Human' && git config user.email t@example.com")
        self.write("risk.py", RISK_V0)
        self.write("test_risk.py", TEST_V0)
        self.write("AGENTS.md", "# order-risk\nToy order risk service. Tests: python3 -m unittest\n")
        self.write("ai-rules/architecture.md", RULES)
        self.write(".factory/config.json", json.dumps(CONFIG, indent=2))
        self.write(".factory/invariants/check_invariants.py", INVARIANTS)
        self.write(".gitignore", "tmp/\n__pycache__/\n")
        self.sh("git add -A && git commit -q -m 'initial'")

    # ── plumbing ──
    def sh(self, cmd, cwd=None):
        r = subprocess.run(cmd, shell=True, cwd=cwd or self.root, env=self.env, capture_output=True, text=True)
        assert r.returncode == 0, f"{cmd}\n{r.stdout}\n{r.stderr}"
        return r.stdout

    def write(self, rel, text, cwd=None):
        p = Path(cwd or self.root) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def run(self, *args, cwd=None, stdin=None, env=None):
        return subprocess.run(["factory", *args], cwd=cwd or self.root, env={**self.env, **(env or {})},
                              input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL,
                              capture_output=True, text=True)

    # ── the agent ──
    def agent(self, *args, cwd=None):
        r = self.run(*args, cwd=cwd)
        assert r.returncode == 0, f"factory {' '.join(args)} failed:\n{r.stdout}\n{r.stderr}"
        return r.stdout

    def refused(self, *args, contains=None, cwd=None):
        r = self.run(*args, cwd=cwd)
        assert r.returncode != 0, f"factory {' '.join(args)} should have been refused:\n{r.stdout}"
        if contains:
            assert contains in r.stderr, f"expected '{contains}' in:\n{r.stderr}"
        return r.stderr

    # ── the human, via the UserPromptSubmit hook ──
    def hook(self, kind, payload, *extra, cwd=None):
        payload = {"cwd": str(cwd or self.root), "transcript_path": "/transcripts/x.jsonl", **payload}
        return self.run("hook", kind, *extra, stdin=json.dumps(payload), cwd=cwd)

    def human(self, prompt, session="s-human", cwd=None, expect_ok=True):
        r = self.hook("prompt", {"session_id": session, "prompt": prompt}, cwd=cwd)
        if expect_ok:
            assert r.returncode == 0, f"human prompt '{prompt}' was not accepted:\n{r.stderr}"
        return r

    def commit(self, t, msg, *paths, cwd=None):
        """The agent stages only its own files, then commits through the CLI."""
        self.sh("git add -- " + " ".join(paths), cwd=cwd)
        return self.agent("commit", t, "-m", msg, cwd=cwd)

    def plan_reviews(self, t, n, reviewers=("claude", "codex"), cwd=None):
        for who in (*reviewers, "combined"):
            self.write(f"tmp/{t}/reviews/plan/{who}_review_round{n}.md", f"{who} plan review round {n}", cwd=cwd)

    # ── reading ──
    def tdir(self, t, cwd=None):
        return Path(cwd or self.root) / "tmp" / t

    def state(self, t, cwd=None):
        return json.loads((self.tdir(t, cwd) / "state.json").read_text())

    def events(self, t, cwd=None):
        return [json.loads(x) for x in (self.tdir(t, cwd) / "events.jsonl").read_text().splitlines()]

    # ── typical agent sequences ──
    def plan(self, t, plan_text, brief, detail="partial", size="M", rounds=2, cwd=None):
        self.agent("init", t, "--title", plan_text.splitlines()[0].split("— ")[-1], cwd=cwd)
        q = 0 if detail == "detailed" else 3
        self.agent("intake", t, "--detail", detail, "--size", size, "--questions", str(q), cwd=cwd)
        if detail != "detailed":
            self.agent("question-round", t, "--asked", "3", cwd=cwd)
            self.agent("clarified", t, "--assumptions", "1", cwd=cwd)
        self.write(f"tmp/{t}/plan.md", plan_text, cwd=cwd)
        self.agent("plan-written", t, cwd=cwd)
        for n in range(1, rounds + 1):
            self.plan_reviews(t, n, cwd=cwd)
        bf = self.write(f"tmp/{t}/brief.json", json.dumps(brief), cwd=cwd)
        out = self.agent("report", t, "plan", "--file", str(bf), cwd=cwd)
        self.agent("plan-reviewed", t, "--verdict", brief["verdict"], cwd=cwd)
        return out

    def drive_phase(self, t, p, files, rounds=2, cwd=None, gates_expect_green=True):
        self.agent("start-phase", t, p, cwd=cwd)
        for rel, text in files.items():
            self.write(rel, text, cwd=cwd)
        self.commit(t, f"{p} implementation", *files, cwd=cwd)
        ss = self.state(t, cwd)["current"]["session"]
        self.write(f"tmp/{t}/{ss}/implementation-notes.md", "notes", cwd=cwd)
        self.agent("checkpoint", t, "built | next: review round 1", cwd=cwd)
        self.agent("step", t, "review_r1", cwd=cwd)
        self.reviews(t, ss, 1, cwd)
        self.agent("step", t, "fixing", cwd=cwd)
        if rounds == 2:
            self.agent("checkpoint", t, "fixed r1 | next: review round 2", cwd=cwd)
            self.agent("step", t, "review_r2", cwd=cwd)
            self.reviews(t, ss, 2, cwd)
        self.agent("step", t, "gates", cwd=cwd)
        out = self.agent("gates", t, cwd=cwd)
        if gates_expect_green:
            assert "GREEN" in out, out
            self.agent("step", t, "done", cwd=cwd)
        return out

    def reviews(self, t, ss, n, cwd=None):
        for who in ("claude", "codex", "combined"):
            self.write(f"tmp/{t}/{ss}/{who}_review_round{n}.md", f"{who} r{n}", cwd=cwd)


def risk_v(n, block_close=False, key=False, requests=False):
    """Successive versions of risk.py the 'agent' writes."""
    code = RISK_V0
    if requests:
        code = "import requests  # noqa\n" + code
    if n >= 2:
        close = "" if block_close else '    if side == "close":\n        return True\n'
        code += f'''

def allow_order(side, loss, limit):
{close}    return loss < limit
'''
    if n >= 3:
        code += '''

def audit_line(trader, loss, limit):
    return f"rejected {trader} loss={loss} limit={limit}"
'''
    if key:
        code += '\nAWS_KEY = "AKIAABCDEFGHIJKLMNOP"\n'
    return code


TEST_V2 = TEST_V0 + '''
    def test_limit(self):
        self.assertFalse(risk.allow_order("open", 1000, 1000))
'''


class FactoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="factory-test-")
        self.r = Repo(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ─────────────────────────────────────────────────────────────
    def test_01_full_cycle_medium_task(self):
        """Partial request → 1 question round → M plan → 🟡 brief → human approval in chat → 3 phases
        with a killed session, red gates, a business-rule block → finish → follow-up → PR → archive → audit."""
        r, T = self.r, "TASK-42"
        # the user types the slash command; the hook binds this Claude session to the task-to-be
        r.human('/factory-plan "add a max daily loss check" TASK-42', session="s1")

        brief = r.plan(T, PLAN_M, BRIEF_YELLOW)
        self.assertIn("🟡 CHECK FIRST", brief)
        self.assertIn("IN-2", brief)                                   # "not used" input is visible
        st = r.state(T)
        self.assertEqual((st["state"], st["size"], st["detail"], len(st["phases"])),
                         ("awaiting_approval", "M", "partial", 3))
        self.assertIn("s1", st["claude_sessions"])                     # bound before the task existed
        self.assertIn("🟡 CHECK FIRST", (r.tdir(T) / "plan.md").read_text())   # brief rendered into plan.md

        # the agent cannot approve; the human can, by typing in the chat
        r.refused("approve", T, contains="human step")
        r.human("/factory-approve TASK-42", session="s1")
        st = r.state(T)
        self.assertEqual(st["state"], "approved")
        self.assertEqual(st["approved"]["by"], "Test Human")
        approve_ev = [e for e in r.events(T) if e["type"] == "approve"][0]
        self.assertEqual((approve_ev["actor"]["type"], approve_ev["actor"]["via"]), ("human", "hook"))

        # dependencies are enforced
        r.refused("start-phase", T, "P02", contains="depends on P01")

        # P01 — straight through
        r.agent("start-phase", T, "P01")
        r.refused("step", T, "review_r1", contains="implementation-notes")
        r.write("tmp/TASK-42/P01-S1/implementation-notes.md", "notes")
        r.refused("step", T, "review_r1", contains="no commits")
        r.write("test_risk.py", TEST_V0 + "\n")
        r.refused("commit", T, "-m", "loss calculation", contains="nothing staged")
        r.commit(T, "loss calculation", "test_risk.py")
        r.agent("checkpoint", T, "loss calc done | next: review r1")
        r.agent("step", T, "review_r1")
        r.refused("step", T, "fixing", contains="review round 1")
        r.reviews(T, "P01-S1", 1)
        r.agent("step", T, "fixing")
        r.agent("checkpoint", T, "nothing to fix | next: r2")
        r.agent("step", T, "review_r2")
        r.reviews(T, "P01-S1", 2)
        r.agent("step", T, "gates")
        out = r.agent("gates", T)
        self.assertIn("GREEN", out)
        self.assertIn("skipped", out)                                  # sast/deps not installed → visibly skipped
        self.assertFalse((r.tdir(T) / "P01-S1/evidence/gate-hidden_invariants.log").exists())  # hidden stays hidden
        r.agent("step", T, "done")

        # editing the plan after approval is caught
        plan = r.tdir(T) / "plan.md"
        original = plan.read_text()
        plan.write_text(original + "\nsneaky edit\n")
        r.refused("start-phase", T, "P02", contains="changed after approval")
        plan.write_text(original)

        # P02 — implement (with a leaked key and a broken invariant), then the session dies
        r.agent("start-phase", T, "P02")
        r.write("risk.py", risk_v(2, block_close=True, key=True))
        r.write("test_risk.py", TEST_V2)
        r.commit(T, "limit check", "risk.py", "test_risk.py")
        r.write("tmp/TASK-42/P02-S1/implementation-notes.md", "notes")
        r.agent("checkpoint", T, "limit check committed | next: review round 1 for P02")
        # ── session killed here. A fresh Claude session starts: the hook tells it where things are.
        out = r.hook("session-start", {"session_id": "s2", "source": "startup"}).stdout
        self.assertIn("TASK-42", out)
        self.assertIn("next: review round 1 for P02", out)
        r.human("/factory-run TASK-42", session="s2")                  # binds s2 to the task
        out = r.agent("resume", T)
        self.assertIn("P02-S2", out)
        self.assertIn("next: review round 1 for P02", out)
        # the Stop hook: fresh session → fine; stale → blocks; never loops
        self.assertEqual(r.hook("stop", {"session_id": "s2"}).returncode, 0)
        time.sleep(1.1)
        stale = subprocess.run(["factory", "hook", "stop"], cwd=r.root, capture_output=True, text=True,
                               input=json.dumps({"session_id": "s2", "cwd": str(r.root)}),
                               env={**r.env, "FACTORY_CHECKPOINT_MAX_AGE": "0"})
        self.assertEqual(stale.returncode, 2)
        self.assertIn("checkpoint", stale.stderr)
        again = r.hook("stop", {"session_id": "s2", "stop_hook_active": True})
        self.assertEqual(again.returncode, 0)

        r.agent("checkpoint", T, "resumed | next: review r1")
        r.agent("step", T, "review_r1")
        r.reviews(T, "P02-S2", 1)
        r.agent("step", T, "fixing")
        r.agent("checkpoint", T, "r1 fixed | next: r2")
        r.agent("step", T, "review_r2")
        r.reviews(T, "P02-S2", 2)
        r.agent("step", T, "gates")
        out = r.agent("gates", T)
        self.assertIn("RED", out)
        self.assertIn("✘ secrets", out)
        self.assertIn("✘ hidden_invariants", out)
        r.refused("step", T, "done", contains="red")
        r.agent("step", T, "fixing")
        r.write("risk.py", risk_v(2))
        r.commit(T, "remove key, never block closes", "risk.py")
        r.agent("step", T, "gates")                                      # r2 already done → straight to gates
        self.assertIn("GREEN", r.agent("gates", T))
        r.agent("step", T, "done")

        # P03 — a business-rule stop, answered by the human in the chat
        r.agent("start-phase", T, "P03")
        r.agent("block", T, "--reason", "business-rule",
                "Should rejected orders be logged with the trader id? The plan doesn't say.")
        r.refused("step", T, "review_r1", contains="blocked")
        r.refused("answer", T, "yes", contains="human step")
        self.assertIn("/factory-answer", r.agent("status", T))
        r.human("/factory-answer TASK-42 P03 yes, log the trader id", session="s2")
        self.assertEqual(r.state(T)["phases"][2]["state"], "building")
        self.assertIn("human answer to P03", (r.tdir(T) / "decisions.md").read_text())
        r.agent("decide", T, "D: audit line format follows the existing log style")
        r.write("risk.py", risk_v(3))
        r.commit(T, "audit line", "risk.py")
        r.write("tmp/TASK-42/P03-S1/implementation-notes.md", "notes")
        r.agent("checkpoint", T, "audit done | next: r1")
        r.agent("step", T, "review_r1")
        r.reviews(T, "P03-S1", 1)
        r.agent("step", T, "fixing")
        r.agent("checkpoint", T, "ok | next: r2")
        r.agent("step", T, "review_r2")
        r.reviews(T, "P03-S1", 2)
        r.agent("step", T, "gates")
        self.assertIn("GREEN", r.agent("gates", T))
        r.agent("step", T, "done")

        # finish
        r.refused("finish", T, contains="summary.md")
        r.write("tmp/TASK-42/summary.md", "# Summary\nAll 3 phases done.")
        r.agent("finish", T)
        r.agent("feedback", T, "--plan", "4", "--impl", "3", "had to fix one message")
        run_res = r.write("tmp/TASK-42/run.json", json.dumps({"stop_reason": "done", "commits": []}))
        self.assertIn("stopped: DONE", r.agent("report", T, "run", "--file", str(run_res)))
        self.assertEqual(r.state(T)["state"], "done")
        self.assertIn("/factory-pr", r.agent("status", T))

        # the human fixes something by hand after finish → the retro must see it
        r.write("risk.py", risk_v(3).replace("rejected {trader}", "REJECTED {trader}"))
        r.sh("git commit -qam 'tweak audit message'")
        m = json.loads(r.agent("metrics", "--json"))["tasks"][0]
        impl = m["implementation"]
        self.assertEqual(impl["follow_up_after_finish"]["commits"], 1)
        self.assertEqual(impl["follow_up_after_finish"]["files"], ["risk.py"])
        self.assertEqual(impl["blocks"], {"business-rule": 1})
        self.assertEqual(impl["gate_reds"], 1)
        self.assertEqual(impl["resumes"], 1)
        self.assertEqual(impl["sessions_per_phase"], {"P01": 1, "P02": 2, "P03": 1})
        self.assertEqual(m["intake"]["question_rounds"], 1)
        self.assertEqual(m["feedback"]["impl"], 3)

        # optional PR step, archive, audit
        r.agent("pr-opened", T, "https://github.com/example/order-risk/pull/17")
        pr = r.write("tmp/TASK-42/pr.json", json.dumps(
            {"prs": [{"url": "https://github.com/example/order-risk/pull/17", "phases": ["P01", "P02", "P03"],
                      "lines": 40}], "untracked_commits": [{"sha": "abc1234", "note": "tweak audit message"}]}))
        self.assertIn("pull/17", r.agent("report", T, "pr", "--file", str(pr)))
        r.agent("archive", T)
        self.assertTrue((r.home / "archive/order-risk/TASK-42/events.jsonl").exists())
        self.assertIn("OK", r.agent("verify", T))
        results = sorted(p.name for p in (r.tdir(T) / "results").iterdir())
        self.assertEqual(results, ["001-plan.json", "002-run.json", "003-pr.json"])
        self.assertIn("flowchart LR", r.agent("status", T, "--mermaid"))
        sj = json.loads(r.agent("status", T, "--json"))
        self.assertEqual(sj["next_action"]["command"], "review the PR(s)")
        # tampering with history is detected
        ev = r.tdir(T) / "events.jsonl"
        lines = ev.read_text().splitlines()
        e3 = json.loads(lines[2])
        e3["data"]["tampered"] = True
        lines[2] = json.dumps(e3)
        ev.write_text("\n".join(lines) + "\n")
        bad = r.run("verify", T)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("modified", bad.stdout)

    # ─────────────────────────────────────────────────────────────
    def test_02_small_detailed_task_and_rules_gate(self):
        """Detailed request → no questions → S plan without a phase table → 1 review round everywhere;
        a strict-rule check fails the gates until fixed."""
        r, T = self.r, "TASK-41"
        r.plan(T, "# TASK-41 — Round loss to 2 decimals\n\n1. [ ] change format\n2. [ ] test\n",
               BRIEF_GREEN, detail="detailed", size="S", rounds=1)
        st = r.state(T)
        self.assertEqual([p["id"] for p in st["phases"]], ["P01"])
        self.assertEqual(st["counters"]["question_rounds"], 0)
        r.human("/factory-approve TASK-41")
        r.agent("start-phase", T, "P01")
        r.write("risk.py", risk_v(1, requests=True))
        r.commit(T, "format", "risk.py")
        r.write("tmp/TASK-41/P01-S1/implementation-notes.md", "n")
        r.agent("checkpoint", T, "done | next: review")
        r.agent("step", T, "review_r1")
        r.reviews(T, "P01-S1", 1)
        r.agent("step", T, "fixing")
        r.refused("step", T, "review_r2", contains="one code review round")
        r.agent("step", T, "gates")
        out = r.agent("gates", T)
        self.assertIn("✘ rules", out)
        gj = json.loads((r.tdir(T) / "P01-S1/gates.json").read_text())
        self.assertEqual(gj["results"]["rules"]["rules"][0]["rule"], "R-ARCH-1")
        r.agent("step", T, "fixing")
        r.write("risk.py", risk_v(1))
        r.commit(T, "drop network import (R-ARCH-1)", "risk.py")
        r.agent("step", T, "gates")
        self.assertIn("GREEN", r.agent("gates", T))
        r.agent("step", T, "done")
        r.write("tmp/TASK-41/summary.md", "done")
        r.agent("finish", T)
        self.assertEqual(r.state(T)["state"], "done")

    # ─────────────────────────────────────────────────────────────
    def test_03_ready_made_plan_implementation_only_with_milestones(self):
        """Start from a plan written in an earlier session; skip factory review; milestone pause needs the human."""
        r, T = self.r, "PRD-7"
        ext = r.write("docs/plan-from-earlier.md", '''# Dashboard redesign
| Milestone | # | Phase | Depends on | Change list |
|---|---|---|---|---|
| M1 | P01 | Loss calc | — | risk.py |
| M2 | P02 | Limit check | P01 | risk.py |
''')
        out = r.agent("import", T, str(ext), "--title", "Dashboard redesign", "--skip-review")
        self.assertIn("🟡 CHECK FIRST", out)
        self.assertIn("no factory review", out)
        st = r.state(T)
        self.assertEqual((st["state"], st["origin"], st["size"]), ("awaiting_approval", "imported", "M"))
        r.human("/factory-approve PRD-7")
        r.drive_phase(T, "P01", {"test_risk.py": TEST_V0 + "\n"})
        r.refused("start-phase", T, "P02", contains="milestone M2")
        self.assertIn("/factory-approve PRD-7 M2", r.agent("status", T))
        r.human("/factory-approve PRD-7 M2")
        r.drive_phase(T, "P02", {"risk.py": risk_v(2), "test_risk.py": TEST_V2})
        r.write("tmp/PRD-7/summary.md", "done")
        r.agent("finish", T)

    def test_04_imported_plan_with_factory_review(self):
        r, T = self.r, "TASK-50"
        ext = r.write("old-plan.md", PLAN_M)
        r.agent("import", T, str(ext))
        self.assertEqual(r.state(T)["state"], "in_review")
        r.plan_reviews(T, 1)
        r.write(f"tmp/{T}/reviews/plan/codex_review_round2.md", "only one reviewer in round 2")
        r.refused("plan-reviewed", T, "--verdict", "yellow", contains="Round(s) [2] incomplete")
        r.plan_reviews(T, 2)
        bf = r.write(f"tmp/{T}/b.json", json.dumps(BRIEF_YELLOW))
        r.agent("report", T, "plan", "--file", str(bf))
        r.agent("plan-reviewed", T, "--verdict", "yellow")
        self.assertEqual(r.state(T)["state"], "awaiting_approval")

    # ─────────────────────────────────────────────────────────────
    def test_05_pr_only_for_existing_commits(self):
        """Work done earlier without the factory → wrap the commits → PR step only."""
        r, T = self.r, "TASK-60"
        r.write("risk.py", risk_v(2))
        r.sh("git commit -qam 'limit check (by hand)'")
        r.write("risk.py", risk_v(3))
        r.sh("git commit -qam 'audit (by hand)'")
        r.agent("adopt", T, "--range", "HEAD~2..HEAD", "--title", "Hand-made limit check")
        st = r.state(T)
        self.assertEqual((st["state"], st["origin"], len(st["adopted"]["commits"])), ("done", "adopted", 2))
        self.assertIn("/factory-pr TASK-60", r.agent("status", T))
        r.agent("pr-opened", T, "https://github.com/example/order-risk/pull/18")
        pr = r.write("tmp/TASK-60/pr.json", json.dumps({"prs": [{"url": "https://github.com/example/order-risk/pull/18"}]}))
        r.agent("report", T, "pr", "--file", str(pr))

    # ─────────────────────────────────────────────────────────────
    def test_06_parallel_tasks_and_worktree(self):
        """Planning in parallel is fine in one tree; implementing in parallel needs a worktree."""
        r = self.r
        for t in ("TASK-A", "TASK-B"):
            r.plan(t, PLAN_M.replace("TASK-42", t), BRIEF_YELLOW)
            r.human(f"/factory-approve {t}", session=f"s-{t}")
        r.agent("start-phase", "TASK-A", "P01")
        r.refused("start-phase", "TASK-B", "P01", contains="factory move TASK-B")
        wt = Path(self.tmp) / "order-risk-b"
        r.sh(f"git worktree add -q -b feature-b {wt}")          # the user picks the branch, not the factory
        r.agent("move", "TASK-B", str(wt))
        self.assertTrue((r.root / "tmp/TASK-B.moved").exists())
        r.refused("status", "TASK-B", contains="no longer here")
        # in the worktree, TASK-B runs on its own branch while TASK-A continues here
        r.human("/factory-run TASK-B", session="s-b", cwd=wt)
        r.drive_phase("TASK-B", "P01", {"test_risk.py": TEST_V0 + "\n"}, cwd=wt)
        self.assertEqual(r.sh("git branch --show-current", cwd=wt).strip(), "feature-b")
        self.assertEqual(r.sh("git branch --show-current").strip(), "main")         # untouched
        # each session's Stop hook only looks at its own task
        r.human("/factory-run TASK-A", session="s-a")
        self.assertEqual(r.hook("stop", {"session_id": "s-a"}).returncode, 0)
        evs_b = r.events("TASK-B", cwd=wt)
        self.assertTrue(any(e["type"] == "session_bound" and e["data"]["claude_session"] == "s-b" for e in evs_b))
        self.assertFalse(any(e["data"].get("claude_session") == "s-b" for e in r.events("TASK-A")))

    # ─────────────────────────────────────────────────────────────
    def test_07_verdict_rules_and_red_cannot_be_approved(self):
        r, T = self.r, "TASK-70"
        r.agent("init", T, "--title", "x")
        r.agent("intake", T, "--detail", "vague", "--size", "M", "--questions", "4")
        for _ in range(3):
            r.agent("question-round", T, "--asked", "2")
        r.refused("question-round", T, contains="3 question rounds")
        r.agent("clarified", T, "--assumptions", "2")
        r.write(f"tmp/{T}/plan.md", PLAN_M)
        r.agent("plan-written", T)
        brief = dict(BRIEF_GREEN, open_questions=[{"id": "Q-1", "blocking": True, "text": "which limit?"}])
        bf = r.write(f"tmp/{T}/b.json", json.dumps(brief))
        r.refused("report", T, "plan", "--file", str(bf), contains="at least red")
        brief["verdict"] = "red"
        bf.write_text(json.dumps(brief))
        r.agent("report", T, "plan", "--file", str(bf))
        r.plan_reviews(T, 1)
        r.plan_reviews(T, 2)
        r.agent("plan-reviewed", T, "--verdict", "red")
        res = r.human("/factory-approve TASK-70", expect_ok=False)
        self.assertEqual(res.returncode, 2)                               # prompt blocked, user sees why
        self.assertIn("🔴", res.stderr)
        r.human("/factory-adjust TASK-70 the limit is per account, not per trader")
        st = r.state(T)
        self.assertEqual((st["state"], st["counters"]["adjust"]), ("drafting", 1))

    def test_08_gate_unfixable_blocks_after_three_reds(self):
        r, T = self.r, "TASK-80"
        r.plan(T, "# TASK-80 — x\n", BRIEF_GREEN, detail="detailed", size="S", rounds=1)
        r.human("/factory-approve TASK-80")
        r.drive_phase(T, "P01", {"risk.py": risk_v(1, key=True)}, rounds=1, gates_expect_green=False)
        for _ in range(2):
            r.agent("step", T, "fixing")
            r.agent("step", T, "gates")
            out = r.agent("gates", T)
        self.assertIn("blocked", out)
        st = r.state(T)
        self.assertEqual(st["phases"][0]["state"], "blocked")
        self.assertEqual(st["blockers"][0]["reason"], "gate-unfixable")
        r.human("/factory-answer TASK-80 rotate the key and remove it")
        self.assertEqual(r.state(T)["phases"][0]["state"], "gates")

    # ─────────────────────────────────────────────────────────────
    def test_09_guard_hook(self):
        def guard(tool, **inp):
            p = subprocess.run([str(GUARD)], input=json.dumps({"tool_name": tool, "tool_input": inp}),
                               capture_output=True, text=True)
            return p.returncode
        self.assertEqual(guard("Bash", command="factory approve TASK-42"), 2)
        self.assertEqual(guard("Bash", command="factory hook prompt < fake.json"), 2)
        self.assertEqual(guard("Bash", command="factory step TASK-42 done"), 0)
        self.assertEqual(guard("Write", file_path="/r/tmp/TASK-42/state.json", content="{}"), 2)
        self.assertEqual(guard("Edit", file_path="/r/tmp/TASK-42/events.jsonl"), 2)
        self.assertEqual(guard("Bash", command="echo x >> tmp/TASK-42/events.jsonl"), 2)
        self.assertEqual(guard("Bash", command="cat tmp/TASK-42/state.json"), 0)        # reading is fine
        self.assertEqual(guard("Read", file_path="/r/.factory/invariants/check_invariants.py"), 2)
        self.assertEqual(guard("Write", file_path="/r/tmp/TASK-42/plan.md", content="run factory approve"), 0)
        self.assertEqual(guard("Read", file_path="/r/.env"), 2)
        self.assertEqual(guard("Read", file_path="/r/.env.example"), 0)
        self.assertEqual(guard("Bash", command="gh pr merge 17"), 2)

    def test_10_sessions_outside_tasks_are_logged_globally(self):
        r = self.r
        r.hook("session-start", {"session_id": "adhoc", "source": "startup"})
        r.hook("log", {"session_id": "adhoc", "reason": "exit"}, "session_end")
        lines = (r.home / "sessions.jsonl").read_text().splitlines()
        self.assertEqual([json.loads(x)["type"] for x in lines], ["session_start", "session_end"])


class RefinementTests(unittest.TestCase):
    """Scenarios for CLI-NOTES.md (CLI-1 … CLI-23)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="factory-test-")
        self.r = Repo(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def approved_task(self, t, size="S"):
        r = self.r
        if size == "S":
            r.plan(t, f"# {t} — small change\n", BRIEF_GREEN, detail="detailed", size="S", rounds=1)
        else:
            r.plan(t, PLAN_M.replace("TASK-42", t), BRIEF_YELLOW)
        r.human(f"/factory-approve {t}")

    # CLI-1, CLI-2
    def test_11_ids_and_existing_tasks(self):
        r = self.r
        self.assertIn("slash", r.refused("init", "feature/x"))
        self.assertIn("starts with '.'", r.refused("init", ".hidden"))
        self.assertIn("reserved", r.refused("init", "retro"))
        self.assertIn("' '", r.refused("init", "two words"))
        r.agent("init", "412", "--title", "issue 412")                          # digits are fine
        r.agent("init", "loss-limit", "--title", "Loss limit")
        again = r.run("init", "loss-limit")
        self.assertEqual(again.returncode, 3)                                    # distinct "exists" code
        self.assertIn("factory status loss-limit --json", again.stderr)
        self.assertEqual(json.loads(r.agent("status", "nope-1", "--json")), {"task_id": "nope-1", "exists": False,
                                                                             "moved": None})
        sj = json.loads(r.agent("status", "loss-limit", "--json"))
        self.assertEqual((sj["exists"], sj["state"], sj["brief"]), (True, "intake", None))
        self.assertEqual(len(json.loads(r.agent("status", "--all", "--json"))), 2)

    # CLI-3, CLI-4, CLI-5, CLI-6
    def test_12_adjust_after_approval_rename_discard(self):
        r, T = self.r, "TASK-12"
        self.approved_task(T)
        r.human(f"/factory-adjust {T} use the new limits table instead")      # approved, nothing built yet
        st = r.state(T)
        self.assertEqual((st["state"], st["approved"]), ("drafting", None))
        adj = [e for e in r.events(T) if e["type"] == "adjust"][0]
        self.assertEqual(adj["data"]["cleared_approval"]["by"], "Test Human")
        r.refused("rename", T, "TASK-13", contains="human step")
        r.human(f"/factory-rename {T} TASK-13")
        self.assertEqual(r.state("TASK-13")["task_id"], "TASK-13")
        self.assertEqual(json.loads(r.agent("status", T, "--json"))["moved"], "renamed to TASK-13")
        self.assertIn("OK", r.agent("verify", "TASK-13"))                      # history kept intact
        r.refused("discard", "TASK-13", contains="human step")
        r.human("/factory-discard TASK-13 duplicate of TASK-9")
        self.assertFalse(r.tdir("TASK-13").exists())
        kept = list((r.home / "archive/order-risk").glob("TASK-13-discarded-*"))
        self.assertEqual(len(kept), 1)
        self.assertTrue(json.loads((kept[0] / "state.json").read_text())["discarded"])
        # once implementing, a rename is refused: commits already carry the id
        self.approved_task("TASK-14")
        r.agent("start-phase", "TASK-14", "P01")
        res = r.human("/factory-rename TASK-14 TASK-15", expect_ok=False)
        self.assertEqual(res.returncode, 2)
        self.assertIn("follow-up", res.stderr)

    # CLI-7, CLI-8, CLI-9, CLI-10, CLI-11, CLI-12
    def test_13_materials_answers_and_plan_reviewers(self):
        r, T = self.r, "TASK-13"
        r.agent("init", T, "--title", "Loss limit from PRD")
        prd = r.write("docs/loss-limit-prd.md", "# PRD\nReject orders over the daily limit.\n")
        r.agent("material", T, "add", str(prd), "--kind", "prd")
        fetched = r.write("issue-412.txt", "Issue 412: warn traders near the limit")
        url = "https://github.com/example/order-risk/issues/412"
        r.refused("material", T, "add", url, "--kind", "issue", contains="--file")
        r.agent("material", T, "add", url, "--kind", "issue", "--file", str(fetched))
        mats = r.state(T)["materials"]
        self.assertEqual([m["id"] for m in mats], ["MAT-1", "MAT-2"])
        self.assertTrue((r.tdir(T) / mats[1]["file"]).read_text().startswith("Issue 412"))
        self.assertIn("MAT-2 issue", r.agent("material", T, "list"))

        r.agent("intake", T, "--detail", "partial", "--size", "M", "--questions", "2")
        answers = r.write("answers.json", json.dumps([
            {"id": "Q-1", "question": "Warn or reject?", "answer": "Reject, as in the PRD",
             "decision": "Orders over the limit are rejected (not just warned)"},
            {"id": "Q-2", "question": "Which price for unrealised loss?", "answer": "use your default",
             "default_used": True}]))
        out = r.agent("question-round", T, "--answers", str(answers))
        self.assertIn("D-A1", out)
        dec = (r.tdir(T) / "decisions.md").read_text()
        self.assertIn("- D-A1", dec)
        self.assertIn('source: Q-1 ("Reject, as in the PRD")', dec)
        self.assertNotIn("D-A2", dec)                                           # a default is not a decision
        r.refused("clarified", T, "--rounds", "2", contains="1 round")
        r.agent("clarified", T, "--rounds", "1", "--assumptions", "1")
        r.write(f"tmp/{T}/plan.md", PLAN_M.replace("TASK-42", T))
        r.agent("plan-written", T)
        r.plan_reviews(T, 1, reviewers=("claude", "claude2"))                  # Codex unavailable
        r.plan_reviews(T, 2, reviewers=("claude", "claude2"))
        brief = dict(BRIEF_GREEN)
        bf = r.write(f"tmp/{T}/b.json", json.dumps(brief))
        r.refused("report", T, "plan", "--file", str(bf), contains="missing: MAT-1, MAT-2")
        brief["materials"] = [{"id": "MAT-1", "detail": "detailed", "used_in": ["§3", "P01"]},
                              {"id": "MAT-2", "detail": "insufficient", "used_in": ["§3"],
                               "conflicts": ["says warn; MAT-1 says reject → Q-1"]}]
        bf.write_text(json.dumps(brief))
        r.refused("report", T, "plan", "--file", str(bf), contains="relies on MAT-2")
        brief["verdict"] = "yellow"
        brief["materials"].append({"id": "MAT-9", "detail": "partial"})
        bf.write_text(json.dumps(brief))
        r.refused("report", T, "plan", "--file", str(bf), contains="MAT-9 is not registered")
        brief["materials"].pop()
        bf.write_text(json.dumps(brief))
        text = r.agent("report", T, "plan", "--file", str(bf))
        self.assertIn("MAT-1 prd · detailed · used", text)
        self.assertIn("MAT-2 issue · insufficient", text)
        self.assertIn("Codex unavailable", text)
        res = json.loads(sorted((r.tdir(T) / "results").glob("*-plan.json"))[-1].read_text())
        self.assertEqual(res["data"]["reviews"]["reviewers"], ["claude", "claude2"])
        self.assertEqual(res["data"]["materials"][0]["sha256"], r.state(T)["materials"][0]["sha256"])
        r.agent("plan-reviewed", T, "--verdict", "yellow")

    # CLI-15, CLI-16
    def test_14_dirty_tree_user_work_stays_out(self):
        r, T = self.r, "TASK-14"
        self.approved_task(T)
        # the user has uncommitted work before the phase starts: an untracked note and an edit to risk.py
        r.write("notes.txt", "my own notes")
        user_risk = RISK_V0 + "\n# user's own comment\n"
        r.write("risk.py", user_risk)
        out = r.agent("start-phase", T, "P01")
        self.assertIn("notes.txt", out)
        self.assertIn("risk.py", out)
        # the agent changes test_risk.py and adds its own function to risk.py, staging only its hunk
        r.write("test_risk.py", TEST_V0 + "\n")
        agent_risk = RISK_V0 + "\n\ndef helper():\n    return 1\n"
        r.write("risk.py", agent_risk)
        r.sh("git add test_risk.py risk.py")
        r.write("risk.py", agent_risk + "\n# user's own comment\n")            # user's hunk stays unstaged
        r.sh("git add -f tmp/TASK-14/plan.md")
        r.refused("commit", T, "-m", "x", contains="tmp/ is staged")
        r.sh("git restore --staged tmp")
        r.agent("commit", T, "-m", "helper + test")
        self.assertIn("user's own comment", (r.root / "risk.py").read_text())   # still there, uncommitted
        self.assertNotIn("user's own comment", r.sh("git show HEAD:risk.py"))
        r.write("tmp/TASK-14/P01-S1/implementation-notes.md", "n")
        r.agent("checkpoint", T, "done | next: review")
        r.agent("step", T, "review_r1")
        r.reviews(T, "P01-S1", 1)
        r.agent("step", T, "fixing")
        r.agent("step", T, "gates")
        out = r.agent("gates", T)
        self.assertIn("GREEN", out)
        gj = json.loads((r.tdir(T) / "P01-S1/gates.json").read_text())
        self.assertEqual(gj["preexisting_dirty"], ["notes.txt", "risk.py"])
        self.assertEqual(gj["dirty_files"], [])
        # an uncommitted change of the agent's own fails the gates
        r.agent("step", T, "fixing")
        r.write("agent_scratch.py", "x = 1\n")
        r.agent("step", T, "gates")
        out = r.agent("gates", T)
        self.assertIn("RED", out)
        self.assertIn("agent_scratch.py", out)
        (r.root / "agent_scratch.py").unlink()
        r.agent("step", T, "fixing")
        r.agent("step", T, "gates")
        self.assertIn("GREEN", r.agent("gates", T))
        r.agent("step", T, "done")

    # CLI-23
    def test_15_plain_git_commits_are_recorded(self):
        r, T = self.r, "TASK-15"
        self.approved_task(T)
        r.agent("start-phase", T, "P01")
        r.write("test_risk.py", TEST_V0 + "\n")
        r.sh("git add test_risk.py && git commit -qm 'tests (plain git commit)'")
        r.write("tmp/TASK-15/P01-S1/implementation-notes.md", "n")
        out = r.agent("checkpoint", T, "committed with git | next: review")
        self.assertIn("1 commit(s) made without `factory commit`", out)
        r.agent("step", T, "review_r1")                                          # counts for P01
        ev = [e for e in r.events(T) if e["type"] == "commit"]
        self.assertEqual(len(ev), 1)
        self.assertEqual((ev[0]["data"]["via"], ev[0]["data"]["trailers"], ev[0]["data"]["author_kind"]),
                         ("git", False, "unknown"))
        r.reviews(T, "P01-S1", 1)
        r.agent("step", T, "fixing")
        r.agent("step", T, "gates")
        r.agent("gates", T)
        r.agent("step", T, "done")
        r.write("tmp/TASK-15/summary.md", "done")
        r.agent("finish", T)
        m = json.loads(r.agent("metrics", "--json"))["tasks"][0]["implementation"]
        self.assertEqual(m["commits_without_factory"], 1)
        self.assertEqual(m["follow_up_after_finish"]["commits"], 0)          # not mistaken for follow-up work

    # CLI-20, CLI-21
    def test_16_open_criticals_and_run_result(self):
        r, T = self.r, "TASK-16"
        self.approved_task(T)
        r.agent("start-phase", T, "P01")
        r.write("test_risk.py", TEST_V0 + "\n")
        r.commit(T, "tests", "test_risk.py")
        r.write("tmp/TASK-16/P01-S1/implementation-notes.md", "n")
        r.agent("checkpoint", T, "x | next: review")
        r.agent("step", T, "review_r1")
        r.reviews(T, "P01-S1", 1)
        comb = r.tdir(T) / "P01-S1/combined_review_round1.md"
        comb.write_text("## Critical\n- [ ] C-1 missing null check (risk.py:4)\n## Should\n- [ ] S-1 naming\n")
        r.agent("step", T, "fixing")
        r.refused("step", T, "gates", contains="C-1 missing null check")
        comb.write_text("## Critical\n- [x] C-1 missing null check (risk.py:4)\n## Should\n- [ ] S-1 naming\n")
        r.agent("step", T, "gates")                                              # unfixed Should is allowed
        bad = r.write("run.json", json.dumps({"stop_reason": "budget"}))
        r.refused("report", T, "run", "--file", str(bad), contains="stop_reason")
        bad.write_text(json.dumps({"stop_reason": "max_phases", "open_issues": [{"id": "S-1"}]}))
        r.refused("report", T, "run", "--file", str(bad), contains="open_issues")
        bad.write_text(json.dumps({"stop_reason": "max_phases", "open_issues": [
            {"phase": "P01", "id": "C-2", "severity": "Critical", "text": "x", "why_not_fixed": "later"}]}))
        r.refused("report", T, "run", "--file", str(bad), contains="Critical finding can't be an open issue")
        bad.write_text(json.dumps({"stop_reason": "max_phases", "open_issues": [
            {"phase": "P01", "id": "S-1", "severity": "Should", "text": "naming", "why_not_fixed": "cosmetic"}]}))
        self.assertIn("MAX_PHASES", r.agent("report", T, "run", "--file", str(bad)))

    # CLI-18, watch, hook binding for /factory-plan [TASK_ID]
    def test_17_status_range_watch_and_plan_binding(self):
        r, T = self.r, "TASK-17"
        r.human("/factory-plan add a loss check please", session="s-noid")   # no id: pending marker
        self.assertEqual((r.root / "tmp/.factory-sessions/s-noid").read_text(), "?")
        r.human("/factory-plan Add the loss check", session="s-cap")          # 'Add' is not an id
        self.assertEqual((r.root / "tmp/.factory-sessions/s-cap").read_text(), "?")
        (r.root / "tmp/.factory-sessions/s-cap").unlink()                    # one pending → claimed at init
        self.approved_task(T)
        self.assertIn("s-noid", r.state(T)["claude_sessions"])
        r.human("/factory-plan TASK-99 the next feature", session="s-id")     # explicit id binds directly
        self.assertEqual((r.root / "tmp/.factory-sessions/s-id").read_text(), "TASK-99")
        head = r.sh("git rev-parse HEAD").strip()
        r.agent("start-phase", T, "P01")
        sj = json.loads(r.agent("status", T, "--json"))
        self.assertEqual((sj["current"]["step"], sj["current"]["base_sha"], sj["current"]["range"]),
                         ("building", head, f"{head}..HEAD"))
        self.assertIn("🟢", sj["brief"]["headline"])
        lines = r.agent("watch", T, "--json", "--from-start", "--timeout", "0.4").splitlines()
        self.assertEqual(json.loads(lines[0])["type"], "init")
        self.assertEqual(json.loads(lines[-1])["type"], "start_phase")
        self.assertEqual(sj["last_event_hash"], json.loads(lines[-1])["hash"])

    # CLI-14
    def test_18_install(self):
        r = self.r
        cdir, bdir = Path(self.tmp) / "claude", Path(self.tmp) / "bin"
        cdir.mkdir()
        mine = {"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "my-own.sh"}]}]}}
        (cdir / "settings.json").write_text(json.dumps(mine))
        args = ("--claude-dir", str(cdir), "--bin-dir", str(bdir))
        out = r.run("install", "--dry-run", *args).stdout
        self.assertIn("DRY RUN", out)
        self.assertFalse((cdir / "commands").exists())
        r.run("install", *args)
        for rel in ("commands/factory-plan.md", "commands/factory-approve.md", "commands/factory-discard.md",
                    "agents/factory-codex-reviewer.md", "factory/templates/plan.md",
                    "factory/templates/ai-rules/README.md", "factory/data-contract.md",
                    "factory/hooks/guard.sh", "factory/hooks/factory_hook.sh"):
            self.assertTrue((cdir / rel).is_file(), rel)
        self.assertTrue(os.access(bdir / "factory", os.X_OK))
        st = json.loads((cdir / "settings.json").read_text())
        self.assertEqual(st["model"], "opus")
        self.assertEqual(st["cleanupPeriodDays"], 365)
        stop_cmds = [h["command"] for g in st["hooks"]["Stop"] for h in g["hooks"]]
        self.assertIn("my-own.sh", stop_cmds)
        self.assertIn(f"{cdir.resolve()}/factory/hooks/factory_hook.sh stop", stop_cmds)
        self.assertTrue(list(cdir.glob("settings.json.bak.*")))
        # a file the user changed is kept unless --force
        (cdir / "commands/factory-plan.md").write_text("my local edits")
        again = r.run("install", *args).stdout
        self.assertIn("0 hook group(s) to add", again)
        self.assertIn("kept; rerun with --force", again)
        self.assertEqual((cdir / "commands/factory-plan.md").read_text(), "my local edits")
        self.assertIn("osv-scanner", again)                                    # dependency report
        r.run("install", "--force", *args)
        self.assertIn("/factory-plan", (cdir / "commands/factory-plan.md").read_text())

    def test_19_guard_new_rules(self):
        def guard(tool, **inp):
            return subprocess.run([str(GUARD)], input=json.dumps({"tool_name": tool, "tool_input": inp}),
                                  capture_output=True, text=True).returncode
        self.assertEqual(guard("Bash", command="rm -rf tmp/TASK-1"), 2)
        self.assertEqual(guard("Bash", command="rm -r ./tmp/"), 2)
        self.assertEqual(guard("Bash", command="rm build/out.txt"), 0)
        self.assertEqual(guard("Write", file_path="/r/tmp/TASK-1/decisions.md", content="x"), 2)
        self.assertEqual(guard("Write", file_path="/r/tmp/TASK-1/inputs/1-prd.md", content="x"), 2)
        self.assertEqual(guard("Bash", command="factory rename TASK-1 TASK-2"), 2)
        self.assertEqual(guard("Bash", command="factory discard TASK-1"), 2)
        self.assertEqual(guard("Bash", command="git commit -m 'x'"), 0)          # lenient: picked up later
        self.assertEqual(guard("Bash", command="factory material TASK-1 add docs/prd.md --kind prd"), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
