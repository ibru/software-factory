#!/usr/bin/env python3
"""Software factory dashboard: a local, read-only web app over the factory's audit files.

    python3 dashboard/serve.py            # http://127.0.0.1:8765
    python3 dashboard/serve.py --port 9000 --no-open

It reads, never writes:
  ~/.factory/index.jsonl, ~/.factory/sessions.jsonl, ~/.factory/archive/   (which projects exist)
  <repo>/tmp/<TASK>/state.json, events.jsonl, results/*.json, *.md       (one project's tasks)
and runs read-only git commands (rev-list, show, log) to measure rework after a task finished.
Standard library only. Binds to 127.0.0.1 and refuses other Host headers.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import threading
import webbrowser
from collections import Counter, defaultdict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.dont_write_bytecode = True     # keep the kit folder free of __pycache__
sys.path.insert(0, str(Path(__file__).resolve().parent))
import usage  # noqa: E402

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("FACTORY_HOME") or Path.home() / ".factory")
TEXT_EXT = {".md", ".json", ".jsonl", ".txt", ".log", ".yaml", ".yml", ".diff", ".patch"}
MAX_FILE = 400_000
PHASE_ORDER = ["pending", "building", "review_r1", "fixing", "review_r2", "gates", "done", "blocked"]
TASK_ORDER = ["intake", "clarifying", "drafting", "in_review", "awaiting_approval", "approved", "implementing",
              "done", "discarded"]
HUMAN_EVENTS = {"approve", "adjust", "unblock", "milestone_ok", "rename", "discard", "feedback"}


# ───────────────────────── small helpers ─────────────────────────

def jsonl(p):
    out = []
    try:
        for line in Path(p).read_text().splitlines():
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def jload(p):
    try:
        return json.loads(Path(p).read_text())
    except (OSError, ValueError):
        return None


def ts(s):
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def hours(a, b):
    a, b = ts(a), ts(b)
    return round((b - a).total_seconds() / 3600, 2) if a and b else None


def git(repo, *args):
    try:
        r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, timeout=20)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def verify_chain(events):
    """Same rule as `factory verify`: sha256 of the canonical line without `hash`, chained by prev_hash."""
    prev = "GENESIS"
    for i, e in enumerate(events):
        body = {k: v for k, v in e.items() if k != "hash"}
        h = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"),
                                      ensure_ascii=False).encode()).hexdigest()
        if e.get("prev_hash") != prev or e.get("hash") != h:
            return {"ok": False, "broken_at": e.get("seq", i + 1)}
        prev = h
    return {"ok": True, "events": len(events)}


def who(e):
    """human: steps you took or prompts you typed; agent: CLI calls by the agent; hook: session metadata."""
    a = (e.get("actor") or {}).get("type") or "agent"
    if a == "human" or e.get("type") in HUMAN_EVENTS or e.get("type") == "user_prompt":
        return "human"
    return "hook" if a == "hook" else "agent"


def next_action(s):
    """Mirror of the CLI's next_action (kept small; the CLI is the source of truth)."""
    t, st = s.get("task_id"), s.get("state")
    if st == "clarifying":
        return {"by": "human", "text": "Answer the agent's questions in the chat"}
    if st == "awaiting_approval":
        if s.get("verdict") == "red":
            return {"by": "human", "text": "Answer the blocking questions in the brief"}
        return {"by": "human", "text": f"/factory-approve {t}  or  /factory-adjust {t} …"}
    if st == "approved":
        return {"by": "agent", "text": f"/factory-run {t}"}
    if st == "implementing":
        for p in s.get("phases", []):
            if p.get("state") == "blocked":
                q = next((b.get("question") for b in s.get("blockers", [])
                          if b.get("phase") == p["id"] and not b.get("answer")), "")
                return {"by": "human", "text": f"/factory-answer {t} {p['id']} …", "why": q}
        return {"by": "agent", "text": f"/factory-run {t}"}
    if st == "done":
        if s.get("prs"):
            return {"by": "human", "text": "Review the PR(s)"}
        return {"by": "human", "text": f"Optional: /factory-pr {t}"}
    if st == "discarded":
        return {"by": "-", "text": "Discarded"}
    return {"by": "agent", "text": f"/factory-plan … {t}"}


# ───────────────────────── projects ─────────────────────────

def project_list(extra=None):
    repos = {}

    def add(path, last=None):
        if not path:
            return
        r = repos.setdefault(path, {"path": path, "last": None})
        if last and (r["last"] is None or last > r["last"]):
            r["last"] = last

    for x in jsonl(HOME / "index.jsonl"):
        add(x.get("repo"), x.get("updated"))
    for x in jsonl(HOME / "sessions.jsonl"):
        add(x.get("repo"), x.get("ts"))
    for p in extra or []:
        add(p)
    out = []
    for r in repos.values():
        root = Path(r["path"])
        tmp = root / "tmp"
        n = sum(1 for d in tmp.iterdir() if (d / "state.json").exists()) if tmp.is_dir() else 0
        out.append({**r, "name": root.name, "exists": root.is_dir(), "tasks": n})
    out.sort(key=lambda r: r["last"] or "", reverse=True)
    return out


def task_dirs(root):
    """Live task folders in <repo>/tmp plus archived ones for the same repo name."""
    seen, out = set(), []
    tmp = root / "tmp"
    if tmp.is_dir():
        for d in sorted(tmp.iterdir()):
            if d.is_dir() and (d / "state.json").exists():
                out.append((d, "live"))
                seen.add(d.name)
    arch = HOME / "archive" / root.name
    if arch.is_dir():
        for d in sorted(arch.iterdir()):
            if d.is_dir() and (d / "state.json").exists() and d.name not in seen:
                out.append((d, "discarded" if "-discarded-" in d.name else "archived"))
    return out


# ───────────────────────── one task ─────────────────────────

def follow_up(root, s, events):
    """Rework: commits after finish_sha with no Factory-Task trailer (made by hand or outside the factory)
    that touch files this task changed."""
    fin = s.get("finish_sha")
    res = {"commits": 0, "lines": 0, "files": []}
    if not fin or s.get("origin") == "adopted":
        return res
    files = {f for e in events if e.get("type") == "commit" for f in e["data"].get("files") or []}
    if not files:
        return res
    hit_files = set()
    log = git(root, "log", "--format=%x1e%H%x1f%B%x1f", "--numstat", f"{fin}..HEAD")
    for chunk in log.split("\x1e")[1:]:
        parts = chunk.split("\x1f")
        if len(parts) < 3 or "Factory-Task:" in parts[1]:
            continue
        hit = 0
        for row in parts[2].splitlines():
            cols = row.split("\t")
            if len(cols) == 3 and cols[2] in files:
                hit += sum(int(x) for x in cols[:2] if x.isdigit())
                hit_files.add(cols[2])
        if hit:
            res["commits"] += 1
            res["lines"] += hit
    res["files"] = sorted(hit_files)
    return res


def results_of(d):
    out = []
    rd = d / "results"
    if rd.is_dir():
        for f in sorted(rd.glob("*.json")):
            j = jload(f)
            if isinstance(j, dict):
                j["_file"] = f"results/{f.name}"
                out.append(j)
    return out


def summarize(root, d, where, with_git=True):
    s = jload(d / "state.json") or {}
    ev = jsonl(d / "events.jsonl")
    res = results_of(d)
    types = Counter(e.get("type") for e in ev)
    state = "discarded" if where == "discarded" else s.get("state")

    # waiting for the human: plan ready → approve, block → unblock
    waits, pending_since = [], None
    plan_ready = None
    blocks_open = {}
    for e in ev:
        t, data = e.get("type"), e.get("data") or {}
        if t in ("plan_reviewed", "plan_review_skipped"):
            plan_ready = e.get("ts")
        elif t == "approve" and plan_ready:
            waits.append({"kind": "approval", "h": hours(plan_ready, e.get("ts"))})
            plan_ready = None
        elif t == "adjust":
            plan_ready = None
        elif t == "block":
            blocks_open[data.get("phase")] = e.get("ts")
        elif t == "unblock" and data.get("phase") in blocks_open:
            waits.append({"kind": "answer", "h": hours(blocks_open.pop(data.get("phase")), e.get("ts"))})
    if plan_ready and state == "awaiting_approval":
        pending_since = plan_ready
    if blocks_open:
        pending_since = min(blocks_open.values())

    gate_runs = [e for e in ev if e.get("type") == "gate_result"]
    first_try = {}
    for g in gate_runs:
        ph = (g.get("data") or {}).get("phase")
        first_try.setdefault(ph, bool((g.get("data") or {}).get("all_green")))
    gate_fail = Counter()
    gate_total = defaultdict(Counter)
    for g in gate_runs:
        for name, r in ((g.get("data") or {}).get("results") or {}).items():
            gate_total[name][r] += 1
            if r == "fail":
                gate_fail[name] += 1

    commits = [e for e in ev if e.get("type") == "commit"]
    after_approval, prompts_after = False, 0
    for e in ev:
        if e.get("type") == "approve":
            after_approval = True
        if e.get("type") == "user_prompt" and after_approval and \
                not ((e.get("data") or {}).get("slash") or "").startswith("factory-"):
            prompts_after += 1

    plan_res = [r for r in res if r.get("kind") == "plan"]
    brief = plan_res[-1] if plan_res else None
    reviews = Counter()
    for r in res:
        if r.get("kind") == "run":
            for rv in (r.get("data") or {}).get("reviews") or []:
                for k in ("critical", "should", "nice", "rejected"):
                    reviews[k] += rv.get(k) or 0
    pd = (brief or {}).get("data") or {}
    tss = [e.get("ts") for e in ev if e.get("ts")]
    claude_sessions = set(s.get("claude_sessions") or [])
    claude_sessions |= {(e.get("actor") or {}).get("claude_session") for e in ev} - {None}
    phases = s.get("phases") or []
    counters = s.get("counters") or {}
    return {
        "task_id": s.get("task_id") or d.name, "dir": d.name, "where": where, "title": s.get("title"),
        "state": state, "size": s.get("size"), "detail": s.get("detail"), "verdict": s.get("verdict"),
        "origin": s.get("origin"), "created": s.get("created") or (tss[0] if tss else None),
        "updated": s.get("updated") or (tss[-1] if tss else None),
        "duration_h": hours(tss[0], tss[-1]) if tss else None,
        "phases": [{"id": p.get("id"), "title": p.get("title"), "state": p.get("state"),
                    "milestone": p.get("milestone"), "sessions": len(p.get("sessions") or []),
                    "gate_reds": p.get("gate_reds", 0)} for p in phases],
        "phases_done": sum(1 for p in phases if p.get("state") == "done"),
        "question_rounds": counters.get("question_rounds", 0), "questions": counters.get("questions", 0),
        "assumptions": counters.get("assumptions", 0), "adjust": counters.get("adjust", 0),
        "approved": s.get("approved"),
        "plan_lines_edited": (s.get("approved") or {}).get("plan_lines_edited_after_review"),
        "commits": len(commits), "commit_lines": sum((c.get("data") or {}).get("lines") or 0 for c in commits),
        "commits_plain_git": sum(1 for c in commits if (c.get("data") or {}).get("via") == "git"),
        "decisions": types["decide"], "resumes": types["resume"], "compactions": types["compact"],
        "agent_edits": types["agent_edit"], "user_prompts": types["user_prompt"],
        "prompts_after_approval": prompts_after,
        "blocks": dict(Counter((e.get("data") or {}).get("reason") for e in ev if e.get("type") == "block")),
        "gate_runs": len(gate_runs), "gate_reds": sum(1 for g in gate_runs if not (g.get("data") or {}).get("all_green")),
        "gates_first_try": first_try, "gate_fail": dict(gate_fail),
        "gate_total": {k: dict(v) for k, v in gate_total.items()},
        "waits": waits, "waiting_since": pending_since,
        "reviews": dict(reviews),
        "brief": {"headline": brief.get("headline"), "verdict_reason": pd.get("verdict_reason"),
                  "what_you_get": pd.get("what_you_get"), "must_look_at": pd.get("must_look_at") or [],
                  "assumptions": pd.get("assumptions") or [], "security": pd.get("security") or [],
                  "plan_reviews": pd.get("reviews") or {}, "confidence": pd.get("confidence") or {}}
        if brief else None,
        "feedback": s.get("feedback"), "prs": s.get("prs") or [],
        "claude_sessions": sorted(claude_sessions), "events": len(ev),
        "chain": verify_chain(ev),
        "follow_up": follow_up(root, {**s, "task_id": s.get("task_id") or d.name}, ev) if with_git else None,
        "next": next_action({**s, "state": state}),
    }


# ───────────────────────── one project ─────────────────────────

def project(path):
    root = Path(path).expanduser().resolve()
    if not root.is_dir():
        return {"error": f"not a folder: {root}"}
    tasks, activity, task_events = [], defaultdict(Counter), []
    for d, where in task_dirs(root):
        tasks.append(summarize(root, d, where))
        evs = jsonl(d / "events.jsonl")
        task_events.append((d.name, evs))
        for e in evs:
            day = (e.get("ts") or "")[:10]
            if day:
                activity[day][who(e)] += 1
    used = usage.attribute(task_events)
    for t in tasks:
        t["usage"] = used.get(t["dir"])
    sessions_outside = [x for x in jsonl(HOME / "sessions.jsonl")
                        if x.get("repo") and Path(x["repo"]).resolve() == root]
    cfg = jload(root / ".factory" / "config.json") or {}
    rules_dir = root / "ai-rules"
    agg = aggregate(tasks)
    agg["sessions_outside_tasks"] = len({x.get("claude_session") for x in sessions_outside if x.get("type") ==
                                         "session_start"})
    return {
        "path": str(root), "name": root.name, "demo": (root / ".factory-demo").exists(), "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "branch": git(root, "rev-parse", "--abbrev-ref", "HEAD"), "head": git(root, "rev-parse", "--short", "HEAD"),
        "setup": {"agents_md": (root / "AGENTS.md").exists(), "config": bool(cfg),
                  "gates": sorted((cfg.get("gates") or {}).keys()),
                  "ai_rules": len(list(rules_dir.glob("*.md"))) if rules_dir.is_dir() else 0},
        "tasks": sorted(tasks, key=lambda t: t["updated"] or "", reverse=True),
        "activity": [{"day": k, **v} for k, v in sorted(activity.items())],
        "sessions_outside": sessions_outside[-200:],
        "summary": agg,
    }


def median(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else round((xs[m - 1] + xs[m]) / 2, 2)


def aggregate(tasks):
    by_state = Counter(t["state"] for t in tasks)
    planned = [t for t in tasks if t["brief"] or t["approved"]]
    approved = [t for t in tasks if t["approved"] or t["state"] in ("implementing", "done")]
    first_try = [v for t in tasks for v in t["gates_first_try"].values()]
    gate_total = defaultdict(Counter)
    for t in tasks:
        for k, v in t["gate_total"].items():
            gate_total[k].update(v)
    blocks = Counter()
    for t in tasks:
        blocks.update(t["blocks"])
    ratings_p = [t["feedback"]["plan"] for t in tasks if t["feedback"] and t["feedback"].get("plan")]
    ratings_i = [t["feedback"]["impl"] for t in tasks if t["feedback"] and t["feedback"].get("impl")]
    done = [t for t in tasks if t["state"] == "done"]
    fu = [t for t in done if t["follow_up"] and t["follow_up"]["commits"]]
    waits_a = [w["h"] for t in tasks for w in t["waits"] if w["kind"] == "approval"]
    waits_b = [w["h"] for t in tasks for w in t["waits"] if w["kind"] == "answer"]
    sessions = set()
    for t in tasks:
        sessions |= set(t["claude_sessions"])
    return {
        "tasks": len(tasks), "by_state": dict(by_state),
        "by_size": dict(Counter(t["size"] or "?" for t in tasks)),
        "by_verdict": dict(Counter(t["verdict"] for t in planned if t["verdict"])),
        "approved_without_adjust": sum(1 for t in approved if not t["adjust"]), "approved": len(approved),
        "question_rounds": sum(t["question_rounds"] for t in tasks),
        "gate_first_try_green": sum(first_try), "gate_phases": len(first_try),
        "gate_total": {k: dict(v) for k, v in gate_total.items()},
        "blocks": dict(blocks),
        "commits": sum(t["commits"] for t in tasks), "commit_lines": sum(t["commit_lines"] for t in tasks),
        "rating_plan": round(sum(ratings_p) / len(ratings_p), 1) if ratings_p else None,
        "rating_impl": round(sum(ratings_i) / len(ratings_i), 1) if ratings_i else None,
        "ratings": len(ratings_p) + len(ratings_i),
        "done": len(done), "done_with_follow_up": len(fu),
        "follow_up_lines": sum(t["follow_up"]["lines"] for t in fu),
        "median_wait_approval_h": median(waits_a), "median_wait_answer_h": median(waits_b),
        "waiting_on_you": sum(1 for t in tasks if t["next"]["by"] == "human" and t["state"] != "done"),
        "claude_sessions": len(sessions),
        "resumes": sum(t["resumes"] for t in tasks), "compactions": sum(t["compactions"] for t in tasks),
        "chain_broken": [t["task_id"] for t in tasks if not t["chain"]["ok"]],
        "usage": usage_totals(tasks),
    }


def usage_totals(tasks):
    tot = defaultdict(float)
    stage, agent, day = defaultdict(float), defaultdict(float), defaultdict(float)
    sessions_missing = 0
    for t in tasks:
        u = t.get("usage")
        if not u:
            continue
        for k, v in u["total"].items():
            tot[k] += v
        for k, v in u["by_stage"].items():
            stage["planning" if k == "planning" else "after finish" if k == "after finish" else "implementation"] += v["usd"]
        for k, v in u["by_agent"].items():
            agent[k] += v["usd"]
        for k, v in u["by_day"].items():
            day[k] += v
        sessions_missing += u["sessions_missing"]
    done = [t for t in tasks if t["state"] == "done" and t.get("usage") and t["usage"]["total"]["responses"]]
    return {"total": {k: round(v, 4) for k, v in tot.items()},
            "by_stage": {k: round(v, 4) for k, v in stage.items()},
            "by_agent": {k: round(v, 4) for k, v in agent.items()},
            "by_day": {k: round(v, 4) for k, v in sorted(day.items())},
            "median_done_task_usd": median([t["usage"]["total"]["usd"] for t in done]),
            "sessions_missing": sessions_missing, "prices_as_of": usage.PRICES_AS_OF}


def task_detail(path, dirname):
    root = Path(path).expanduser().resolve()
    dirs = task_dirs(root)
    for d, where in dirs:
        if d.name == dirname:
            summary = summarize(root, d, where)
            # usage is attributed across all tasks (they can share Claude sessions), then this one is picked
            summary["usage"] = usage.attribute([(x.name, jsonl(x / "events.jsonl")) for x, _ in dirs]).get(d.name)
            files = []
            for f in sorted(d.rglob("*"), key=lambda f: (len(f.relative_to(d).parts) > 1, str(f))):
                rel = f.relative_to(d).as_posix()
                if f.is_file() and f.suffix in TEXT_EXT and not rel.startswith(".") and f.stat().st_size <= MAX_FILE:
                    files.append({"path": rel, "size": f.stat().st_size})
            return {"summary": summary, "state": jload(d / "state.json"),
                    "events": jsonl(d / "events.jsonl"), "results": results_of(d), "files": files}
    return {"error": f"no task folder {dirname}"}


def task_file(path, dirname, rel):
    root = Path(path).expanduser().resolve()
    for d, _ in task_dirs(root):
        if d.name == dirname:
            f = (d / rel).resolve()
            if d.resolve() not in f.parents or f.suffix not in TEXT_EXT or not f.is_file() \
                    or f.stat().st_size > MAX_FILE:
                return None
            return f.read_text(errors="replace")
    return None


# ───────────────────────── http ─────────────────────────

class Handler(BaseHTTPRequestHandler):
    extra_projects = []

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            return self.send(403, '{"error":"local only"}')
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/index.html"):
                return self.send(200, (HERE / "index.html").read_bytes(), "text/html")
            if u.path == "/api/projects":
                return self.send(200, json.dumps(project_list(self.extra_projects)))
            if u.path == "/api/project":
                return self.send(200, json.dumps(project(q.get("path", ""))))
            if u.path == "/api/task":
                return self.send(200, json.dumps(task_detail(q.get("path", ""), q.get("id", ""))))
            if u.path == "/api/project-usage":
                return self.send(200, json.dumps(usage.project_usage(q.get("path", ""))))
            if u.path == "/api/file":
                text = task_file(q.get("path", ""), q.get("id", ""), q.get("rel", ""))
                return self.send(200 if text is not None else 404, text or "not available", "text/plain")
            return self.send(404, '{"error":"not found"}')
        except Exception as e:  # keep serving; show the error in the page
            return self.send(500, json.dumps({"error": f"{type(e).__name__}: {e}"}))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-open", action="store_true", help="don't open the browser")
    ap.add_argument("projects", nargs="*", help="extra project folders to list (besides ~/.factory/index.jsonl)")
    a = ap.parse_args()
    Handler.extra_projects = [str(Path(p).expanduser().resolve()) for p in a.projects]
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    url = f"http://127.0.0.1:{a.port}/"
    print(f"Software factory dashboard: {url}   (read-only; Ctrl+C to stop)")
    if not a.no_open:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    sys.exit(main())
