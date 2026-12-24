"""Compile per-database ontology layers for BEAVER (May-2025 public version) from the local MySQL copy.

Same layer schema as compile_snails.py, so agent_snails.View can serve it unchanged.
Sources:
  * physical schema (types incl. declared PK) + row counts                       -> raw arm
  * data profile (null/distinct counts, value lists, min/max) + joins inferred
    from value containment + declared FKs                                         -> prof arm
  * vendor-published metadata: MIT Data Warehouse dictionary (table/column
    descriptions, scraped by scrape_mitdw_meta.py) + DW's curated join keys
    (dw_join_keys.json); `dw` only                                                -> kg arm
Output: out/beaver_layers/<db>.sqlite
"""
from __future__ import annotations

import collections
import concurrent.futures as cf
import datetime as dt
import decimal
import json
import os
import sqlite3
import sys
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from compile_snails import infer_joins  # noqa: E402

B = ROOT / "benchmarks"
OUT = ROOT / "out" / "beaver_layers"
DBS = ["dw", "csail_stata_nova", "csail_stata_neutron", "csail_stata_cinder", "csail_stata_glance", "keystone"]
MAX_VALS, MAX_SET = 40, 50_000
MYSQL = dict(host=os.environ.get("BEAVER_MYSQL_HOST", "127.0.0.1"), port=int(os.environ.get("BEAVER_MYSQL_PORT", 3307)),
             user=os.environ.get("BEAVER_MYSQL_USER", "root"), password=os.environ.get("BEAVER_MYSQL_PASSWORD", ""),
             charset="utf8mb4")


def my(db):
    return pymysql.connect(database=db, read_timeout=3600, **MYSQL)


def q(s):
    return "`" + s.replace("`", "``") + "`"


def py(v):
    if isinstance(v, decimal.Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, (dt.date, dt.datetime, dt.timedelta)):
        return str(v)
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    return v


def norm(v):
    v = py(v)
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


def profile_table(db, t, cols):
    c = my(db)
    cur = c.cursor()
    cur.execute(f"SELECT COUNT(*) FROM {q(t)}")
    n = cur.fetchone()[0]
    prof = {}
    if n and cols:
        agg = ", ".join(f"COUNT({q(cn)}), COUNT(DISTINCT {q(cn)}), MIN({q(cn)}), MAX({q(cn)})" for cn, _ in cols)
        cur.execute(f"SELECT {agg} FROM {q(t)}")
        r = cur.fetchone()
        for i, (cn, ty) in enumerate(cols):
            nn, nd, mn, mx = r[4 * i: 4 * i + 4]
            p = {"nn": nn, "nd": nd, "min": py(mn), "max": py(mx), "vals": None, "set": None}
            if 0 < nd <= MAX_VALS:
                cur.execute(f"SELECT {q(cn)}, COUNT(*) FROM {q(t)} WHERE {q(cn)} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC")
                p["vals"] = [(py(v), k) for v, k in cur.fetchall()]
            if 2 <= nd <= MAX_SET and not any(x in ty.lower() for x in ("text", "blob", "json")):
                cur.execute(f"SELECT DISTINCT {q(cn)} FROM {q(t)} WHERE {q(cn)} IS NOT NULL")
                p["set"] = {norm(v) for (v,) in cur.fetchall()}
                p["set"].discard("")
            prof[cn] = p
    c.close()
    return t, n, cols, prof


def compile_db(db, tables, meta, out_dir=OUT):
    with cf.ThreadPoolExecutor(6) as ex:
        P = {t: (n, cols, prof) for t, n, cols, prof in
             ex.map(lambda x: profile_table(db, *x), [(t, v["cols"]) for t, v in tables.items()])}
    joins = infer_joins(P)
    have = {(a.lower(), ac.lower(), b.lower(), bc.lower()) for a, ac, b, bc, *_ in joins}
    for t, v in tables.items():  # declared FKs (prof arm)
        for fc, (rt, rc) in v["fks"]:
            if (t.lower(), fc.lower(), rt.lower(), rc.lower()) not in have:
                joins.append((t, fc, rt, rc, "n:1 (declared FK)", 1.0))
    curated = []
    if meta and not meta.get("no_doc_joins"):
        for a, b in json.loads((B / "beaver" / "dw_join_keys.json").read_text(encoding="utf-8")):
            (ta, ca), (tb, cb) = a.split(".", 1), b.split(".", 1)
            curated.append((ta, ca, tb, cb, "documented join key", 1.0))
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / f"{db}.sqlite"
    dst.unlink(missing_ok=True)
    o = sqlite3.connect(dst)
    o.executescript("""
CREATE TABLE raw_tbl(name TEXT PRIMARY KEY, rows INT);
CREATE TABLE raw_col(tbl TEXT, name TEXT, type TEXT, pos INT);
CREATE TABLE kg_tbl(name TEXT PRIMARY KEY, label TEXT);
CREATE TABLE kg_col(tbl TEXT, name TEXT, label TEXT, nn INT, nd INT, minv TEXT, maxv TEXT, vals TEXT);
CREATE TABLE kg_join(src TEXT, scol TEXT, dst TEXT, dcol TEXT, card TEXT, cover REAL);
CREATE TABLE kg_join_doc(src TEXT, scol TEXT, dst TEXT, dcol TEXT, card TEXT, cover REAL);
CREATE VIRTUAL TABLE kg_fts USING fts5(tbl UNINDEXED, names, vals, labels);
""")
    for t, (n, cols, prof) in P.items():
        tl = meta["tables"].get(t) if meta else None
        o.execute("INSERT INTO raw_tbl VALUES (?,?)", (t, n))
        o.execute("INSERT INTO kg_tbl VALUES (?,?)", (t, tl))
        vtxt, ltxt = [], [tl or ""]
        for i, (cn, ty) in enumerate(cols):
            o.execute("INSERT INTO raw_col VALUES (?,?,?,?)", (t, cn, ty, i))
            p = prof.get(cn, {})
            cl = meta["columns"].get(f"{t}.{cn}") if meta else None
            vals = p.get("vals")
            o.execute("INSERT INTO kg_col VALUES (?,?,?,?,?,?,?,?)",
                      (t, cn, cl, p.get("nn"), p.get("nd"), str(p.get("min"))[:40], str(p.get("max"))[:40],
                       json.dumps([[str(v)[:60], k] for v, k in vals]) if vals else None))
            if vals:
                vtxt += [str(v)[:60] for v, _ in vals if isinstance(v, str)]
            ltxt.append(cl or "")
        o.execute("INSERT INTO kg_fts VALUES (?,?,?,?)", (t, t + " " + " ".join(cn for cn, _ in cols), " ".join(vtxt), " ".join(ltxt)))
    o.executemany("INSERT INTO kg_join VALUES (?,?,?,?,?,?)", joins)
    o.executemany("INSERT INTO kg_join_doc VALUES (?,?,?,?,?,?)", curated)
    o.commit()
    o.close()
    return db, len(P), len(joins), len(curated)


def schema():
    tabs = json.loads((B / "beaver" / "dev_tables.json").read_text(encoding="utf-8"))
    out = collections.defaultdict(dict)
    for v in tabs.values():
        pk = set(v.get("primary_key") or [])  # dw ships no PK/FK
        cols = [(c, ty.split(" DEFAULT")[0].split(" NOT NULL")[0].split(" AUTO_INCREMENT")[0] + (" PRIMARY KEY" if c in pk else ""))
                for c, ty in zip(v["column_names_original"], v["column_types"])]
        fks = [(fk["column_name"], (fk["referenced_table_name"].split("#sep#")[-1], fk["referenced_column_name"]))
               for fk in v.get("foreign_key") or []]
        out[v["db_id"]][v["table_name_original"]] = {"cols": cols, "fks": fks}
    return out


def schema26(split):
    tabs = json.loads((B / "beaver2026" / split / "dev_tables.json").read_text(encoding="utf-8"))
    return {t: {"cols": list(zip(v["column_names"], v["column_types"])), "fks": []} for t, v in tabs.items()}


def main():
    args = sys.argv[1:]
    meta = json.loads((B / "mitdw_meta" / "mitdw_meta.json").read_text(encoding="utf-8"))
    if args and args[0] == "--v26":  # BEAVER 2026 (HF): mysql dbs dw26 / nova / neutron; kg = MIT dictionary only
        global OUT
        OUT = ROOT / "out" / "beaver26_layers"
        dbs, splits = ["dw26", "nova", "neutron"], ["dw", "nova", "neutron"]
        metas = [{**meta, "no_doc_joins": True}, None, None]
        with cf.ProcessPoolExecutor(3) as ex:
            for db, nt, nj, nc in ex.map(compile_db, dbs, [schema26(s) for s in splits], metas, [OUT] * 3):
                print(f"{db}: tables={nt} joins(inferred)={nj} documented_joins={nc}", flush=True)
        return
    only = args
    S = schema()
    dbs = [d for d in DBS if not only or d in only]
    with cf.ProcessPoolExecutor(len(dbs)) as ex:
        for db, nt, nj, nc in ex.map(compile_db, dbs, [S[d] for d in dbs], [meta if d == "dw" else None for d in dbs], [OUT] * len(dbs)):
            print(f"{db}: tables={nt} joins(inferred+declared)={nj} documented_joins={nc}", flush=True)


if __name__ == "__main__":
    main()
