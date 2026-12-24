"""Summarize SNAILS runs -> out/snails_report.md.  Usage: python scripts/report_snails.py <run_dir> [<run_dir> ...]"""
from __future__ import annotations

import collections
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAPER_GPT4O = {"native": 58, "least": 39}  # SNAILS paper, read off chart (approx.), zero-shot full-schema prompt
SHORT = {"ASIS_20161108_HerpInv_Database": "ASIS", "CratersWildlifeObservations": "CWO", "KlamathInvasiveSpecies": "KIS",
         "NorthernPlainsFireManagement": "NPFM", "PacificIslandLandbirds": "PILB", "NYSED_SRC2022": "NYSED",
         "SBODemoUS": "SBOD (SAP B1)"}


def mcnemar(a: dict, b: dict):
    ids = a.keys() & b.keys()
    b01 = sum(1 for i in ids if not a[i] and b[i])
    b10 = sum(1 for i in ids if a[i] and not b[i])
    n = b01 + b10
    p = 1.0 if n == 0 else min(1.0, 2 * sum(math.comb(n, k) for k in range(min(b01, b10) + 1)) / 2 ** n)
    return b01, b10, p


def pct(rs):
    return f"{100 * sum(r['ok'] for r in rs) / len(rs):.1f}" if rs else "-"


def report(run: Path) -> str:
    res = [json.loads(x) for x in open(run / "results.jsonl", encoding="utf-8")]
    model = run.name.split("-", 3)[-1]
    arms = [a for a in ("raw", "prof", "kg") if any(r["arm"] == a for r in res)]
    levels = [lv for lv in ("native", "least") if any(r["level"] == lv for r in res)]
    dbs = sorted({r["db"] for r in res}, key=lambda d: (d == "SBODemoUS", d))
    sel = lambda **k: [r for r in res if all(r[x] == v for x, v in k.items())]  # noqa: E731
    out = [f"## {model}  ({len(res)} agent runs, `{run.name}`)\n",
           "Execution accuracy (%) by database, naturalness level and context arm. kg = prof + SAP vendor descriptions (SBOD only).\n",
           "| DB | N | " + " | ".join(f"{lv} {a}" for lv in levels for a in arms) + " |",
           "|---|---|" + "---|" * (len(levels) * len(arms))]
    for d in dbs + ["non-SBOD (8 DBs)", "ALL"]:
        f = (lambda r: r["db"] == d) if d in dbs else (lambda r: r["db"] != "SBODemoUS") if d.startswith("non") else (lambda r: True)
        n = len({r["id"] for r in res if f(r)})
        cells = [pct([r for r in res if f(r) and r["level"] == lv and r["arm"] == a]) if not (a == "kg" and d != "SBODemoUS" and d in dbs or a == "kg" and d.startswith("non")) else "=prof"
                 for lv in levels for a in arms]
        name = f"**{SHORT.get(d, d)}**" if d in ("ALL", "SBODemoUS") else SHORT.get(d, d)
        out.append(f"| {name} | {n} | " + " | ".join(cells) + " |")
    # "best available" arm per question: kg for SBOD, prof elsewhere
    out.append(f"\nBest-available-context arm (kg on SBOD, prof elsewhere) vs raw, {len({r['id'] for r in res})} questions:\n")
    out.append("| level | raw | ontology layer | paper GPT-4o (zero-shot) |\n|---|---|---|---|")
    for lv in levels:
        raw = sel(level=lv, arm="raw")
        best = [r for r in res if r["level"] == lv and r["arm"] == ("kg" if r["db"] == "SBODemoUS" else "prof")]
        out.append(f"| {lv} | {pct(raw)} | {pct(best)} | ~{PAPER_GPT4O.get(lv, '-')} |")
    out.append("\nOpacity penalty (native - least, percentage points):\n")
    out.append("| arm | all | non-SBOD | SBOD |\n|---|---|---|---|")
    for a in arms:
        row = []
        for f in (lambda r: True, lambda r: r["db"] != "SBODemoUS", lambda r: r["db"] == "SBODemoUS"):
            n_, l_ = [r for r in res if f(r) and r["arm"] == a and r["level"] == "native"], [r for r in res if f(r) and r["arm"] == a and r["level"] == "least"]
            row.append(f"{float(pct(n_)) - float(pct(l_)):+.1f}" if n_ and l_ else "-")
        out.append(f"| {a} | " + " | ".join(row) + " |")
    out.append("\nPaired McNemar (exact) - b01 = only the second arm correct, b10 = only the first:\n")
    out.append("| comparison | level | scope | b01 | b10 | p |\n|---|---|---|---|---|---|")
    for x, y, scope in (("raw", "prof", "all"), ("raw", "prof", "non-SBOD"), ("raw", "prof", "SBOD"), ("prof", "kg", "SBOD"), ("raw", "kg", "SBOD")):
        for lv in levels:
            f = {"all": lambda r: True, "non-SBOD": lambda r: r["db"] != "SBODemoUS", "SBOD": lambda r: r["db"] == "SBODemoUS"}[scope]
            A = {r["id"]: r["ok"] for r in res if f(r) and r["level"] == lv and r["arm"] == x}
            Bm = {r["id"]: r["ok"] for r in res if f(r) and r["level"] == lv and r["arm"] == y}
            if A and Bm:
                b01, b10, p = mcnemar(A, Bm)
                out.append(f"| {x} -> {y} | {lv} | {scope} | {b01} | {b10} | {p:.3g}{' *' if p < 0.05 else ''} |")
    for lv in levels:
        A = {r["id"]: r["ok"] for r in res if r["level"] == lv and r["arm"] == "raw"}
        Bm = {r["id"]: r["ok"] for r in res if r["level"] == lv and r["arm"] == ("kg" if r["db"] == "SBODemoUS" else "prof")}
        b01, b10, p = mcnemar(A, Bm)
        out.append(f"| raw -> best-available | {lv} | all {len(A)} | {b01} | {b10} | {p:.3g}{' *' if p < 0.05 else ''} |")
    out.append("\nEfficiency (mean per question):\n")
    out.append("| level | arm | tool calls | seconds | crashes |\n|---|---|---|---|---|")
    for lv in levels:
        for a in arms:
            rs = sel(level=lv, arm=a)
            out.append(f"| {lv} | {a} | {sum(r['calls'] for r in rs) / len(rs):.1f} | {sum(r['secs'] for r in rs) / len(rs):.0f} | "
                       f"{sum(1 for r in rs if r['why'].startswith('crash'))} |")
    why = collections.Counter(r["why"].split(":")[0].split(" gold=")[0] for r in res if not r["ok"])
    out.append("\nFailure types: " + ", ".join(f"{k} {v}" for k, v in why.most_common()) + "\n")
    return "\n".join(out)


def main():
    runs = [Path(p) for p in sys.argv[1:]]
    md = ["# SNAILS: does an ontology layer recover accuracy lost to opaque identifiers?\n",
          "Agent: same tool-using SQL agent in every arm (list/search/describe/run_sql, <=20 turns). Levels: Native identifiers "
          "vs Least (SNAILS N3 abbreviations, DB physically renamed). Scoring: execution match (gold columns as value multisets, "
          "equal row count) - stricter/looser in places than the paper's manually validated scoring, so paper numbers are indicative only.\n"]
    md += [report(r) for r in runs]
    p = ROOT / "out" / "snails_report.md"
    p.write_text("\n\n".join(md), encoding="utf-8")
    print("\n\n".join(md))


if __name__ == "__main__":
    main()
