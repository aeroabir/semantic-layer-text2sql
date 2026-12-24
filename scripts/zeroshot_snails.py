"""SNAILS paper-style zero-shot replication on SBOD, with and without vendor metadata in the prompt.

Prompt = SNAILS' own template (prompts/gpt-query-generation.json + the schema block format of
prompts/SBODemoUS/*.txt), one prompt per question, module-scoped schema, dialect = SQLite (we execute on SQLite;
the paper used MS SQL Server).
Arms:  zs-raw  : paper prompt as-is (names + types)
       zs-desc : + SAP table/column descriptions as inline comments
       zs-kg   : + descriptions + inferred join list (same metadata the agent's kg arm sees, minus value profiles)
Scored with the paper's automatic scorer (snails_paper_scorer.paper_match) and our scorer (agent_snails.exec_match).

Usage: .venv\\Scripts\\python.exe scripts\\zeroshot_snails.py --models gpt-4o,gpt-4.1,gpt-6-sol --runs 3 --workers 8
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from agent_snails import LAYERS, LEVEL_DB, B, chat, exec_match  # noqa: E402
from snails_paper_scorer import paper_match  # noqa: E402

PREAMBLE = "For the database described next, provide only a sql query. do not include any text that is not valid SQL.\n"
TASK = "#\n### a sql query, written in the SQLite dialect, to answer the question: "
ARMS = ("zs-raw", "zs-desc", "zs-kg")


def clean(s: str | None) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip().replace("*/", "")


def build_prompts():
    """-> {(key, level, arm): schema block}"""
    scope = json.loads((B / "snails_scope.json").read_text())
    out = {}
    for lv in ("native", "least"):
        c = sqlite3.connect(LAYERS / f"SBODemoUS_{lv}.sqlite")
        cols = {}
        for t, n, ty in c.execute("SELECT tbl, name, type FROM raw_col ORDER BY tbl, pos"):
            cols.setdefault(t, []).append((n, ty))
        clab = {(t, n): lab for t, n, lab in c.execute("SELECT tbl, name, label FROM kg_col")}
        tlab = dict(c.execute("SELECT name, label FROM kg_tbl"))
        joins = c.execute("SELECT src, scol, dst, dcol FROM kg_join").fetchall()
        for key, sc in scope.items():
            if not key.startswith("SBODemoUS"):
                continue
            tabs = sc[lv]
            head = "#\n#Database: SBODemoUS\n#\n#SQLite tables, with their properties:\n#\n"
            raw = "".join(f"#{t}( " + ", ".join(f"{n} {ty.lower()}" for n, ty in cols[t]) + ")\n" for t in tabs)
            desc = ""
            for t in tabs:
                tl = f" /* {clean(tlab.get(t))} */" if tlab.get(t) else ""
                parts = [f"{n} {ty.lower()}" + (f" /* {clean(clab.get((t, n)))} */" if clab.get((t, n)) else "")
                         for n, ty in cols[t]]
                desc += f"#{t}{tl}( " + ", ".join(parts) + ")\n"
            ts = set(tabs)
            jl = [f"#{a}.{ac} = {b}.{bc}" if "+" not in ac else
                  "#" + " AND ".join(f"{a}.{x.strip()} = {b}.{y.strip()}" for x, y in zip(ac.split("+"), bc.split("+")))
                  for a, ac, b, bc in joins if a in ts and b in ts]
            kg = desc + ("#\n#Join paths (inferred from data):\n" + "\n".join(jl) + "\n" if jl else "")
            for arm, body in (("zs-raw", raw), ("zs-desc", desc), ("zs-kg", kg)):
                out[(key, lv, arm)] = PREAMBLE + head + body + TASK
    return out


def extract_sql(text: str) -> str:
    m = re.search(r"```(?:sql|sqlite)?\s*(.*?)```", text, re.S | re.I)
    s = (m.group(1) if m else text).strip()
    m = re.search(r"(?is)\b(with|select)\b.*", s)
    s = m.group(0) if m else s
    return s.split(";")[0].strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="gpt-4o,gpt-4.1,gpt-6-sol")
    ap.add_argument("--arms", default=",".join(ARMS))
    ap.add_argument("--levels", default="native,least")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    items = [json.loads(x) for x in open(B / "snails_eval.jsonl", encoding="utf-8")]
    items = [i for i in items if i["db"] == "SBODemoUS"][: a.limit or None]
    P = build_prompts()
    out_dir = Path(a.out) if a.out else ROOT / "out" / "runs" / f"zs-sbod-{dt.datetime.now():%Y%m%d-%H%M%S}"
    out_dir.mkdir(parents=True, exist_ok=True)
    done_keys = set()
    rf = out_dir / "results.jsonl"
    if rf.exists():  # resume: skip finished, non-crashed jobs
        prev = [json.loads(x) for x in open(rf, encoding="utf-8")]
        keep = [r for r in prev if not r["why"].startswith("crash")]
        done_keys = {(r["id"], r["model"], r["level"], r["arm"], r["run"]) for r in keep}
        with open(rf, "w", encoding="utf-8") as f:
            f.writelines(json.dumps(r) + "\n" for r in keep)
    jobs = [(it, m, lv, arm, run) for run in range(a.runs) for m in a.models.split(",") for it in items
            for lv in a.levels.split(",") for arm in a.arms.split(",")
            if (it["id"], m, lv, arm, run) not in done_keys]
    print(f"{len(jobs)} jobs -> {out_dir}", flush=True)

    def job(it, m, lv, arm, run):
        key = it["id"].split("#")[0]
        prompt = P[(key, lv, arm)] + it["question"]
        db = LEVEL_DB[lv] / "SBODemoUS.sqlite"
        kw = {"reasoning_effort": "none"} if m.startswith("gpt-6") or m.startswith("gpt-5") else {"temperature": 0}
        t0 = time.time()
        for attempt in range(6):
            try:
                r = chat([{"role": "user", "content": prompt}], model=m, **kw)
                text = r["choices"][0]["message"]["content"] or ""
                usage = r.get("usage", {})
                break
            except Exception as e:  # noqa: BLE001
                if attempt == 5:
                    return {"id": it["id"], "module": it["module"], "model": m, "level": lv, "arm": arm, "run": run,
                            "why": f"crash: {str(e)[:200]}", "ok_paper": False, "ok_ours": False}
                time.sleep(30 * (attempt + 1))
        sql = extract_sql(text)
        gold = it[f"gold_{lv}"]
        okp, whyp = paper_match(db, gold, sql)
        try:
            oko, whyo = exec_match(db, gold, sql)
        except Exception as e:  # noqa: BLE001
            oko, whyo = False, f"err {str(e)[:100]}"
        return {"id": it["id"], "module": it["module"], "model": m, "level": lv, "arm": arm, "run": run,
                "ok_paper": okp, "why_paper": whyp, "ok_ours": oko, "why": whyo, "sql": sql,
                "ptok": usage.get("prompt_tokens"), "ctok": usage.get("completion_tokens"),
                "secs": round(time.time() - t0, 1)}

    n = 0
    with cf.ThreadPoolExecutor(a.workers) as ex, open(rf, "a", encoding="utf-8") as f:
        for fut in cf.as_completed([ex.submit(job, *j) for j in jobs]):
            r = fut.result()
            f.write(json.dumps(r) + "\n")
            f.flush()
            n += 1
            if n % 100 == 0 or n == len(jobs):
                print(f"  {n}/{len(jobs)}", flush=True)
    print("done", out_dir)


if __name__ == "__main__":
    main()
