"""SBOD-only (SAP Business One, 100 SNAILS questions) report -> out/sbod_report.md
Usage: python scripts/report_sbod.py <run_dir> [<run_dir> ...]"""
from __future__ import annotations

import collections
import concurrent.futures as cf
import glob
import json
import os
import re
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
B = ROOT / "benchmarks"
ANN = B / "snails" / "data" / "nl-to-sql_performance_annotations"
PAPER_MODELS = ["gpt-4o", "gpt-4-0125-preview", "gemini-1.5-pro-latest", "DINSQL", "gpt-3.5-turbo", "CodeS"]
ARMS = ["raw", "prof", "kg"]
LEVELS = ["native", "least"]
ARM_DESC = {"raw": "names, types, row counts", "prof": "+ data profile & inferred joins",
            "kg": "+ SAP-shipped table/column descriptions"}


def mcnemar(a, b):
    ids = a.keys() & b.keys()
    b01 = sum(1 for i in ids if not a[i] and b[i])
    b10 = sum(1 for i in ids if a[i] and not b[i])
    n = b01 + b10
    from math import comb
    p = 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, k) for k in range(min(b01, b10) + 1)) / 2 ** n)
    return b01, b10, p


def paper_file(path):
    m = re.match(r"SBODemoUS-(.+?)-(NATIVE|N1|N2|N3)-\2-(.+)-evaluation-", os.path.basename(path))
    if not m or m.group(3) not in PAPER_MODELS or m.group(2) not in ("NATIVE", "N3"):
        return []
    rows = list(openpyxl.load_workbook(path, read_only=True).worksheets[0].iter_rows(values_only=True))
    h = {k: i for i, k in enumerate(rows[0])}
    out = []
    for r in rows[1:]:
        if r[h["number"]] is None:
            continue
        auto = str(r[h["result_set_match"]]) in ("1", "True")
        manual = "manual_match" in h and str(r[h["manual_match"]]) in ("1", "True")
        out.append((m.group(3), "native" if m.group(2) == "NATIVE" else "least", m.group(1), int(r[h["number"]]), auto, auto or manual))
    return out


def paper():
    """(model, level) -> (auto-only %, auto+manual %, n)."""
    files = sorted(glob.glob(str(ANN / "SBODemoUS-*.xlsx")))  # date-sorted names: latest file wins on duplicates
    with cf.ThreadPoolExecutor(16) as ex:
        rows = [x for part in ex.map(paper_file, files) for x in part]
    acc = collections.defaultdict(dict)
    for model, lv, mod, n, auto, ok in rows:
        acc[(model, lv)][(mod, n)] = (auto, ok)
    return {k: (100 * sum(a for a, _ in v.values()) / len(v), 100 * sum(o for _, o in v.values()) / len(v), len(v))
            for k, v in acc.items()}


def load(run):
    res = [json.loads(x) for x in open(Path(run) / "results.jsonl", encoding="utf-8")]
    res = [r for r in res if r["db"] == "SBODemoUS"]
    ps = Path(run) / "paper_scores.jsonl"
    if ps.exists():
        pm = {(p["id"], p["level"], p["arm"]): p["ok_paper"] for p in map(json.loads, open(ps, encoding="utf-8"))}
        for r in res:
            r["ok_paper"] = pm.get((r["id"], r["level"], r["arm"]))
    return Path(run).name.split("-", 3)[-1], res


def pct(rs, key="ok"):
    return 100 * sum(bool(r[key]) for r in rs) / len(rs) if rs else float("nan")


def msd(vals):
    vals = [v for v in vals if v == v]
    if not vals:
        return "-"
    m = sum(vals) / len(vals)
    if len(vals) == 1:
        return f"{m:.0f}"
    sd = (sum((v - m) ** 2 for v in vals) / (len(vals) - 1)) ** 0.5
    return f"{m:.1f} ± {sd:.1f}"


def majority(rowsets, lv, arm, key="ok"):
    votes = collections.defaultdict(list)
    for rs in rowsets:
        for r in rs:
            if r["level"] == lv and r["arm"] == arm and r.get(key) is not None:
                votes[r["id"]].append(bool(r[key]))
    return {i: sum(v) * 2 > len(v) for i, v in votes.items()}


def zeroshot_section(pap):
    f = ROOT / "out" / "runs" / "zs-sbod" / "results.jsonl"
    if not f.exists():
        return []
    rows = [json.loads(x) for x in open(f, encoding="utf-8")]
    crashes = sum(1 for r in rows if str(r.get("why", "")).startswith("crash"))
    rows = [r for r in rows if not str(r.get("why", "")).startswith("crash")]
    models = [m for m in ("gpt-4o", "gpt-4.1", "gpt-6-sol") if any(r["model"] == m for r in rows)]
    zarms = ["zs-raw", "zs-desc", "zs-kg"]
    md = ["\n## 1b. Paper-setup replication: zero-shot, full module schema in one prompt (SNAILS prompt template)\n",
          "Same prompt template as SNAILS (`gpt-query-generation.json` + `#Table( col type, ...)` schema block), SQLite "
          "dialect. Arms: **zs-raw** = schema only (the paper's setting); **zs-desc** = + SAP table/column descriptions "
          "inline; **zs-kg** = + descriptions + inferred join paths. Scored with a port of the paper's automatic scorer "
          "(`semantic_compare.compare_gold_to_generated`, reproduces the paper's gpt-4o result_set_match labels on 88/100 questions per level; see check_scorer_agreement.py) "
          "and with ours. Mean ± sd over runs (temperature 0 / reasoning none).\n",
          "| model | level | " + " | ".join(f"{a} (paper scorer)" for a in zarms) + " | " + " | ".join(f"{a} (ours)" for a in zarms) + " | runs |",
          "|---|---|" + "---|" * (2 * len(zarms) + 1)]
    for m in models:
        for lv in LEVELS:
            cells = []
            for key in ("ok_paper", "ok_ours"):
                for a in zarms:
                    per = collections.defaultdict(list)
                    for r in rows:
                        if r["model"] == m and r["level"] == lv and r["arm"] == a:
                            per[r["run"]].append(r)
                    cells.append(msd([pct(v, key) for v in per.values()]))
            nrun = len({r["run"] for r in rows if r["model"] == m})
            md.append(f"| {m} | {lv} | " + " | ".join(cells) + f" | {nrun} |")
    if ("gpt-4o", "native") in pap:
        md.append(f"\nSNAILS paper, gpt-4o (earlier model version, MS SQL dialect): native {pap[('gpt-4o', 'native')][0]:.0f} "
                  f"auto-only / {pap[('gpt-4o', 'native')][1]:.0f} auto+manual; least {pap[('gpt-4o', 'least')][0]:.0f} / "
                  f"{pap[('gpt-4o', 'least')][1]:.0f}. Our zs-raw gpt-4o row is the like-for-like reproduction of the "
                  "auto-only number.\n")
    md.append("Paired test on the majority vote over runs (paper scorer), zero-shot:\n")
    md.append("| model | level | comparison | b01 | b10 | p |\n|---|---|---|---|---|---|")
    for m in models:
        rs = [[r for r in rows if r["model"] == m and r["run"] == k] for k in sorted({r["run"] for r in rows if r["model"] == m})]
        for lv in LEVELS:
            for x, y in (("zs-raw", "zs-desc"), ("zs-desc", "zs-kg"), ("zs-raw", "zs-kg")):
                b01, b10, p = mcnemar(majority(rs, lv, x, "ok_paper"), majority(rs, lv, y, "ok_paper"))
                md.append(f"| {m} | {lv} | {x} -> {y} | {b01} | {b10} | {p:.2g}{' **' if p < 0.01 else ' *' if p < 0.05 else ''} |")
    if crashes:
        md.append(f"\n({crashes} zero-shot jobs crashed and are excluded.)")
    return md


def main():
    loaded = [load(r) for r in sys.argv[1:]]
    by_model = collections.OrderedDict()
    for model, res in loaded:
        by_model.setdefault(model, []).append(res)
    runs = [(m, [r for rs in v for r in rs]) for m, v in by_model.items()]  # pooled over repeat runs
    items = {json.loads(x)["id"]: json.loads(x) for x in open(B / "snails_eval.jsonl", encoding="utf-8")}
    scope = json.loads((B / "snails_scope.json").read_text())
    pap = paper()
    md = ["# SNAILS / SBOD (SAP Business One demo) - does vendor-shipped metadata fix opaque ERP schemas?\n",
          "**SBOD** is the SAP Business One US demo-company database, one of the 9 databases in the SNAILS benchmark "
          "(SIGMOD 2025). It contributes 100 of SNAILS' 503 questions, split across 9 SAP functional modules. "
          "The physical schema has 2,588 tables with SAP's cryptic names (e.g. `OCTG`, `OINV`, `CardCode`); each question "
          "is answered against its module's populated tables only (as in SNAILS).\n",
          "**Levels.** *Native* = SAP's own identifiers. *Least* = SNAILS' N3 (least natural) renaming, applied physically "
          "to a copy of the DB (e.g. `ReconType` -> `RcType`, `PayeeName` -> `Py_nm`).\n",
          "**Arms** (same tool-using agent, same tools and prompt; only the schema context returned by "
          "list/search/describe differs):\n"]
    md += [f"- **{a}**: {ARM_DESC[a]}" for a in ARMS]
    md.append("\nSAP descriptions come from SAP's published B1 data dictionary (shipped in the SNAILS repo), keyed by "
              "native identifier and mapped onto the renamed schema; SNAILS' human-readable renamings are never shown. "
              "Scoring: execution match (gold columns as value multisets, equal row count).\n")

    md.append("## 1. Headline: agent accuracy (%) on the 100 SBOD questions (mean ± sd over repeat runs)\n")
    md.append("| model | scorer | runs | " + " | ".join(f"{lv} {a}" for lv in LEVELS for a in ARMS) + " |")
    md.append("|---|---|---|" + "---|" * 6)
    for model, rsets in by_model.items():
        for key, name in (("ok", "ours"), ("ok_paper", "paper (auto)")):
            if key == "ok_paper" and any(r.get("ok_paper") is None for rs in rsets for r in rs):
                continue
            md.append(f"| {model} (agent) | {name} | {len(rsets)} | " + " | ".join(
                msd([pct([r for r in rs if r['level'] == lv and r['arm'] == a], key) for rs in rsets])
                for lv in LEVELS for a in ARMS) + " |")
    md.append("\nPaper baselines on the same SBOD questions (zero-shot, full module schema in prompt; from SNAILS' released "
              "annotations; *auto* = automatic result-set match only, *auto+manual* = the paper's reported correctness):\n")
    md.append("| model (SNAILS paper) | native auto | native auto+manual | least (N3) auto | least auto+manual | n |\n|---|---|---|---|---|---|")
    for m in PAPER_MODELS:
        if (m, "native") in pap:
            nat, lst = pap[(m, "native")], pap.get((m, "least"), (float("nan"),) * 2 + (0,))
            md.append(f"| {m} | {nat[0]:.0f} | {nat[1]:.0f} | {lst[0]:.0f} | {lst[1]:.0f} | {nat[2]} |")
    md += zeroshot_section(pap)

    md.append("\n## 2. Effect of naturalness (native - least, points; lower is better)\n")
    md.append("| model | raw | prof | kg |\n|---|---|---|---|")
    for model, res in runs:
        md.append(f"| {model} | " + " | ".join(
            f"{pct([r for r in res if r['level'] == 'native' and r['arm'] == a]) - pct([r for r in res if r['level'] == 'least' and r['arm'] == a]):+.0f}"
            for a in ARMS) + " |")

    md.append("\n## 3. Paired significance, agent (exact McNemar on the majority vote over repeat runs; b01 = only right arm correct, b10 = only left arm correct)\n")
    md.append("| model | level | comparison | b01 | b10 | p |\n|---|---|---|---|---|---|")
    for model, rsets in by_model.items():
        for lv in LEVELS:
            for x, y in (("raw", "prof"), ("prof", "kg"), ("raw", "kg")):
                b01, b10, p = mcnemar(majority(rsets, lv, x), majority(rsets, lv, y))
                md.append(f"| {model} | {lv} | {x} -> {y} | {b01} | {b10} | {p:.2g}{' **' if p < 0.01 else ' *' if p < 0.05 else ''} |")

    md.append("\n## 4. By SAP module (accuracy %, least level - the opaque setting)\n")
    mods = sorted({r["module"] for _, res in runs for r in res})
    md.append("| module | N | tables | " + " | ".join(f"{m} {a}" for m, _ in runs for a in ARMS) + " |")
    md.append("|---|---|---|" + "---|" * (3 * len(runs)))
    for mod in mods:
        n = len({r["id"] for _, res in runs for r in res if r["module"] == mod})
        cells = [f"{pct([r for r in res if r['module'] == mod and r['level'] == 'least' and r['arm'] == a]):.0f}"
                 for _, res in runs for a in ARMS]
        md.append(f"| {mod} | {n} | {len(scope['SBODemoUS-' + mod]['native'])} | " + " | ".join(cells) + " |")
    md.append("\nSame, native level:\n")
    md.append("| module | " + " | ".join(f"{m} {a}" for m, _ in runs for a in ARMS) + " |")
    md.append("|---|" + "---|" * (3 * len(runs)))
    for mod in mods:
        md.append(f"| {mod} | " + " | ".join(
            f"{pct([r for r in res if r['module'] == mod and r['level'] == 'native' and r['arm'] == a]):.0f}"
            for _, res in runs for a in ARMS) + " |")

    md.append("\n## 5. Efficiency (mean per question)\n")
    md.append("| model | level | arm | tool calls | search/list calls | describe calls | run_sql calls | seconds |\n|---|---|---|---|---|---|---|---|")
    for model, res in runs:
        for lv in LEVELS:
            for a in ARMS:
                rs = [r for r in res if r["level"] == lv and r["arm"] == a]
                cnt = collections.Counter(t["tool"] for r in rs for t in r["trace"])
                n = len(rs)
                md.append(f"| {model} | {lv} | {a} | {sum(r['calls'] for r in rs) / n:.1f} | "
                          f"{(cnt['search_tables'] + cnt['list_tables']) / n:.1f} | {cnt['describe_table'] / n:.1f} | "
                          f"{cnt['run_sql'] / n:.1f} | {sum(r['secs'] for r in rs) / n:.0f} |")

    md.append("\n## 6. Failure types (least level)\n")
    md.append("| model | arm | wrong row count | wrong/missing values | SQL error / no SQL |\n|---|---|---|---|---|")
    for model, res in runs:
        for a in ARMS:
            rs = [r for r in res if r["level"] == "least" and r["arm"] == a and not r["ok"]]
            c = collections.Counter("rows" if r["why"].startswith("rows") else "col" if "not found" in r["why"] else "err" for r in rs)
            md.append(f"| {model} | {a} | {c['rows']} | {c['col']} | {c['err']} |")

    md.append("\n## 7. Examples where SAP metadata flipped the outcome (least level, prof wrong -> kg right)\n")
    for model, res in [(m, v[0]) for m, v in by_model.items()][:1]:
        idx = {(r["id"], r["arm"]): r for r in res if r["level"] == "least"}
        ex = [i for i in sorted({r["id"] for r in res}) if not idx[(i, "prof")]["ok"] and idx[(i, "kg")]["ok"]][:4]
        for i in ex:
            it = items[i]
            md.append(f"**{i}** ({model}) - *{it['question']}*\n")
            md.append(f"- gold (least): `{' '.join(it['gold_least'].split())[:220]}`")
            md.append(f"- prof SQL ({idx[(i, 'prof')]['why']}): `{' '.join(((idx[(i, 'prof')]['final'] or {}).get('sql') or '').split())[:220]}`")
            md.append(f"- kg SQL (match): `{' '.join(((idx[(i, 'kg')]['final'] or {}).get('sql') or '').split())[:220]}`\n")

    md.append("## 8. Caveats\n")
    md.append("- The agent is a multi-turn tool-using setup; section 1b is the like-for-like zero-shot comparison with the "
              "paper. Paper 'auto+manual' includes human validation we cannot replicate; compare automatic numbers.\n"
              "- 4 of 100 SBOD gold queries return an empty result; an empty agent result matches them.\n"
              "- SAP descriptions cover SAP's standard tables; they are the vendor's dictionary, not hand-written for this benchmark.\n"
              "- Sections 2, 4-6 pool all repeat runs per model; section 7 examples come from the first run.\n"
              "- gpt-4o on the endpoint is version 2024-11-20; the paper used an earlier gpt-4o snapshot.\n"
              "- Literature check (Dec 2026): no published SNAILS/SBOD results beyond the original paper were found, so "
              "the paper's numbers are the reference baseline.")
    out = ROOT / "out" / "sbod_report.md"
    out.write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
