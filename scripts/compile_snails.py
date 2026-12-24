"""Compile per-(DB, level) ontology layers for SNAILS.

Sources (never the SNAILS renaming crosswalk's readable names):
  * physical schema + row counts                                  -> raw arm
  * data profile: null/distinct counts, low-cardinality value lists, min/max,
    joins inferred from value containment (DBs ship no PK/FK)      -> prof arm
  * vendor-shipped metadata (SAP Business One table/column
    descriptions; SBOD only)                                       -> kg arm
Profile is computed once on the Native DB and mapped positionally to the Least DB (same data).
Output: out/snails_layers/<DB>_<level>.sqlite
"""
from __future__ import annotations

import collections
import concurrent.futures as cf
import json
import sqlite3
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
B = ROOT / "benchmarks"
OUT = ROOT / "out" / "snails_layers"
LEVEL_DB = {"native": B / "snails_db", "least": B / "snails_db_least"}
SBOD = B / "snails" / "db" / "schema-misc" / "SBODemoUS"
MAX_VALS, MAX_SET = 40, 200_000


def q(s):
    return '"' + s.replace('"', '""') + '"'


def connect(p):
    return sqlite3.connect(f"file:{p}?mode=ro", uri=True, check_same_thread=False)


def profile_table(path, t):
    c = connect(path)
    cols = [(r[1], r[2]) for r in c.execute(f"PRAGMA table_info({q(t)})")]
    n = c.execute(f"SELECT COUNT(*) FROM {q(t)}").fetchone()[0]
    prof = {}
    if n and cols:
        agg = ", ".join(f"COUNT({q(cn)}), COUNT(DISTINCT {q(cn)}), MIN({q(cn)}), MAX({q(cn)})" for cn, _ in cols)
        r = c.execute(f"SELECT {agg} FROM {q(t)}").fetchone()
        for i, (cn, _) in enumerate(cols):
            nn, nd, mn, mx = r[4 * i: 4 * i + 4]
            p = {"nn": nn, "nd": nd, "min": mn, "max": mx, "vals": None, "set": None}
            if 0 < nd <= MAX_VALS:
                p["vals"] = c.execute(f"SELECT {q(cn)}, COUNT(*) FROM {q(t)} WHERE {q(cn)} IS NOT NULL "
                                      f"GROUP BY 1 ORDER BY 2 DESC").fetchall()
            if 2 <= nd <= MAX_SET:
                p["set"] = {norm(v) for (v,) in c.execute(f"SELECT DISTINCT {q(cn)} FROM {q(t)} WHERE {q(cn)} IS NOT NULL")}
                p["set"].discard("")
            prof[cn] = p
    c.close()
    return t, n, cols, prof


def norm(v):
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str):
        s = v.strip().lower()
        try:
            f = float(s)
            return int(f) if f.is_integer() else f
        except ValueError:
            return s
    return v


def infer_joins(P):
    """P: {table: (rows, cols, prof)} -> list of (src, scol, dst, dcol, card, cover)."""
    keys = [(t, cn, p) for t, (_, _, pr) in P.items() for cn, p in pr.items()
            if p["set"] and p["nd"] == p["nn"] and p["nd"] >= 2]
    by_val = collections.defaultdict(list)
    for i, (_, _, p) in enumerate(keys):
        for v in sorted(p["set"], key=repr)[:300]:
            by_val[v].append(i)
    out = []
    for t, (_, _, pr) in P.items():
        for cn, p in pr.items():
            A = p["set"]
            if not A:
                continue
            sample = sorted(A, key=repr)[:300] + sorted(A, key=repr)[-100:]
            numeric = all(isinstance(v, (int, float)) for v in sample)
            cand = collections.Counter()
            for v in sample:
                for i in by_val.get(v, ()):
                    cand[i] += 1
            best = []
            for i, _ in cand.most_common(60):
                dt, dc, dp = keys[i]
                if dt == t:
                    continue
                same = dc.lower() == cn.lower()
                if numeric and len(A) < 5 and not same:
                    continue
                cover = len(A & dp["set"]) / len(A)
                if cover < 0.9 or (numeric and not same and len(A) < 0.02 * len(dp["set"])):
                    continue
                best.append((same, cover, -len(dp["set"]), dt, dc))
            for same, cover, _, dt, dc in sorted(best, reverse=True)[:2]:
                card = "1:1" if p["nd"] == p["nn"] else "n:1"
                out.append((t, cn, dt, dc, card, round(cover, 3)))
    # composite-key components: identically named columns in two tables with high value containment
    have = {(a, ac, b, bc) for a, ac, b, bc, _, _ in out}
    named = collections.defaultdict(list)
    for t, (_, _, pr) in P.items():
        for cn, p in pr.items():
            if p["set"]:
                named[cn.lower()].append((t, cn, p))
    shared = collections.defaultdict(list)  # (a, b) -> [(ac, bc, cover, strong)]
    for lst in named.values():
        for i, (a, ac, pa) in enumerate(lst):
            for b, bc, pb in lst[i + 1:]:
                if (a, ac, b, bc) in have or (b, bc, a, ac) in have:
                    continue
                inter = len(pa["set"] & pb["set"])
                cover = inter / min(len(pa["set"]), len(pb["set"]))
                if cover >= 0.8 and inter >= 2:
                    strong = min(len(pa["set"]), len(pb["set"])) >= 10
                    shared[(a, b)].append((ac, bc, cover, strong))
    for (a, b), cs in shared.items():
        if any(s for *_, s in cs):
            out.append((a, " + ".join(x[0] for x in cs), b, " + ".join(x[1] for x in cs),
                        "n:n (shared key columns)", round(min(x[2] for x in cs), 3)))
    return out


def sap_meta():
    def rows(f, sheet=None):
        wb = openpyxl.load_workbook(SBOD / f, read_only=True)
        ws = wb[sheet] if sheet else wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        h = {k: i for i, k in enumerate(next(it)) if k}
        return [{k: r[i] for k, i in h.items()} for r in it]
    tbl = {str(r["table"]).lower(): r["description"] for r in rows("SBOD_table_descriptions_combined.xlsx") if r["table"]}
    col = {(str(r["table"]).lower(), str(r["field"]).lower()): r["description"]
           for r in rows("SBOD_table_column_descriptions_combined.xlsx") if r["table"] and r["field"]}
    return tbl, col


def compile_db(db, scope_tables, sap):
    nat = LEVEL_DB["native"] / f"{db}.sqlite"
    tmap = json.loads((B / "snails_tmap.json").read_text())[db]
    with cf.ThreadPoolExecutor(8) as ex:
        P = {t: (n, cols, prof) for t, n, cols, prof in ex.map(lambda t: profile_table(nat, t), scope_tables)}
    joins = infer_joins(P)
    lc = connect(LEVEL_DB["least"] / f"{db}.sqlite")
    cmap = {}
    for t, (_, cols, _) in P.items():
        lcols = [r[1] for r in lc.execute(f"PRAGMA table_info({q(tmap[t])})")]
        cmap[t] = dict(zip([c for c, _ in cols], lcols))
    for level in ("native", "least"):
        T = (lambda t: t) if level == "native" else (lambda t: tmap[t])
        C = (lambda t, c: c) if level == "native" else (lambda t, c: cmap[t][c])
        OUT.mkdir(parents=True, exist_ok=True)
        dst = OUT / f"{db}_{level}.sqlite"
        dst.unlink(missing_ok=True)
        o = sqlite3.connect(dst)
        o.executescript("""
CREATE TABLE raw_tbl(name TEXT PRIMARY KEY, rows INT);
CREATE TABLE raw_col(tbl TEXT, name TEXT, type TEXT, pos INT);
CREATE TABLE kg_tbl(name TEXT PRIMARY KEY, label TEXT);
CREATE TABLE kg_col(tbl TEXT, name TEXT, label TEXT, nn INT, nd INT, minv TEXT, maxv TEXT, vals TEXT);
CREATE TABLE kg_join(src TEXT, scol TEXT, dst TEXT, dcol TEXT, card TEXT, cover REAL);
CREATE VIRTUAL TABLE kg_fts USING fts5(tbl UNINDEXED, names, vals, labels);
""")
        for t, (n, cols, prof) in P.items():
            tl = sap[0].get(t.lower()) if sap else None
            o.execute("INSERT INTO raw_tbl VALUES (?,?)", (T(t), n))
            o.execute("INSERT INTO kg_tbl VALUES (?,?)", (T(t), tl))
            vtxt, ltxt = [], [tl or ""]
            for i, (cn, ty) in enumerate(cols):
                o.execute("INSERT INTO raw_col VALUES (?,?,?,?)", (T(t), C(t, cn), ty, i))
                p = prof.get(cn, {})
                cl = sap[1].get((t.lower(), cn.lower())) if sap else None
                vals = p.get("vals")
                o.execute("INSERT INTO kg_col VALUES (?,?,?,?,?,?,?,?)",
                          (T(t), C(t, cn), cl, p.get("nn"), p.get("nd"), str(p.get("min"))[:40], str(p.get("max"))[:40],
                           json.dumps([[str(v)[:60], k] for v, k in vals]) if vals else None))
                if vals:
                    vtxt += [str(v)[:60] for v, _ in vals if isinstance(v, str)]
                ltxt.append(cl or "")
            names = T(t) + " " + " ".join(C(t, cn) for cn, _ in cols)
            o.execute("INSERT INTO kg_fts VALUES (?,?,?,?)", (T(t), names, " ".join(vtxt), " ".join(ltxt)))
        CC = lambda t, cs: " + ".join(C(t, x) for x in cs.split(" + "))  # noqa: E731
        o.executemany("INSERT INTO kg_join VALUES (?,?,?,?,?,?)",
                      [(T(a), CC(a, ac), T(b), CC(b, bc), cd, cv) for a, ac, b, bc, cd, cv in joins])
        o.commit()
        o.close()
    return db, len(P), len(joins)


def main():
    scope = json.loads((B / "snails_scope.json").read_text())
    sap = sap_meta()
    only = sys.argv[1:]
    jobs = []
    for db in ["ASIS_20161108_HerpInv_Database", "ATBI", "CratersWildlifeObservations", "KlamathInvasiveSpecies", "NTSB",
               "NYSED_SRC2022", "NorthernPlainsFireManagement", "PacificIslandLandbirds", "SBODemoUS"]:
        if only and db not in only:
            continue
        if db == "SBODemoUS":
            tabs = sorted({t for k, v in scope.items() if k.startswith("SBODemoUS-") for t in v["native"]})
            jobs.append((db, tabs, sap))
        else:
            jobs.append((db, scope[db]["native"], None))
    with cf.ProcessPoolExecutor(5) as ex:
        for db, nt, nj in ex.map(compile_db, *zip(*jobs)):
            print(f"{db}: tables={nt} inferred_joins={nj}", flush=True)


if __name__ == "__main__":
    main()
