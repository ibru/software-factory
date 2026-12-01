"""Token usage and cost from Claude Code transcripts, attributed to factory tasks. Read-only.

Claude Code writes one transcript per session (~/.claude/projects/<project-slug>/<session>.jsonl) and one per
subagent (<session>/subagents/agent-*.jsonl, with a .meta.json naming the agent type). Every assistant
response carries `message.usage`. A factory task lists the Claude sessions bound to it, so its usage is the
usage of those sessions while it was the bound task (see `attribute`).

Cost is at Anthropic API list prices. On a Claude subscription you don't pay per token; read it as the
API-equivalent cost. Codex reviews run outside Claude Code and are not included.
"""
import glob
import json
import os
import re
import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

# USD per million tokens: (input, output, cache read). Cache writes: 1.25x input (5-minute), 2x input (1-hour).
# Fast mode doubles all rates. Source: Anthropic pricing, as of 2026-11. Override in ~/.factory/prices.json:
#   {"claude-opus-5-5": [4, 20, 0.2], ...}
PRICES = {
    "claude-fable-5-2": (8, 40, 0.20), "claude-mythos-5-2": (8, 40, 0.20),
    "claude-fable-5-1": (10, 50, 0.25), "claude-mythos-5-1": (10, 50, 0.25),
    "claude-fable-5": (10, 50, 1.00), "claude-mythos-5": (10, 50, 1.00),
    "claude-opus-5-5": (4, 20, 0.20), "claude-opus-5": (5, 25, 0.50),
    "claude-opus-4-8": (5, 25, 0.50), "claude-opus-4-7": (5, 25, 0.50), "claude-opus-4-6": (5, 25, 0.50),
    "claude-sonnet-5-5": (2, 10, 0.10), "claude-sonnet-5": (2, 10, 0.20), "claude-sonnet-4-6": (3, 15, 0.30),
    "claude-haiku-5-5": (0.10, 0.50, 0.01), "claude-haiku-4-5": (1, 5, 0.10),
}
PRICES_AS_OF = "2026-11"
FACTORY_HOME = Path(os.environ.get("FACTORY_HOME") or Path.home() / ".factory")
WINDOW_BEFORE_BIND = timedelta(minutes=30)   # /factory-plan reads code before `factory init` binds the session
WINDOW_AFTER_LAST = timedelta(minutes=60)    # after a task's last event, the session is doing something else


def prices():
    p = dict(PRICES)
    f = FACTORY_HOME / "prices.json"
    if f.exists():
        try:
            p.update({k: tuple(v) for k, v in json.loads(f.read_text()).items()})
        except (ValueError, TypeError):
            pass
    return p


def price_for(model, table):
    m = re.sub(r"\[.*?\]$", "", model or "")
    m = re.sub(r"-\d{8}$", "", m)
    if m in table:
        return table[m]
    best = max((k for k in table if m.startswith(k)), key=len, default=None)
    return table[best] if best else None


def roots():
    out = [Path.home() / ".claude" / "projects"]
    out += [Path(p) for p in os.environ.get("FACTORY_TRANSCRIPTS", "").split(os.pathsep) if p]
    return [r for r in out if r.is_dir()]


def project_slug(path):
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


# ───────────────────────── parsing (cached by mtime + size) ─────────────────────────

_cache, _lock = {}, threading.Lock()


def _ts(s):
    try:
        return datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def parse(path):
    """[{ts, model, speed, input, output, cache_read, cache_5m, cache_1h, agent}] (one per API response),
    plus timestamps of /factory-* commands the user typed."""
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return [], []
    key = (str(p), st.st_mtime_ns, st.st_size)
    with _lock:
        hit = _cache.get(str(p))
        if hit and hit[0] == key:
            return hit[1], hit[2]
    msgs, cmds = {}, []
    with open(p, "rb") as fh:
        for line in fh:
            if b'"usage"' in line:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                m = d.get("message") or {}
                u = m.get("usage")
                if d.get("type") != "assistant" or not u or m.get("model") == "<synthetic>":
                    continue
                cc = u.get("cache_creation") or {}
                c1 = cc.get("ephemeral_1h_input_tokens") or 0
                c5 = cc.get("ephemeral_5m_input_tokens")
                if c5 is None:
                    c5 = max(0, (u.get("cache_creation_input_tokens") or 0) - c1)
                msgs[m.get("id") or d.get("uuid")] = {
                    "ts": _ts(d.get("timestamp")), "model": m.get("model"), "speed": u.get("speed") or "standard",
                    "input": u.get("input_tokens") or 0, "output": u.get("output_tokens") or 0,
                    "cache_read": u.get("cache_read_input_tokens") or 0, "cache_5m": c5, "cache_1h": c1}
            elif b"command-name>/factory-" in line:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("type") == "user" and _ts(d.get("timestamp")):
                    cmds.append(_ts(d.get("timestamp")))
    out = [x for x in msgs.values() if x["ts"]]
    with _lock:
        _cache[str(p)] = (key, out, cmds)
    return out, cmds


def session_files(sid):
    """Main transcript and subagent transcripts of one Claude Code session, across all project folders."""
    main, subs = [], []
    for r in roots():
        main += glob.glob(str(r / "*" / f"{sid}.jsonl"))
        for f in glob.glob(str(r / "*" / sid / "subagents" / "*.jsonl")):
            meta = {}
            try:
                meta = json.loads(Path(f[:-6] + ".meta.json").read_text())
            except (OSError, ValueError):
                pass
            subs.append((f, meta.get("agentType") or "subagent"))
    return main, subs


def session_messages(sid):
    main, subs = session_files(sid)
    msgs, cmds = [], []
    for f in main:
        m, c = parse(f)
        msgs += [{**x, "agent": "main"} for x in m]
        cmds += c
    for f, agent in subs:
        msgs += [{**x, "agent": agent} for x in parse(f)[0]]
    return msgs, sorted(cmds), bool(main)


# ───────────────────────── money ─────────────────────────

def cost(m, table):
    p = price_for(m["model"], table)
    if not p:
        return None
    i, o, r = p
    usd = (m["input"] * i + m["cache_5m"] * i * 1.25 + m["cache_1h"] * i * 2 + m["cache_read"] * r
           + m["output"] * o) / 1e6
    return usd * (2 if m["speed"] == "fast" else 1)


class Tally:
    def __init__(self):
        self.t = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "usd": 0.0, "responses": 0,
                  "unpriced_responses": 0}

    def add(self, m, usd):
        t = self.t
        t["input"] += m["input"]
        t["output"] += m["output"]
        t["cache_read"] += m["cache_read"]
        t["cache_write"] += m["cache_5m"] + m["cache_1h"]
        t["responses"] += 1
        if usd is None:
            t["unpriced_responses"] += 1
        else:
            t["usd"] += usd

    def out(self):
        t = dict(self.t)
        t["usd"] = round(t["usd"], 4)
        t["tokens"] = t["input"] + t["output"] + t["cache_read"] + t["cache_write"]
        return t


# ───────────────────────── attribution to tasks ─────────────────────────

def _evts(s):
    return _ts(s) if s else None


def attribute(tasks):
    """tasks: [(key, events)] → {key: usage}. A session's response belongs to the task the session was bound to
    at that moment: from just before the binding (the /factory-* command that led to it, at most 30 min earlier)
    until the next task bound in the same session, and no later than 60 min after the task's last event."""
    table = prices()
    by_session = defaultdict(list)          # sid → [(bind_ts, key, last_ts, events)]
    for key, events in tasks:
        sids = defaultdict(list)
        for e in events:
            a = (e.get("actor") or {}).get("claude_session")
            b = (e.get("data") or {}).get("claude_session") if e.get("type") == "session_bound" else None
            for sid in {a, b} - {None}:
                sids[sid].append(_evts(e.get("ts")))
        last = max((_evts(e.get("ts")) for e in events if e.get("ts")), default=None)
        for sid, tss in sids.items():
            tss = [t for t in tss if t]
            if tss:
                by_session[sid].append((min(tss), key, last, events))
    result = {key: {"total": Tally(), "stage": defaultdict(Tally), "agent": defaultdict(Tally),
                    "model": defaultdict(Tally), "day": defaultdict(float), "sessions_found": 0,
                    "sessions_missing": 0} for key, _ in tasks}
    for sid, binds in by_session.items():
        binds.sort(key=lambda x: x[0])
        msgs, cmds, found = session_messages(sid)
        for _, key, _, _ in binds:
            result[key]["sessions_found" if found else "sessions_missing"] += 1
        starts = []
        for bind, key, last, events in binds:
            before = [c for c in cmds if bind - WINDOW_BEFORE_BIND <= c <= bind]
            starts.append((min(before) if before else bind - timedelta(minutes=2), key, last, events))
        for m in msgs:
            owner = None
            for i, (start, key, last, events) in enumerate(starts):
                end = starts[i + 1][0] if i + 1 < len(starts) else None
                if m["ts"] >= start and (end is None or m["ts"] < end) and (last is None or m["ts"] <= last + WINDOW_AFTER_LAST):
                    owner = (key, events)
            if not owner:
                continue
            key, events = owner
            usd = cost(m, table)
            r = result[key]
            r["total"].add(m, usd)
            r["stage"][stage_of(m["ts"], events)].add(m, usd)
            r["agent"][m["agent"]].add(m, usd)
            r["model"][m["model"]].add(m, usd)
            r["day"][m["ts"].strftime("%Y-%m-%d")] += usd or 0
    out = {}
    for key, r in result.items():
        out[key] = {"total": r["total"].out(),
                    "by_stage": {k: v.out() for k, v in r["stage"].items()},
                    "by_agent": {k: v.out() for k, v in r["agent"].items()},
                    "by_model": {k: v.out() for k, v in r["model"].items()},
                    "by_day": {k: round(v, 4) for k, v in sorted(r["day"].items())},
                    "sessions_found": r["sessions_found"], "sessions_missing": r["sessions_missing"]}
    return out


def stage_of(t, events):
    """planning until the first phase starts; then the phase that last started or resumed; 'after finish'."""
    stage = "planning"
    for e in events:
        et = _evts(e.get("ts"))
        if not et or et > t:
            break
        if e.get("type") in ("start_phase", "resume"):
            stage = (e.get("data") or {}).get("phase") or e.get("phase") or stage
        elif e.get("type") == "finish":
            stage = "after finish"
    return stage


# ───────────────────────── whole project (every session, slow first time) ─────────────────────────

_scans = {}


def project_usage(repo):
    """All Claude Code usage in a project folder, factory or not. Scans in the background on first call."""
    slug = project_slug(Path(repo).resolve())
    st = _scans.get(slug)
    now = datetime.now(timezone.utc)
    if st is None:
        st = _scans[slug] = {"status": "scanning", "at": now}
        threading.Thread(target=_scan, args=(slug,), daemon=True).start()
    elif st["status"] == "done" and st["at"] < now - timedelta(seconds=60):
        st["at"] = now                       # keep serving the last result while it refreshes
        threading.Thread(target=_scan, args=(slug,), daemon=True).start()
    return {k: v for k, v in st.items() if k != "at"}


def _scan(slug):
    table, total, day, files = prices(), Tally(), defaultdict(float), 0
    for r in roots():
        d = r / slug
        if not d.is_dir():
            continue
        for f in glob.glob(str(d / "*.jsonl")) + glob.glob(str(d / "*" / "subagents" / "*.jsonl")):
            files += 1
            for m in parse(f)[0]:
                usd = cost(m, table)
                total.add(m, usd)
                day[m["ts"].strftime("%Y-%m-%d")] += usd or 0
    _scans[slug] = {"status": "done", "at": datetime.now(timezone.utc), "files": files, "total": total.out(),
                    "by_day": {k: round(v, 4) for k, v in sorted(day.items())}}
