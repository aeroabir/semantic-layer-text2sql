"""BEAVER (May-2025 public version) eval: the SNAILS tool-using agent, run against the local MySQL copy.

Arms (only list/search/describe content differs; same as SNAILS):
  raw  -- table/column names, MySQL types (+ declared PK), row counts; name-substring search
  prof -- raw + data profile + joins (inferred from value overlap + declared FKs); FTS over names/values
  kg   -- prof + MIT Data Warehouse dictionary descriptions + DW documented join keys (dw only)
Scoring (on MySQL): `ok` = every gold column (value multiset) appears in the agent result with the same
row count (SNAILS-style); `strict` = ok and same column count.

Usage: .venv\\Scripts\\python.exe scripts\\agent_beaver.py --model gpt-4.1 [--arms raw,prof,kg] [--sets dw,nw]
       [--limit 5] [--workers 12] [--retry RUN_DIR]
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import agent_snails as A  # noqa: E402
from compile_beaver import py  # noqa: E402

B = ROOT / "benchmarks"
LAYERS = ROOT / "out" / "beaver_layers"
SQL_SECS, GOLD_SECS = 30, 300
MYSQL = dict(host=os.environ.get("BEAVER_MYSQL_HOST", "127.0.0.1"), port=int(os.environ.get("BEAVER_MYSQL_PORT", 3307)),
             user=os.environ.get("BEAVER_MYSQL_RO_USER", "ro"), password=os.environ.get("BEAVER_MYSQL_RO_PASSWORD", "ro"),
             charset="utf8mb4")
_local = threading.local()

SYSTEM = (A.SYSTEM.replace("a SQLite database", "a MySQL 8 database").replace("SQLite SELECT", "MySQL SELECT")
          + "\nThe final SQL must return the complete result: do not add LIMIT unless the question asks for a top-N.")
TOOLS = json.loads(json.dumps(A.TOOLS).replace("SQLite", "MySQL"))


def my(db):
    cache = _local.__dict__.setdefault("c", {})
    c = cache.get(db)
    if c is None or not c.open:
        c = cache[db] = pymysql.connect(database=db, autocommit=True, read_timeout=GOLD_SECS + 30, **MYSQL)
    return c


def run_sql(db: str, sql: str, max_rows: int, secs: int = SQL_SECS, raw: bool = False):
    s = sql.strip().rstrip(";").strip()
    if not re.match(r"(?is)^\s*(with|select|\()", s) or ";" in re.sub(r"'(?:[^'\\]|\\.|'')*'|\"(?:[^\"\\]|\\.)*\"", "", s):
        raise ValueError("only a single SELECT/WITH statement is allowed")
    c = my(db)
    try:
        with c.cursor() as cur:
            cur.execute(f"SET SESSION max_execution_time={secs * 1000}")
            cur.execute(s)
            rows = cur.fetchmany(max_rows)
            return [d[0] for d in cur.description], [tuple(r) if raw else tuple(py(v) for v in r) for r in rows]
    except pymysql.err.OperationalError:
        _local.c.pop(db, None)
        raise


class View(A.View):
    def describe(self, table: str) -> str:
        out = super().describe(table)
        if self.arm != "kg" or out.startswith("Unknown"):
            return out
        t = self.scope.get(table.strip().strip('"`[]').split(".")[-1].lower())
        js = self._c().execute("SELECT src, scol, dst, dcol FROM kg_join_doc WHERE lower(src)=lower(?) OR lower(dst)=lower(?)",
                               (t, t)).fetchall()
        if js:
            out += "\nDOCUMENTED JOIN KEYS:\n" + "\n".join(f"{a}.{ac} = {b}.{bc}" for a, ac, b, bc in js[:40])
        return out


def run_agent(view, db, q, model):
    if isinstance(view, TKView):
        q = q + view.context(q)
    return A.run_agent(view, db, q, model)  # A.run_sql/SYSTEM/TOOLS patched below; db (name) is passed through


# ---- train-mined knowledge graph arms (BEAVER 2026; see scripts/mine_beaver_kg.py) ----
TK_ARMS = {"tkJ": ("random", "J"), "tkR": ("random", "R"), "tkP": ("random", "P"), "tk": ("random", "JRP"),
           "tkS": ("strict", "JRP")}
TKG = ROOT / "out" / "beaver26_trainkg"
_tk, _tklock = {}, threading.Lock()
_TOK = re.compile(r"[a-z0-9]+")


def _toks(s):
    return [w for w in _TOK.findall(s.lower()) if w not in A.STOP]


class BM25:
    def __init__(self, docs, k1=1.2, b=0.75):
        import math
        self.docs = [collections.Counter(d) for d in docs]
        self.len = [len(d) for d in docs]
        self.avg = sum(self.len) / max(1, len(self.len))
        df = collections.Counter(w for d in self.docs for w in d)
        n = len(docs)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}
        self.k1, self.b = k1, b

    def top(self, q, k):
        q = set(q)
        sc = []
        for i, d in enumerate(self.docs):
            s = 0.0
            for w in q & d.keys():
                tf = d[w]
                s += self.idf[w] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
            if s:
                sc.append((s, i))
        return [i for _, i in sorted(sc, reverse=True)[:k]]


def tkg(split, var):
    key = (split, var)
    with _tklock:
        if key not in _tk:
            kg = json.load(open(TKG / f"{split}_{var}.json", encoding="utf-8"))
            kg["bm25"] = BM25([_toks(p["q"]) for p in kg["patterns"]])
            jb = collections.defaultdict(list)
            for a, b, n in kg["joins"]:
                jb[a.split(".")[0]].append((a, b, n))
                jb[b.split(".")[0]].append((a, b, n))
            kg["joins_by"] = jb
            rb = collections.defaultdict(list)
            for p, pred, n in kg["rules"]:
                rb[pred.split(".")[0].lower()].append((p, pred, n))
            kg["rules_by"] = rb
            _tk[key] = kg
        return _tk[key]


class TKView(View):
    """prof view + knowledge mined from TRAIN questions only (joins used, aliases, rules, values, solved patterns)."""

    def __init__(self, arm, layer, scope, split):
        super().__init__("prof", layer, scope)
        self.var, self.comp = TK_ARMS[arm]
        self.kg = tkg(split, self.var)

    def describe(self, table: str) -> str:
        out = super().describe(table)
        if out.startswith("Unknown"):
            return out
        t = self.scope.get(table.strip().strip('"`[]').split(".")[-1].lower()).lower()
        add = []
        if "R" in self.comp:
            for c in sorted(k for k in self.kg["aliases"] if k.startswith(t + ".")):
                bits = []
                if self.kg["aliases"][c]:
                    bits.append("called: " + "; ".join(self.kg["aliases"][c][:6]))
                if self.kg["values"].get(c):
                    bits.append("values used: " + ", ".join(self.kg["values"][c][:8]))
                add.append(f"  {c.split('.')[1].upper()}: " + " | ".join(bits))
            if add:
                add.insert(0, "HOW PAST QUESTIONS REFER TO THESE COLUMNS (from annotated training queries):")
            rs = self.kg["rules_by"].get(t, [])[:15]
            if rs:
                add.append("DOMAIN RULES ON THIS TABLE (business phrase => predicate):")
                add += [f'  "{p}" => {pred}' for p, pred, _ in rs]
        if "J" in self.comp:
            js = self.kg["joins_by"].get(t, [])[:25]
            if js:
                add.append("JOIN KEYS USED BY PAST QUERIES (usage count):")
                add += [f"  {a.upper()} = {b.upper()}  [{n}]" for a, b, n in js]
        return out + ("\n" + "\n".join(add) if add else "")

    def context(self, q: str) -> str:
        parts = []
        qt = set(_toks(q))
        ql = q.lower()
        if "R" in self.comp:
            hits = []
            for p, pred, n in self.kg["rules"]:
                pt = set(_toks(p))
                if p in ql or (pt and pt <= qt):
                    hits.append((len(pt), n, p, pred))
            hits.sort(reverse=True)
            if hits:
                parts.append("Domain rules mined from past annotated questions on this database (apply only if relevant):\n"
                             + "\n".join(f'- "{p}" => {pred}' for _, _, p, pred in hits[:12]))
        if "P" in self.comp:
            ex = [self.kg["patterns"][i] for i in self.kg["bm25"].top(_toks(q), 3)]
            if ex:
                parts.append("Similar past questions on this database with their correct SQL (reference only; the new "
                             "question may differ in details, filters and output columns):\n" + "\n\n".join(
                                 f"Q: {e['q']}\nSQL: {e['sql'][:1800]}" for e in ex))
        return ("\n\n---\n" + "\n\n".join(parts)) if parts else ""


A.run_sql = lambda db, sql, n: run_sql(db, sql, n)
A.SYSTEM, A.TOOLS = SYSTEM, TOOLS


_gold, _glock = {}, threading.Lock()


def gold(db, sql):
    with _glock:
        ev = _gold.get(sql)
        if ev is None:
            ev = _gold[sql] = [threading.Event(), None]
            mine = True
        else:
            mine = False
    if mine:
        try:
            ev[1] = run_sql(db, sql, 200_000, GOLD_SECS)
        except Exception as e:  # noqa: BLE001
            ev[1] = e
        ev[0].set()
    ev[0].wait()
    if isinstance(ev[1], Exception):
        raise ev[1]
    return ev[1]


def match(db, gold_sql, agent_sql):
    if not agent_sql:
        return False, False, "no sql"
    gc, gr = gold(db, gold_sql)
    try:
        ac, ar = run_sql(db, agent_sql, 200_000, 120)
    except Exception as e:  # noqa: BLE001
        return False, False, f"agent sql error: {str(e)[:200]}"
    if len(gr) != len(ar):
        return False, False, f"rows gold={len(gr)} agent={len(ar)}"
    acols = [sorted(map(A.norm, col), key=repr) for col in zip(*ar)] if ar else []
    for i, name in enumerate(gc):
        if ar and sorted((A.norm(r[i]) for r in gr), key=repr) not in acols:
            return False, False, f"gold column {name!r} not found"
    return True, len(ac) == len(gc), "match (empty gold)" if not gr else "match"


def official_match(db, gold_sql, agent_sql):
    """Port of beaverbench eval/utils/ex_acc.compare_results: same column count, same column order, equal SETS of
    rows after str()+strip(); both-empty matches; a failing prediction counts as empty."""
    def rows(sql, secs):
        try:
            _, r = run_sql(db, sql, 2_000_000, secs, raw=True)
        except Exception:  # noqa: BLE001
            return []
        return [tuple(str(v).strip() for v in x) for x in r]
    g = rows(gold_sql, GOLD_SECS)
    p = rows(agent_sql, 120) if agent_sql else []
    if not g and not p:
        return True
    if not g or not p or len(g[0]) != len(p[0]):
        return False
    return set(g) == set(p)


def items(sets):
    out = []
    for s in sets:
        for i, it in enumerate(json.load(open(B / "beaver" / f"dev_{s}.json", encoding="utf-8"))):
            db = it.get("db_id") or it["gold_tables"][0].split("#sep#")[0]
            out.append({"id": f"{s}#{i}", "set": s, "db": db, "question": it["question"], "gold": it["sql"]})
    return out


DB26 = {"dw": "dw26", "dw_real": "dw26", "nova": "nova", "neutron": "neutron"}


def items26(sets):
    out = []
    for s in sets:
        for it in json.load(open(B / "beaver2026" / s / "dev_sampled.json", encoding="utf-8")):
            out.append({"id": f"{s}#{it['id']}", "set": s, "db": DB26[s], "question": it["question"], "gold": it["sql"],
                        "category": it["category"]})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gpt-4.1")
    ap.add_argument("--arms", default="raw,prof,kg")
    ap.add_argument("--sets", default="dw,nw")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--retry", default="")
    ap.add_argument("--v26", action="store_true", help="BEAVER 2026 (HF) leaderboard samples; --sets dw,nova,neutron,dw_real")
    a = ap.parse_args()
    if a.retry and Path(a.retry).name.startswith("beaver26-"):
        a.v26 = True
    if a.v26 and a.sets == "dw,nw":
        a.sets = "dw,nova,neutron,dw_real"
    layers = ROOT / "out" / ("beaver26_layers" if a.v26 else "beaver_layers")
    its = (items26 if a.v26 else items)(a.sets.split(","))
    if a.limit:
        cnt = collections.Counter()
        its = [i for i in its if (cnt.update([i["set"]]) or cnt[i["set"]] <= a.limit)]
    arms = a.arms.split(",")
    jobs = [(i, arm) for i in its for arm in arms if not (arm == "kg" and i["db"] not in ("dw", "dw26"))
            and not (arm == "tkS" and i["set"] == "nova")]  # nova: every test table set occurs in train -> strict is empty
    kept = []
    if a.retry:
        run_dir = Path(a.retry)
        prev = [json.loads(x) for x in open(run_dir / "results.jsonl", encoding="utf-8")]
        arms = sorted({r["arm"] for r in prev})
        jobs = [(i, arm) for i in its for arm in arms]
        kept = [r for r in prev if not r["why"].startswith("crash")]
        crashed = {(r["id"], r["arm"]) for r in prev if r["why"].startswith("crash")}
        jobs = [j for j in jobs if (j[0]["id"], j[1]) in crashed]
        a.model = run_dir.name.split("-", 3)[-1]
    else:
        run_dir = ROOT / "out" / "runs" / f"{'beaver26' if a.v26 else 'beaver'}-{dt.datetime.now():%Y%m%d-%H%M%S}-{a.model}"
        run_dir.mkdir(parents=True)
    print(f"{len(jobs)} jobs ({a.model}) -> {run_dir}", flush=True)
    tables = {}
    for db in {i["db"] for i, _ in jobs}:
        import sqlite3
        c = sqlite3.connect(layers / f"{db}.sqlite")
        tables[db] = [r[0] for r in c.execute("SELECT name FROM raw_tbl")]
        c.close()

    def job1(it, arm):
        t0 = time.time()
        off = None
        try:
            view = (TKView(arm, layers / f"{it['db']}.sqlite", tables[it["db"]], it["set"]) if arm in TK_ARMS
                    else View(arm, layers / f"{it['db']}.sqlite", tables[it["db"]]))
            r = run_agent(view, it["db"], it["question"], a.model)
            sql = (r["final"] or {}).get("sql")
            ok, strict, why = match(it["db"], it["gold"], sql)
            if a.v26:
                off = official_match(it["db"], it["gold"], sql)
        except Exception as e:  # noqa: BLE001
            r, ok, strict, why = {"final": None, "trace": [], "calls": 0}, False, False, f"crash: {str(e)[:200]}"
        return {"id": it["id"], "set": it["set"], "db": it["db"], "arm": arm, "ok": ok, "strict": strict, "official": off,
                "category": it.get("category"), "why": why, "secs": round(time.time() - t0, 1), **r}

    def job(it, arm):
        for attempt in range(6):
            r = job1(it, arm)
            if not (r["why"].startswith("crash") and ("429" in r["why"] or "closed" in r["why"])):
                break
            time.sleep(60 * (attempt + 1))
        return r

    res, done = list(kept), 0
    with cf.ThreadPoolExecutor(a.workers) as ex, open(run_dir / ("results.retry.jsonl" if a.retry else "results.jsonl"), "w", encoding="utf-8") as f:
        for fu in cf.as_completed([ex.submit(job, *p) for p in jobs]):
            r = fu.result()
            res.append(r)
            f.write(json.dumps(r, default=str) + "\n")
            f.flush()
            done += 1
            if done % 25 == 0:
                print(f"  {done}/{len(jobs)}", flush=True)
    if a.retry:
        (run_dir / "results.jsonl").replace(run_dir / f"results.before-retry-{dt.datetime.now():%H%M%S}.jsonl")
        with open(run_dir / "results.jsonl", "w", encoding="utf-8") as f:
            for r in res:
                f.write(json.dumps(r, default=str) + "\n")
    print(f"\n{'set':6} " + " ".join(f"{arm:>14}" for arm in arms))
    for s in sorted({r["set"] for r in res}):
        cells = []
        for arm in arms:
            rs = [r for r in res if r["set"] == s and r["arm"] == arm]
            cells.append(f"{100 * sum(r['ok'] for r in rs) / len(rs):6.1f}/{100 * sum(r['strict'] for r in rs) / len(rs):5.1f}"
                         + (f"/{100 * sum(bool(r.get('official')) for r in rs) / len(rs):5.1f}" if a.v26 else "") if rs else f"{'-':>14}")
        print(f"{s:8} " + " ".join(cells) + ("   (ok/strict/official %)" if a.v26 else "   (ok/strict %)"))
    print(f"crashes={sum(r['why'].startswith('crash') for r in res)} tokens prompt={A.STATS['prompt_tokens']} "
          f"completion={A.STATS['completion_tokens']} -> {run_dir}")


if __name__ == "__main__":
    main()
