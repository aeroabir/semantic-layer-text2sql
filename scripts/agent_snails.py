"""SNAILS eval: same tool-using SQL agent, three context arms, Native vs Least identifier naturalness.

Arms (only the content returned by list/search/describe differs):
  raw  -- table/column names, types, row counts; name-substring search
  prof -- raw + data profile (null/distinct counts, value lists, min/max) + joins inferred from value overlap;
          FTS search over names and categorical values
  kg   -- prof + vendor-shipped metadata (SAP Business One table/column descriptions; SBOD only)
Scoring by execution on the level's DB: every gold column (as a value multiset) must appear in the agent's
result with the same row count.

Usage: .venv\\Scripts\\python.exe scripts\\agent_snails.py --model gpt-4.1 [--arms raw,prof,kg] [--levels native,least]
       [--dbs NTSB,SBODemoUS] [--limit 5] [--workers 16]
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import datetime as dt
import json
import math
import re
import sqlite3
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from llm import STATS, chat  # noqa: E402

B = ROOT / "benchmarks"
LAYERS = ROOT / "out" / "snails_layers"
LEVEL_DB = {"native": B / "snails_db", "least": B / "snails_db_least"}
MAX_TURNS, ROW_PREVIEW, RESULT_CHARS, SQL_SECS = 20, 50, 8000, 30

SYSTEM = """You answer questions about a SQLite database by querying it (read-only SELECT only).
Table and column names may be abbreviated or cryptic; inspect the schema and data to find what you need.
Use list_tables / search_tables to find tables, describe_table to see columns, run_sql to explore and test.
When done, call final_answer with (1) a concise answer and (2) the single SQLite SELECT whose result directly
answers the question (return exactly the requested values; no extra explanatory columns unless asked).
Do not ask follow-up questions; make reasonable assumptions."""

TOOLS = [
    {"type": "function", "function": {"name": "list_tables", "description": "List all tables in scope with row counts.",
     "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "search_tables", "description": "Search tables relevant to a keyword or phrase.",
     "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {"name": "describe_table", "description": "Describe one table's columns (and what is known about them).",
     "parameters": {"type": "object", "properties": {"table": {"type": "string"}}, "required": ["table"]}}},
    {"type": "function", "function": {"name": "run_sql", "description": f"Run one read-only SQLite SELECT; returns up to {ROW_PREVIEW} rows.",
     "parameters": {"type": "object", "properties": {"sql": {"type": "string"}}, "required": ["sql"]}}},
    {"type": "function", "function": {"name": "final_answer", "description": "Give the final answer and the SQL that produces it.",
     "parameters": {"type": "object", "properties": {"answer": {"type": "string"}, "sql": {"type": "string"}},
                    "required": ["answer", "sql"]}}},
]
STOP = {"the", "a", "an", "of", "for", "in", "on", "and", "or", "to", "by", "with", "list", "show", "me", "all", "get",
        "how", "many", "what", "which", "table", "tables", "is", "are", "do", "we", "have", "data", "that", "were", "was",
        "each", "find", "give", "their", "there", "from", "number", "name", "names"}
_local = threading.local()


def conn(path: Path) -> sqlite3.Connection:
    cache = _local.__dict__.setdefault("c", {})
    if path not in cache:
        cache[path] = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    return cache[path]


def run_sql(db: Path, sql: str, max_rows: int):
    s = sql.strip().rstrip(";").strip()
    if not re.match(r"(?is)^\s*(with|select)\b", s) or ";" in s:
        raise ValueError("only a single SELECT/WITH statement is allowed")
    c = conn(db)
    deadline = time.time() + SQL_SECS
    c.set_progress_handler(lambda: 1 if time.time() > deadline else 0, 20000)
    try:
        cur = c.execute(s)
        return [d[0] for d in cur.description], cur.fetchmany(max_rows)
    finally:
        c.set_progress_handler(None, 0)


def _words(q):
    return [w for w in re.findall(r"[a-z0-9]+", q.lower()) if w not in STOP and len(w) > 1]


class View:
    def __init__(self, arm: str, layer: Path, scope: list[str]):
        self.arm, self.layer, self.scope = arm, layer, {t.lower(): t for t in scope}

    def _c(self):
        return conn(self.layer)

    def _rows(self):
        return {t: n for t, n in self._c().execute("SELECT name, rows FROM raw_tbl") if t.lower() in self.scope}

    def _label(self, t):
        if self.arm != "kg":
            return ""
        r = self._c().execute("SELECT label FROM kg_tbl WHERE name=?", (t,)).fetchone()
        return f" -- {r[0]}" if r and r[0] else ""

    def list_tables(self):
        return "\n".join(f"{t} ({n} rows){self._label(t)}" for t, n in sorted(self._rows().items()))

    def search(self, query: str, k: int = 12) -> str:
        words = _words(query)
        if not words:
            return "Provide a more specific keyword."
        rows, c = self._rows(), self._c()
        sc = collections.Counter()
        if self.arm == "raw":
            for w in words:
                w = w[:-1] if w.endswith("s") and len(w) > 3 else w
                for (t,) in c.execute("SELECT name FROM raw_tbl WHERE name LIKE ?", (f"%{w}%",)):
                    sc[t] += 3
                for (t,) in c.execute("SELECT DISTINCT tbl FROM raw_col WHERE name LIKE ?", (f"%{w}%",)):
                    sc[t] += 1
        else:
            cols = "{names vals labels}" if self.arm == "kg" else "{names vals}"
            weights = "bm25(kg_fts,0,2,1,4)" if self.arm == "kg" else "bm25(kg_fts,0,2,1,0)"
            match = f"{cols} : (" + " OR ".join(f'"{w}"*' for w in words) + ")"
            for t, bm in c.execute(f"SELECT tbl, {weights} FROM kg_fts WHERE kg_fts MATCH ? ORDER BY 2 LIMIT 100", (match,)):
                sc[t] += -bm
        ranked = [t for t in sorted(sc, key=lambda t: (-sc[t] - 0.2 * math.log10(rows.get(t, 0) + 1), t)) if t in rows][:k]
        return "\n".join(f"{t} ({rows[t]} rows){self._label(t)}" for t in ranked) or "(no matches)"

    def describe(self, table: str) -> str:
        t = self.scope.get(table.strip().strip('"`[]').split(".")[-1].lower())
        if not t:
            return f"Unknown table {table!r}. Use list_tables or search_tables."
        c = self._c()
        n = c.execute("SELECT rows FROM raw_tbl WHERE name=?", (t,)).fetchone()[0]
        out = [f"TABLE {t} ({n} rows){self._label(t)}", "COLUMNS:"]
        meta = {r[0]: r[1:] for r in c.execute("SELECT name, label, nn, nd, minv, maxv, vals FROM kg_col WHERE tbl=?", (t,))}
        for name, ty in c.execute("SELECT name, type FROM raw_col WHERE tbl=? ORDER BY pos", (t,)):
            s = f"{name} {ty}"
            if self.arm != "raw" and name in meta:
                lab, nn, nd, mn, mx, vals = meta[name]
                if self.arm == "kg" and lab:
                    s += f" -- {lab}"
                if nn is not None:
                    s += f" [non-null {nn}, distinct {nd}"
                    if vals:
                        v = json.loads(vals)
                        s += "; values " + ", ".join(f"{a!r}({b})" for a, b in v[:15]) + (" ..." if len(v) > 15 else "")
                    elif nd:
                        s += f"; range {mn} .. {mx}"
                    s += "]"
            out.append(s)
        if self.arm != "raw":
            js = c.execute("SELECT src, scol, dst, dcol, card, cover FROM kg_join WHERE src=? OR dst=? "
                           "ORDER BY card LIKE 'n:n%', cover DESC", (t, t)).fetchall()
            js = [j for j in js if j[0].lower() in self.scope and j[2].lower() in self.scope][:30]
            if js:
                out.append("LIKELY JOINS (inferred from value overlap):")
                for a, ac, b, bc, cd, cv in js:
                    on = " AND ".join(f"{a}.{x} = {b}.{y}" for x, y in zip(ac.split(" + "), bc.split(" + ")))
                    out.append(f"{on}  [{cd}, overlap {cv:.0%}]")
        return "\n".join(out)


def fmt(cols, rows, more):
    text = " | ".join(cols) + "\n" + "\n".join(" | ".join(str(v) for v in r) for r in rows)
    if len(text) > RESULT_CHARS:
        text = text[:RESULT_CHARS] + "\n...(truncated)"
    return text + ("\n(more rows exist)" if more else "") + ("" if rows else "(no rows)")


def run_agent(view: View, db: Path, q: str, model: str) -> dict:
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": q}]
    extra = {"reasoning_effort": "none"} if model.startswith(("gpt-5", "gpt-6")) else {}
    trace, final = [], None
    for turn in range(MAX_TURNS):
        msg = chat(msgs, model=model, tools=TOOLS, **extra)["choices"][0]["message"]
        msgs.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
        calls = msg.get("tool_calls") or []
        if not calls:
            msgs.append({"role": "user", "content": "Call final_answer with your answer and SQL."})
            continue
        for call in calls:
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            if name == "list_tables":
                res = view.list_tables()
            elif name == "search_tables":
                res = view.search(args.get("query", ""))
            elif name == "describe_table":
                res = view.describe(args.get("table", ""))
            elif name == "run_sql":
                try:
                    cols, rows = run_sql(db, args.get("sql", ""), ROW_PREVIEW + 1)
                    res = fmt(cols, rows[:ROW_PREVIEW], len(rows) > ROW_PREVIEW)
                except Exception as e:  # noqa: BLE001
                    res = f"ERROR: {str(e)[:500]}"
            elif name == "final_answer":
                final, res = args, "ok"
            else:
                res = f"unknown tool {name}"
            trace.append({"tool": name, "args": args, "result": res[:300]})
            msgs.append({"role": "tool", "tool_call_id": call["id"], "content": res})
        if final is not None:
            break
        if turn == MAX_TURNS - 3:
            msgs.append({"role": "user", "content": "You are almost out of steps; call final_answer now."})
    return {"final": final, "trace": trace, "calls": len(trace)}


def norm(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return round(float(v), 2)
    if isinstance(v, str):
        s = v.strip().lower()
        try:
            return round(float(s), 2)
        except ValueError:
            return s
    return v


def exec_match(db: Path, gold_sql: str, agent_sql: str | None):
    if not agent_sql:
        return False, "no sql"
    gc, gr = run_sql(db, gold_sql, 20000)
    try:
        ac, ar = run_sql(db, agent_sql, 20000)
    except Exception as e:  # noqa: BLE001
        return False, f"agent sql error: {str(e)[:200]}"
    if len(gr) != len(ar):
        return False, f"rows gold={len(gr)} agent={len(ar)}"
    acols = [sorted(map(norm, col), key=repr) for col in zip(*ar)] if ar else []
    for i, name in enumerate(gc):
        if ar and sorted((norm(r[i]) for r in gr), key=repr) not in acols:
            return False, f"gold column {name!r} not found"
    return True, "match"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gpt-4.1")
    ap.add_argument("--arms", default="raw,prof,kg")
    ap.add_argument("--levels", default="native,least")
    ap.add_argument("--dbs", default="")
    ap.add_argument("--limit", type=int, default=0, help="questions per DB/module (0 = all)")
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--retry", default="", help="existing run dir: rerun only crashed jobs and merge in place")
    a = ap.parse_args()
    items = [json.loads(x) for x in open(B / "snails_eval.jsonl", encoding="utf-8")]
    if a.dbs:
        items = [i for i in items if i["db"] in a.dbs.split(",")]
    if a.limit:
        cnt = collections.Counter()
        items = [i for i in items if (cnt.update([i["id"].split("#")[0]]) or cnt[i["id"].split("#")[0]] <= a.limit)]
    scope = json.loads((B / "snails_scope.json").read_text())
    arms, levels = a.arms.split(","), a.levels.split(",")
    # kg == prof wherever no vendor metadata exists (all DBs except SBOD) -> run kg on SBOD only
    jobs = [(i, arm, lv) for i in items for lv in levels for arm in arms if not (arm == "kg" and i["db"] != "SBODemoUS")]
    kept = []
    if a.retry:
        run_dir = Path(a.retry)
        prev = [json.loads(x) for x in open(run_dir / "results.jsonl", encoding="utf-8")]
        kept = [r for r in prev if not r["why"].startswith("crash")]
        crashed = {(r["id"], r["arm"], r["level"]) for r in prev if r["why"].startswith("crash")}
        jobs = [j for j in jobs if (j[0]["id"], j[1], j[2]) in crashed]
        a.model = run_dir.name.split("-", 3)[-1]
    else:
        run_dir = ROOT / "out" / "runs" / f"snails-{dt.datetime.now():%Y%m%d-%H%M%S}-{a.model}"
        run_dir.mkdir(parents=True)
    print(f"{len(jobs)} jobs ({a.model}) -> {run_dir}", flush=True)

    def job(it, arm, lv):
        for attempt in range(6):
            r = job1(it, arm, lv)
            if not (r["why"].startswith("crash") and ("429" in r["why"] or "closed" in r["why"])):
                break
            time.sleep(60 * (attempt + 1))
        return r

    def job1(it, arm, lv):
        key = it["id"].split("#")[0]
        db = LEVEL_DB[lv] / f"{it['db']}.sqlite"
        t0 = time.time()
        try:
            view = View(arm, LAYERS / f"{it['db']}_{lv}.sqlite", scope[key][lv])
            r = run_agent(view, db, it["question"], a.model)
            ok, why = exec_match(db, it[f"gold_{lv}"], (r["final"] or {}).get("sql"))
        except Exception as e:  # noqa: BLE001
            r, ok, why = {"final": None, "trace": [], "calls": 0}, False, f"crash: {str(e)[:200]}"
        return {"id": it["id"], "db": it["db"], "module": it["module"], "level": lv, "arm": arm, "ok": ok, "why": why,
                "secs": round(time.time() - t0, 1), **r}

    res, done = list(kept), 0
    out_name = "results.retry.jsonl" if a.retry else "results.jsonl"
    with cf.ThreadPoolExecutor(a.workers) as ex, open(run_dir / out_name, "w", encoding="utf-8") as f:
        futs = [ex.submit(job, *p) for p in jobs]
        for fu in cf.as_completed(futs):
            r = fu.result()
            res.append(r)
            f.write(json.dumps(r, default=str) + "\n")
            f.flush()
            done += 1
            if done % 50 == 0 or r["secs"] > 180:
                print(f"  {done}/{len(jobs)}  (last {r['id']} {r['level']} {r['arm']} {r['secs']}s)", flush=True)
    if a.retry:
        (run_dir / "results.jsonl").replace(run_dir / f"results.before-retry-{dt.datetime.now():%H%M%S}.jsonl")
        with open(run_dir / "results.jsonl", "w", encoding="utf-8") as f:
            for r in res:
                f.write(json.dumps(r, default=str) + "\n")
    summarize(res, arms, levels)
    print(f"tokens prompt={STATS['prompt_tokens']} completion={STATS['completion_tokens']}  -> {run_dir}")


def summarize(res, arms, levels):
    g = collections.defaultdict(list)
    for r in res:
        g[(r["db"], r["level"], r["arm"])].append(r)
    dbs = sorted({r["db"] for r in res})
    hdr = "".join(f"{lv[:3]}-{arm:>4} " for lv in levels for arm in arms)
    print(f"\n{'db':32} {hdr}")
    for d in dbs + ["ALL", "ALL-non-SBOD"]:
        cells = []
        for lv in levels:
            for arm in arms:
                rs = [r for r in res if r["level"] == lv and r["arm"] == arm and
                      (d == "ALL" or r["db"] == d or (d == "ALL-non-SBOD" and r["db"] != "SBODemoUS"))]
                cells.append(f"{100 * sum(x['ok'] for x in rs) / len(rs):8.1f}" if rs else f"{'-':>8}")
        print(f"{d:32} " + " ".join(cells))
    print("avg tool calls: " + "  ".join(f"{lv[:3]}-{arm}={sum(r['calls'] for r in res if r['level'] == lv and r['arm'] == arm) / max(1, sum(1 for r in res if r['level'] == lv and r['arm'] == arm)):.1f}"
                                         for lv in levels for arm in arms))


if __name__ == "__main__":
    main()
