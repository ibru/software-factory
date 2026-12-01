#!/usr/bin/env python3
"""Create a synthetic demo project with factory history, for trying the dashboard.

    python3 dashboard/make_demo.py /tmp/factory-demo
    FACTORY_TRANSCRIPTS=/tmp/factory-demo/.transcripts python3 dashboard/serve.py /tmp/factory-demo

Everything is made up (a toy order-risk service). It writes a git repo with real commits and
tmp/<TASK>/ folders whose events use the same shapes and hash chain as the `factory` CLI.
It never touches ~/.factory or ~/.claude: its synthetic Claude Code transcripts (for the token and cost views)
go to <folder>/.transcripts, which serve.py reads when FACTORY_TRANSCRIPTS points at it.
"""
import hashlib
import json
import random
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

random.seed(7)
START = datetime.now(timezone.utc).replace(hour=8, minute=0, second=0, microsecond=0) - timedelta(days=20)


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Repo:
    def __init__(self, root):
        self.root = Path(root)

    def sh(self, *args, env=None):
        import os
        r = subprocess.run(args, cwd=self.root, capture_output=True, text=True, env={**os.environ, **(env or {})})
        if r.returncode:
            raise SystemExit(f"{' '.join(args)}: {r.stderr}")
        return r.stdout.strip()

    def commit(self, when, files, message, author="Demo Agent"):
        for f, text in files.items():
            p = self.root / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        self.sh("git", "add", *files)
        d = iso(when)
        self.sh("git", "-c", f"user.name={author}", "-c", "user.email=demo@example.com", "commit", "-q", "-m",
                message, env={"GIT_AUTHOR_DATE": d, "GIT_COMMITTER_DATE": d})
        return self.sh("git", "rev-parse", "HEAD")


class Task:
    def __init__(self, repo, tid, title, start, size, detail, origin="factory"):
        self.repo, self.id, self.t = repo, tid, start
        self.dir = repo.root / "tmp" / tid
        (self.dir / "results").mkdir(parents=True, exist_ok=True)
        self.events, self.phase, self.session = [], None, None
        self.cs = f"{random.getrandbits(128):032x}"
        self.s = {"schema": "factory.state/v1", "task_id": tid, "title": title, "repo": str(repo.root),
                  "origin": origin, "state": "intake", "detail": detail, "size": size, "verdict": None,
                  "counters": {"question_rounds": 0, "questions": 0, "assumptions": 0, "adjust": 0},
                  "approved": None, "phases": [], "milestones_ok": [], "current": {"phase": None, "session": None},
                  "blockers": [], "finish_sha": None, "prs": [], "feedback": None, "claude_sessions": [self.cs],
                  "materials": [], "created": iso(start)}
        self.n_results = 0
        self.ev("init", {"title": title, "origin": origin})

    def wait(self, minutes):
        self.t += timedelta(minutes=minutes)

    def new_claude_session(self):
        self.cs = f"{random.getrandbits(128):032x}"
        self.s["claude_sessions"].append(self.cs)
        self.ev("session_start", {"reason": "startup"}, actor="hook")

    def ev(self, typ, data=None, actor="agent", via=None, minutes=None):
        self.wait(minutes if minutes is not None else random.randint(1, 6))
        prev = self.events[-1]["hash"] if self.events else "GENESIS"
        a = {"type": actor, "claude_session": self.cs}
        if via:
            a["via"] = via
        e = {"seq": len(self.events) + 1, "ts": iso(self.t), "type": typ, "task_id": self.id,
             "phase": self.phase, "session": self.session, "actor": a, "data": json.loads(json.dumps(data or {})),
             "prev_hash": prev}
        e["hash"] = sha(json.dumps(e, sort_keys=True, separators=(",", ":"), ensure_ascii=False))
        self.events.append(e)
        return e

    def human(self, typ, data, minutes):
        self.ev("user_prompt", {"prompt_chars": random.randint(20, 90), "slash": f"factory-{typ}"},
                actor="hook", minutes=minutes)
        return self.ev(typ, data, actor="human", via="hook", minutes=0)

    def result(self, kind, outcome, headline, data):
        self.n_results += 1
        name = f"{self.n_results:03d}-{kind}.json"
        env = {"schema": f"factory.result.{kind}/v1", "task_id": self.id, "kind": kind, "seq": self.n_results,
               "ts": iso(self.t), "actor": {"type": "agent", "claude_session": self.cs, "model": "claude-opus-5-5"},
               "outcome": outcome, "headline": headline, "data": data, "artifacts": []}
        text = json.dumps(env, indent=2, ensure_ascii=False)
        (self.dir / "results" / name).write_text(text)
        self.ev("result", {"kind": kind, "file": f"results/{name}", "sha256": sha(text)}, minutes=0)

    # ── planning ──
    def plan(self, phases, verdict, questions=0, rounds=0, assumptions=0, adjust=0, headline="", brief=None,
             approve_after_min=90, approve=True):
        s = self.s
        self.ev("intake", {"detail": s["detail"], "size": s["size"], "questions": questions})
        s["counters"]["questions"] = questions
        for r in range(1, rounds + 1):
            s["state"] = "clarifying"
            self.ev("question_round", {"round": r, "asked": questions, "answers": []},
                    minutes=random.randint(10, 40))
            self.ev("user_prompt", {"prompt_chars": random.randint(80, 400), "slash": None}, actor="hook",
                    minutes=random.randint(5, 60))
        s["counters"]["question_rounds"] = rounds
        s["counters"]["assumptions"] = assumptions
        self.ev("clarified", {"rounds": rounds, "assumptions": assumptions})
        plan_md = f"# {self.id} — {s['title']}\n\n## 8. Plan\n| # | Phase | Done means |\n|---|---|---|\n" + "".join(
            f"| {p[0]} | {p[1]} | {p[1].lower()} works and is tested |\n" for p in phases)
        (self.dir / "plan.md").write_text(plan_md)
        s["phases"] = [{"id": p[0], "title": p[1], "state": "pending", "milestone": p[2] if len(p) > 2 else None,
                        "sessions": [], "gate_reds": 0, "depends_on": []} for p in phases]
        self.ev("plan_written", {"phases": len(phases), "plan_sha256": sha(plan_md)}, minutes=25)
        rev = self.dir / "reviews" / "plan"
        rev.mkdir(parents=True, exist_ok=True)
        rr = 1 if s["size"] == "S" else 2
        for n in range(1, rr + 1):
            for who in ("codex", "claude"):
                (rev / f"{who}_review_round{n}.md").write_text(
                    f"# Plan review round {n} ({who})\n\n- F-1: edge case at midnight UTC — accepted\n"
                    f"- F-2: naming of `allow_order` — rejected (matches existing API)\n")
        self.wait(30 * rr)
        s["verdict"] = verdict
        data = {"verdict": verdict, "detail": s["detail"], "size": s["size"],
                "estimate": {"phases": len(phases), "sessions": len(phases)},
                "reviews": {"rounds": rr, "reviewers": ["codex", "claude"], "findings": 4 * rr,
                            "accepted": 3 * rr, "rejected": rr}, **(brief or {})}
        icon = {"green": "🟢", "yellow": "🟡", "red": "🔴"}[verdict]
        self.result("plan", "awaiting_approval", f"{icon} {s['size']} · {len(phases)} phases · {headline}", data)
        s["state"] = "awaiting_approval"
        self.ev("plan_reviewed", {"verdict": verdict, "rounds": rr, "plan_sha256": sha(plan_md)}, minutes=0)
        for c in range(1, adjust + 1):
            self.human("adjust", {"note": "keep the old error text; split P02", "cycle": c,
                                  "cleared_approval": False}, minutes=random.randint(30, 200))
            s["counters"]["adjust"] = c
            s["state"] = "drafting"
            self.ev("plan_written", {"phases": len(phases), "plan_sha256": sha(plan_md + str(c))}, minutes=20)
            self.ev("plan_reviewed", {"verdict": verdict, "rounds": rr, "plan_sha256": sha(plan_md + str(c))},
                    minutes=35)
            s["state"] = "awaiting_approval"
        if approve and verdict != "red":
            s["approved"] = {"by": "demo-user", "at": None, "plan_sha256": sha(plan_md),
                             "plan_lines_edited_after_review": random.choice([0, 0, 2, 5])}
            e = self.human("approve", s["approved"], minutes=approve_after_min)
            s["approved"]["at"] = e["ts"]
            s["state"] = "approved"

    # ── implementation ──
    def run_phase(self, pid, gate_fails=(), block=None, follow=None):
        s = self.s
        p = next(x for x in s["phases"] if x["id"] == pid)
        s["state"] = "implementing"
        ss = f"{pid}-S{len(p['sessions']) + 1}"
        p["sessions"].append(ss)
        self.phase, self.session = pid, ss
        p["state"] = "building"
        self.ev("start_phase", {"phase": pid, "session": ss, "base_sha": self.repo.sh("git", "rev-parse", "HEAD"),
                                "preexisting_dirty": []}, minutes=random.randint(5, 30))
        sd = self.dir / ss
        sd.mkdir(exist_ok=True)
        files = {}
        for i in range(random.randint(1, 3)):
            f = f"risk/{self.id.lower().replace('-', '_')}_{pid.lower()}_{i}.py"
            body = "".join(f"def rule_{pid.lower()}_{i}_{k}(x):\n    return x * {k}\n\n" for k in range(random.randint(4, 20)))
            files[f] = body
            self.wait(random.randint(15, 50))
            h = self.repo.commit(self.t, {f: body}, f"{self.id} {pid}: {p['title'].lower()} step {i + 1}\n\n"
                                 f"Factory-Task: {self.id}\nFactory-Phase: {pid}\nFactory-Session: {ss}")
            self.ev("commit", {"sha": h, "phase": pid, "subject": f"{self.id} {pid}: step {i + 1}",
                               "lines": body.count("\n"), "files": [f]}, minutes=0)
            self.ev("agent_edit", {"tool": "Edit", "file": f}, actor="hook", minutes=1)
            self.ev("checkpoint", {"text": f"step {i + 1} committed | next: step {i + 2}", "phase_state": "building"})
        (sd / "implementation-notes.md").write_text(f"# {pid} notes\n\nFollowed the plan; one helper extracted.\n")
        (sd / "checkpoint.md").write_text(f"# Checkpoint {ss}\n\nDone: all steps. Next: review.\n")
        rounds = 1 if s["size"] == "S" else 2
        for n in range(1, rounds + 1):
            self.ev("step", {"phase": pid, "from": "building" if n == 1 else "fixing", "to": f"review_r{n}"})
            self.wait(random.randint(10, 25))
            crit = random.choice([0, 0, 1, 2]) if n == 1 else 0
            (sd / f"combined_review_round{n}.md").write_text(
                f"# Combined review round {n}\n\n" + "".join(f"- [x] C-{k}: fixed\n" for k in range(1, crit + 1))
                + "- [x] S-1: clearer name\n- [ ] N-1: docstring (nice to have)\n")
            self.ev("step", {"phase": pid, "from": f"review_r{n}", "to": "fixing", "reviewers": ["codex", "claude"]})
            if n == 1 and random.random() < 0.3:
                self.ev("compact", {"reason": "auto"}, actor="hook", minutes=random.randint(10, 30))
                self.ev("resume", {"from_session": ss, "to_session": ss, "phase_state": "fixing"})
        self.ev("step", {"phase": pid, "from": "fixing", "to": "gates"}, minutes=random.randint(5, 20))
        p["state"] = "gates"
        gates = ["tests", "lint", "secrets", "sast", "deps"]
        for attempt, failing in enumerate(list(gate_fails) + [None]):
            res = {g: ("fail" if g == failing else ("skipped" if g == "deps" else "pass")) for g in gates}
            self.ev("gate_result", {"phase": pid, "all_green": failing is None, "dirty": False, "results": res},
                    minutes=random.randint(3, 8))
            if failing:
                p["gate_reds"] += 1
                self.ev("step", {"phase": pid, "from": "gates", "to": "fixing"})
                self.ev("step", {"phase": pid, "from": "fixing", "to": "gates"}, minutes=random.randint(8, 30))
            if block and attempt == 0:
                break
        if block:
            p["state"] = "blocked"
            s["blockers"].append({"phase": pid, "reason": block[0], "question": block[1]})
            self.ev("block", {"phase": pid, "reason": block[0], "question": block[1]})
            if block[2] is None:
                return
            self.human("unblock", {"phase": pid, "reason": block[0], "question": block[1], "answer": block[2]},
                       minutes=block[3])
            s["blockers"][-1]["answer"] = block[2]
            self.ev("gate_result", {"phase": pid, "all_green": True, "dirty": False,
                                    "results": {g: "skipped" if g == "deps" else "pass" for g in gates}},
                    minutes=random.randint(20, 60))
        self.ev("step", {"phase": pid, "from": "gates", "to": "done"})
        p["state"] = "done"
        self.phase, self.session = None, None

    def milestone(self, m, minutes):
        self.human("milestone_ok", {"milestone": m, "by": "demo-user"}, minutes=minutes)
        self.s["milestones_ok"].append(m)

    def finish(self, plan_rating=None, impl_rating=None, comment=None):
        (self.dir / "summary.md").write_text(f"# {self.id} summary\n\nAll phases done. No open issues.\n")
        h = self.repo.sh("git", "rev-parse", "HEAD")
        self.s["state"], self.s["finish_sha"] = "done", h
        self.ev("finish", {"finish_sha": h, "summary_sha256": sha("summary")}, minutes=10)
        self.result("run", "done", f"✔ {self.id} done · {len(self.s['phases'])} phases", {
            "stop_reason": "done", "phases": [{"id": p["id"], "state": p["state"]} for p in self.s["phases"]],
            "reviews": [{"phase": p["id"], "round": 1, "critical": random.choice([0, 1, 2]),
                         "should": random.randint(1, 4), "nice": random.randint(0, 3),
                         "rejected": random.randint(0, 2)} for p in self.s["phases"]]})
        if plan_rating:
            self.s["feedback"] = {"plan": plan_rating, "impl": impl_rating, "comment": comment, "at": None}
            e = self.human("feedback", self.s["feedback"], minutes=5)
            self.s["feedback"]["at"] = e["ts"]

    def transcripts(self, base):
        """Synthetic Claude Code transcripts with usage, so the dashboard's token and cost views have data."""
        slug = "".join(c if c.isalnum() else "-" for c in str(self.repo.root))
        d = base / slug
        d.mkdir(parents=True, exist_ok=True)
        files = {}

        def resp(sid, when, model, big, agent=None):
            path = d / f"{sid}.jsonl" if agent is None else d / sid / "subagents" / f"agent-{agent[1]}.jsonl"
            if agent is not None and not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.with_suffix("").with_suffix(".meta.json").write_text(json.dumps({"agentType": agent[0]}))
            usage = {"input_tokens": random.randint(2, 40), "output_tokens": random.randint(150, 2500) * big,
                     "cache_read_input_tokens": random.randint(20000, 90000) * big,
                     "cache_creation_input_tokens": 0, "cache_creation": {
                         "ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": random.randint(500, 6000) * big},
                     "speed": "standard"}
            usage["cache_creation_input_tokens"] = usage["cache_creation"]["ephemeral_1h_input_tokens"]
            line = {"type": "assistant", "timestamp": when.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "sessionId": sid,
                    "message": {"id": f"msg_{random.getrandbits(64):016x}", "model": model, "usage": usage}}
            files.setdefault(path, []).append(json.dumps(line))

        for e in self.events:
            sid = e["actor"].get("claude_session")
            when = datetime.strptime(e["ts"], "%Y-%m-%dT%H:%M:%SZ")
            if not sid or e["actor"]["type"] == "human":
                continue
            if e["type"] == "user_prompt" and (e["data"].get("slash") or "").startswith("factory-"):
                path = d / f"{sid}.jsonl"
                files.setdefault(path, []).append(json.dumps({"type": "user", "timestamp": when.strftime(
                    "%Y-%m-%dT%H:%M:%S.000Z"), "message": {"role": "user", "content":
                    f"<command-name>/{e['data']['slash']}</command-name>"}}))
                continue
            for k in range(random.randint(1, 4)):
                resp(sid, when - timedelta(seconds=30 * (k + 1)), "claude-opus-5-5", 1)
            if e["type"] in ("plan_reviewed",) or (e["type"] == "step" and str(e["data"].get("to", "")).startswith("review")):
                tag = f"{random.getrandbits(32):08x}"
                for k in range(random.randint(3, 8)):
                    resp(sid, when - timedelta(minutes=5 + k), "claude-opus-5-5", 2, ("factory-claude-reviewer", tag))
                for k in range(random.randint(1, 3)):
                    resp(sid, when - timedelta(minutes=5 + k), "claude-sonnet-5-5", 1, ("factory-codex-reviewer", tag + "c"))
        for path, lines in files.items():
            with open(path, "a") as fh:
                fh.write("\n".join(lines) + "\n")

    def save(self):
        self.s["updated"] = self.events[-1]["ts"]
        self.s["last_event_hash"] = self.events[-1]["hash"]
        self.s["current"] = {"phase": self.phase, "session": self.session}
        (self.dir / "state.json").write_text(json.dumps(self.s, indent=2, ensure_ascii=False))
        (self.dir / "events.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n"
                                                       for e in self.events))
        (self.dir / "decisions.md").write_text(f"# Decisions — {self.id}\n\n- D-1: kept Decimal for money\n")
        self.transcripts(self.repo.root / ".transcripts")


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    root = Path(sys.argv[1]).expanduser().resolve()
    if root.exists():
        if not (root / ".factory-demo").exists():
            raise SystemExit(f"{root} exists and is not a previous demo; pick a new folder")
        shutil.rmtree(root)
    root.mkdir(parents=True)
    (root / ".factory-demo").write_text("synthetic demo project for the factory dashboard\n")
    repo = Repo(root)
    repo.sh("git", "init", "-q", "-b", "main")
    (root / ".gitignore").write_text("tmp/\n.factory-demo\n.transcripts/\n")
    (root / "AGENTS.md").write_text("# order-risk (demo)\nToy order risk service. Tests: python3 -m unittest\n")
    (root / ".factory").mkdir()
    (root / ".factory" / "config.json").write_text(json.dumps({"gates": {"tests": {"cmd": "make test"},
                                                                         "lint": {"cmd": "make lint"},
                                                                         "deps": {"if_missing": "skip"}}}, indent=2))
    repo.commit(START - timedelta(days=1), {"risk/__init__.py": "", ".gitignore": "tmp/\n.factory-demo\n",
                                            "AGENTS.md": (root / "AGENTS.md").read_text()}, "initial", "Demo Human")
    D = lambda days, h=9: START + timedelta(days=days, hours=h - 8)  # noqa: E731

    # 1 — small, clear, smooth
    t = Task(repo, "TASK-101", "Show daily loss with 2 decimals", D(0), "S", "detailed")
    t.plan([("P01", "Format loss")], "green", headline="ready", approve_after_min=12,
           brief={"what_you_get": "Daily loss always shows 2 decimals.", "confidence": {"behaviour": "high"}})
    t.run_phase("P01")
    t.finish(5, 5, "exactly what I wanted")
    t.save()

    # 2 — medium, one adjust, one red gate, one business-rule block, some rework afterwards
    t = Task(repo, "TASK-102", "Max daily loss check", D(1), "M", "partial")
    t.plan([("P01", "Loss calculation"), ("P02", "Limit check in order path"), ("P03", "Audit line")], "yellow",
           questions=3, rounds=1, assumptions=2, adjust=1, headline="check A-2 before starting",
           approve_after_min=140,
           brief={"verdict_reason": "A-2 changes when rejection kicks in.",
                  "what_you_get": "Orders that increase a position are rejected once today's loss hits the limit.",
                  "must_look_at": [{"ref": "A-2", "why": "unrealised loss uses mid price"}],
                  "assumptions": [{"id": "A-2", "text": "unrealised loss uses mid price", "changes_behaviour": True}],
                  "security": [{"area": "data", "note": "reads trader P&L", "severity": "info"}]})
    t.run_phase("P01")
    t.run_phase("P02", gate_fails=["tests"], block=("business-rule", "A close would be rejected over the limit; "
                                                    "this conflicts with I-1. Exempt closes?",
                                                    "Exempt closes and reductions", 75))
    t.new_claude_session()
    t.run_phase("P03")
    t.finish(4, 3, "rejection text needed a tweak")
    t.save()
    repo.commit(D(4, 15), {"risk/task_102_p02_0.py": (root / "risk/task_102_p02_0.py").read_text() + "# tweak message\n" * 12},
                "tweak rejection message", "Demo Human")

    # 3 — imported plan, lint keeps failing, rated low, more rework
    t = Task(repo, "TASK-103", "Symbol whitelist for news trading", D(5), "M", "detailed", origin="imported")
    t.plan([("P01", "Whitelist store"), ("P02", "Order filter")], "yellow", headline="imported plan, not reviewed",
           approve_after_min=30,
           brief={"verdict_reason": "Imported plan without factory review.",
                  "what_you_get": "Only whitelisted symbols can be traded around news events."})
    t.run_phase("P01", gate_fails=["lint", "lint"])
    t.run_phase("P02", gate_fails=["sast"])
    t.finish(3, 2, "filter missed crypto pairs")
    t.save()
    repo.commit(D(9, 11), {"risk/task_103_p02_0.py": (root / "risk/task_103_p02_0.py").read_text() + "# crypto pairs\n" * 30,
                           "risk/task_103_p01_0.py": "# reworked by hand\n" * 14}, "fix crypto pairs in filter",
                "Demo Human")

    # 4 — large, milestones, currently blocked on security → waiting on you
    t = Task(repo, "TASK-104", "Payout request flow", D(8), "L", "vague")
    t.plan([("P01", "Payout model", "M1"), ("P02", "Eligibility rules", "M1"), ("P03", "Request API", "M1"),
            ("P04", "Approval queue", "M2"), ("P05", "Bank details storage", "M2"), ("P06", "Notifications", "M3"),
            ("P07", "Admin report", "M3")], "yellow", questions=6, rounds=2, assumptions=4,
           headline="check A-1, A-4 and the security flag", approve_after_min=320,
           brief={"verdict_reason": "Two assumptions change payout timing; bank details are sensitive.",
                  "what_you_get": "Traders can request a payout; staff approve it in a queue.",
                  "security": [{"area": "pii", "note": "stores bank account numbers", "severity": "high"}],
                  "must_look_at": [{"ref": "A-1", "why": "payout cut-off time"},
                                   {"ref": "A-4", "why": "who can approve"}]})
    for pid in ("P01", "P02", "P03"):
        t.run_phase(pid, gate_fails=["tests"] if pid == "P02" else ())
    t.milestone("M2", minutes=60 * 20)
    t.new_claude_session()
    t.run_phase("P04")
    t.run_phase("P05", block=("security", "Bank account numbers would be stored in plain text in the payouts "
                                          "table. Encrypt with the existing KMS key, or tokenise via the PSP?",
                              None, 0))
    t.save()

    # 5 — waiting for your approval
    t = Task(repo, "TASK-105", "Weekend holding fee", D(16), "M", "partial")
    t.plan([("P01", "Fee calculation"), ("P02", "Statement line")], "green", questions=2, rounds=1,
           headline="ready", approve=False,
           brief={"what_you_get": "Positions held over the weekend are charged the configured fee."})
    t.save()

    # 6 — red brief: blocking question
    t = Task(repo, "TASK-106", "Copy-trading limits", D(17), "M", "vague")
    t.plan([("P01", "Follower limits"), ("P02", "Leader caps")], "red", questions=4, rounds=2,
           headline="Q-3 blocks: do limits apply per follower or per leader?", approve=False,
           brief={"verdict_reason": "Q-3 is blocking.", "what_you_get": "Limits for copy-trading accounts."})
    t.save()

    # 7 — still clarifying
    t = Task(repo, "TASK-107", "Dark mode for the trader report", D(19), None, "vague")
    t.ev("intake", {"detail": "vague", "size": "S", "questions": 3})
    t.s["state"], t.s["counters"]["questions"] = "clarifying", 3
    t.ev("question_round", {"round": 1, "asked": 3, "answers": []})
    t.save()

    # 8 — small, done today, two Claude sessions, no rating yet
    t = Task(repo, "TASK-108", "Rename 'Save' to 'Save draft'", D(18), "S", "detailed")
    t.plan([("P01", "Rename label")], "green", headline="ready", approve_after_min=8)
    t.run_phase("P01")
    t.finish()
    t.save()

    print(f"demo project: {root}\nrun: FACTORY_TRANSCRIPTS={root / '.transcripts'} "
          f"python3 {Path(__file__).parent / 'serve.py'} {root}")


if __name__ == "__main__":
    main()
