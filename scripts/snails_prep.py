"""Prepare SNAILS for the ontology-layer eval.

1. Parse SQLite gold files (Native + Least) -> benchmarks/snails_eval.jsonl
2. Build Least-level SQLite copies (identifiers renamed via the SNAILS N3 crosswalk) -> benchmarks/snails_db_least/
   The crosswalk is used ONLY to create the opaque schema; it is never an ontology input.
3. Validate: every gold query runs on its level's DB, and Native vs Least gold results agree.
4. Write per-DB scope (table list; SBOD modules = SAP module tables with rows, as in SNAILS) -> benchmarks/snails_scope.json
"""
from __future__ import annotations

import concurrent.futures as cf
import glob
import json
import os
import re
import sqlite3
from pathlib import Path

import openpyxl

B = Path(__file__).resolve().parent.parent / "benchmarks"
DB, LEAST = B / "snails_db", B / "snails_db_least"
QDIR = B / "snails_q" / "snails_sqlite_queries" / "snails_sqlite_queries"
XW = B / "snails" / "db" / "schema-xwalks" / "consolidated_and_validated"
SBOD = B / "snails" / "db" / "schema-misc" / "SBODemoUS"
DBS = ["ASIS_20161108_HerpInv_Database", "ATBI", "CratersWildlifeObservations", "KlamathInvasiveSpecies", "NTSB",
       "NYSED_SRC2022", "NorthernPlainsFireManagement", "PacificIslandLandbirds", "SBODemoUS"]


def parse_gold(path: Path):
    text = path.read_text(encoding="utf-8", errors="replace")
    out = []
    for m in re.finditer(r"^-- (\d+): (.*?)\n(.*?)^\s*;", text, re.M | re.S):
        out.append((int(m.group(1)), m.group(2).strip(), m.group(3).strip()))
    return out


def xwalk(db: str):
    wb = openpyxl.load_workbook(XW / f"{db}-consolidated-xwalk.xlsx", read_only=True)
    rows = list(wb.worksheets[0].iter_rows(values_only=True))
    h = {k: i for i, k in enumerate(rows[0]) if k}
    tab, col = {}, {}
    for r in rows[1:]:
        nat, kind, n3 = r[h["native_identifier"]], r[h["table_or_column"]], r[h["N3_identifier"]]
        if not nat or not n3:
            continue
        (tab if str(kind).strip().lower() == "table" else col)[str(nat).lower()] = str(n3)
    return tab, col


def q(s: str) -> str:
    return '"' + s.replace('"', '""') + '"'


def col_specs(ddl: str) -> dict:
    """Column name (lower) -> full declared spec after the name (type, collation, ...) from a CREATE TABLE."""
    body = ddl[ddl.index("(") + 1: ddl.rindex(")")]
    parts, depth, cur = [], 0, ""
    for ch in body:
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            parts.append(cur); cur = ""
        else:
            cur += ch
    parts.append(cur)
    out = {}
    for p in parts:
        m = re.match(r'\s*(`[^`]+`|"[^"]+"|\[[^\]]+\]|\S+)\s*(.*)$', p, re.S)
        if m:
            out[m.group(1).strip('`"[]').lower()] = m.group(2).strip()
    return out


def build_least(db: str) -> dict:
    tab, col = xwalk(db)
    dst = LEAST / f"{db}.sqlite"
    if dst.exists():
        dst.unlink()
    c = sqlite3.connect(DB / f"{db}.sqlite")
    c.execute(f"ATTACH {q(str(dst))} AS l")
    c.execute("PRAGMA l.journal_mode=OFF")
    tmap, issues = {}, []
    for (t,) in c.execute("SELECT name FROM main.sqlite_master WHERE type='table'").fetchall():
        nt = tab.get(t.lower(), t)
        if nt.lower() in {x.lower() for x in tmap.values()}:
            issues.append(f"table collision {t}->{nt}")
            nt = t
        tmap[t] = nt
        cols, seen, sel = c.execute(f"PRAGMA main.table_info({q(t)})").fetchall(), set(), []
        specs = col_specs(c.execute("SELECT sql FROM main.sqlite_master WHERE name=?", (t,)).fetchone()[0])
        for _, cn, ty, *_ in cols:
            nc = col.get(cn.lower(), cn)
            if nc.lower() in seen:
                issues.append(f"col collision {t}.{cn}->{nc}")
                nc = cn
            seen.add(nc.lower())
            sel.append((cn, nc, specs.get(cn.lower(), ty)))  # keeps type + COLLATE NOCASE
        c.execute(f"CREATE TABLE l.{q(nt)} (" + ", ".join(f"{q(nc)} {ty}" for _, nc, ty in sel) + ")")
        c.execute(f"INSERT INTO l.{q(nt)} SELECT " + ", ".join(q(cn) for cn, _, _ in sel) + f" FROM main.{q(t)}")
    c.commit()
    c.close()
    return {"db": db, "tables": len(tmap), "issues": issues[:20], "n_issues": len(issues), "tmap": tmap}


def run(path: Path, sql: str, cap=20000):
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        cur = c.execute(sql)
        return cur.fetchmany(cap)
    finally:
        c.close()


def canon(rows):
    def n(v):
        if isinstance(v, float):
            return round(v, 2)
        return v.strip().lower() if isinstance(v, str) else v
    return sorted((tuple(n(v) for v in r) for r in rows), key=repr)


def main():
    LEAST.mkdir(exist_ok=True)
    # 1. gold
    items = []
    for f in sorted(QDIR.glob("*_sqlite_Native.sql")):
        key = f.name.replace("_sqlite_Native.sql", "")
        db, module = (key.split("-", 1) + [""])[:2]
        nat = parse_gold(f)
        lea = {n: (qq, s) for n, qq, s in parse_gold(QDIR / f.name.replace("_Native", "_Least"))}
        for n, qq, s in nat:
            items.append({"id": f"{key}#{n}", "db": db, "module": module, "number": n, "question": qq,
                          "gold_native": s, "gold_least": lea.get(n, (None, None))[1],
                          "question_least": lea.get(n, (None, None))[0]})
    print("questions", len(items), "missing least gold", sum(1 for i in items if not i["gold_least"]))
    # 2. least DBs (parallel per DB)
    with cf.ProcessPoolExecutor(5) as ex:
        built = {r["db"]: r for r in ex.map(build_least, DBS)}
    for d, r in built.items():
        print(f"least {d}: tables={r['tables']} issues={r['n_issues']} {r['issues'][:3]}")
    # 3. validate
    def val(it):
        out = {}
        for lvl, path in (("native", DB), ("least", LEAST)):
            try:
                out[lvl] = canon(run(path / f"{it['db']}.sqlite", it[f"gold_{lvl}"]))
            except Exception as e:  # noqa: BLE001
                out[lvl] = f"ERR {str(e)[:150]}"
        it["gold_rows"] = len(out["native"]) if isinstance(out["native"], list) else -1
        it["valid_native"] = isinstance(out["native"], list)
        it["valid_least"] = isinstance(out["least"], list)
        it["levels_agree"] = it["valid_native"] and it["valid_least"] and out["native"] == out["least"]
        it["err"] = "; ".join(v for v in out.values() if isinstance(v, str))
        return it
    with cf.ThreadPoolExecutor(16) as ex:
        items = list(ex.map(val, items))
    with open(B / "snails_eval.jsonl", "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it) + "\n")
    import collections
    agg = collections.defaultdict(lambda: [0, 0, 0, 0, 0])
    for it in items:
        a = agg[it["db"]]
        a[0] += 1; a[1] += it["valid_native"]; a[2] += it["valid_least"]; a[3] += it["levels_agree"]; a[4] += it["gold_rows"] == 0
    print(f"{'db':32} n  okN okL agree empty")
    for d, a in agg.items():
        print(f"{d:32} {a[0]:3} {a[1]:3} {a[2]:3} {a[3]:3} {a[4]:3}")
    for it in items:
        if it["err"]:
            print("ERR", it["id"], it["err"][:160])
    # 4. scope
    wb = openpyxl.load_workbook(SBOD / "SBOD_table_descriptions_combined_reduced.xlsx", read_only=True)
    rows = list(wb.worksheets[0].iter_rows(values_only=True))
    h = {k: i for i, k in enumerate(rows[0]) if k}
    scope = {}
    for d in DBS:
        tm = built[d]["tmap"]
        if d != "SBODemoUS":
            scope[d] = {"native": sorted(tm), "least": sorted(tm.values())}
    mods = sorted({i["module"] for i in items if i["db"] == "SBODemoUS"})
    tm = {k.lower(): (k, v) for k, v in built["SBODemoUS"]["tmap"].items()}
    for m in mods:
        ts = [str(r[h["table"]]) for r in rows[1:] if r[h["module"]] == m and (r[h["cardinality"]] or 0) > 0]
        ts = [tm[t.lower()] for t in ts if t.lower() in tm]
        scope[f"SBODemoUS-{m}"] = {"native": sorted(a for a, _ in ts), "least": sorted(b for _, b in ts)}
        print("scope", m, len(ts))
    (B / "snails_scope.json").write_text(json.dumps(scope, indent=1))
    (B / "snails_tmap.json").write_text(json.dumps({d: r["tmap"] for d, r in built.items()}))


if __name__ == "__main__":
    main()
