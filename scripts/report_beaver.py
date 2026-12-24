"""BEAVER report. Usage: python scripts/report_beaver.py <run_dir> [<run_dir> ...]  ->  out/beaver_report.md
Handles both the old public version (beaver-*) and the 2026 HF leaderboard samples (beaver26-*)."""
import collections
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import agent_beaver as AB  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ARMS = ["raw", "prof", "kg"]
LEADERBOARD = [("NVIDIA Auto-Ontology + Claude-Opus-5.5", 14.1), ("ReFoRCE + Claude-Opus-5.5", 14.0),
               ("ReFoRCE (paper, avg over LLMs)", 9.5), ("ReFoRCE + Claude 4.5 Sonnet (paper best)", 11.4)]


def load(d):
    rs = [json.loads(x) for x in open(Path(d) / "results.jsonl", encoding="utf-8")]
    return {(r["id"], r["arm"]): r for r in rs}


def mcnemar(a, b):
    """exact two-sided McNemar on paired booleans"""
    n01 = sum(1 for x, y in zip(a, b) if not x and y)
    n10 = sum(1 for x, y in zip(a, b) if x and not y)
    n = n01 + n10
    if n == 0:
        return n01, n10, 1.0
    k = min(n01, n10)
    p = 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return n01, n10, min(1.0, p)


def pct(xs):
    return f"{100 * sum(xs) / len(xs):.1f}" if xs else "-"


def empty_gold_ids(rs):
    """ids whose gold query returns no rows (the official scorer counts both-empty as correct)"""
    its = {r["id"]: r for r in rs.values()}
    out = set()
    for i, r in its.items():
        if r["set"] != "dw_real":
            continue
        try:
            _, rows = AB.run_sql(r["db"], gold26[i], 1, 300)
            if not rows:
                out.add(i)
        except Exception:  # noqa: BLE001
            out.add(i)
    return out


gold26 = {}


def section_v26(runs, L):
    for s in ["dw", "nova", "neutron", "dw_real"]:
        for it in json.load(open(AB.B / "beaver2026" / s / "dev_sampled.json", encoding="utf-8")):
            gold26[f"{s}#{it['id']}"] = it["sql"]
    L.append("## BEAVER 2026 leaderboard samples (Setting 0, end-to-end, 4 x 100 questions)\n")
    L.append("Scorer = port of the official `eval/utils/ex_acc.compare_results` (set equality after str/strip, equal column "
             "count/order, both-empty = correct). `ok` = our lenient scorer (column-subset / order-insensitive).\n")
    L.append("Leaderboard / paper reference (Setting 0): " + "; ".join(f"{n} {v}" for n, v in LEADERBOARD) + ".\n")
    summary = collections.defaultdict(list)
    for name, rs in runs:
        eg = empty_gold_ids(rs)
        L.append(f"### {name} ({len([n for n, _ in runs if n == name])} run(s); this section = one run)\n")
        L.append("| split | " + " | ".join(f"{a} official | {a} ok" for a in ARMS) + " |")
        L.append("|---|" + "---|---|" * len(ARMS))
        allv = collections.defaultdict(list)
        allv_ne = collections.defaultdict(list)
        for s in ["dw", "nova", "neutron", "dw_real"]:
            cells = []
            for a in ARMS:
                xs = [r for (i, arm), r in rs.items() if arm == a and r["set"] == s]
                cells += [pct([bool(r.get("official")) for r in xs]), pct([r["ok"] for r in xs])]
                if a != "kg":
                    allv[a] += [bool(r.get("official")) for r in xs]
                    allv_ne[a] += [bool(r.get("official")) for r in xs if r["id"] not in eg]
            L.append(f"| {s} | " + " | ".join(cells) + " |")
        L.append("| **avg (4 splits)** | " + " | ".join(
            (f"{pct(allv[a])} | -" if a != "kg" else "- | -") for a in ARMS) + " |")
        L.append(f"\nAvg excluding the {len(eg)} empty-gold dw_real questions: "
                 + ", ".join(f"{a} {pct(allv_ne[a])}" for a in ["raw", "prof"]) + ".\n")
        summary[name].append({a: 100 * sum(allv[a]) / len(allv[a]) for a in ["raw", "prof"] if allv[a]})
        # kg vs prof on dw splits
        for s in ["dw", "dw_real"]:
            ids = sorted({i for (i, a) in rs if a == "kg" and rs[(i, a)]["set"] == s and (i, "prof") in rs})
            if ids:
                n01, n10, p = mcnemar([bool(rs[(i, "prof")].get("official")) for i in ids],
                                      [bool(rs[(i, "kg")].get("official")) for i in ids])
                L.append(f"- {s}: kg vs prof (official): +{n01} / -{n10}, McNemar p={p:.3g}")
        ids = sorted({i for (i, a) in rs if a == "raw" and (i, "prof") in rs})
        n01, n10, p = mcnemar([bool(rs[(i, "raw")].get("official")) for i in ids],
                              [bool(rs[(i, "prof")].get("official")) for i in ids])
        L.append(f"- all splits: prof vs raw (official): +{n01} / -{n10}, McNemar p={p:.3g}\n")
        cats = sorted({r.get("category") or "?" for r in rs.values()})
        L.append("Per category (official). kg runs on dw/dw_real only, so it is compared with prof on those same questions:\n")
        L.append("| category | n (all) | raw | prof | n (dw splits) | prof (dw) | kg (dw) |")
        L.append("|---|---|---|---|---|---|---|")
        dws = ("dw", "dw_real")
        for c in cats:
            def sel(a, only_dw=False):
                return [bool(r.get("official")) for r in rs.values() if r["arm"] == a
                        and (r.get("category") or "?") == c and (not only_dw or r["set"] in dws)]
            L.append(f"| {c} | {len(sel('raw'))} | {pct(sel('raw'))} | {pct(sel('prof'))} | {len(sel('kg', True))} | "
                     f"{pct(sel('prof', True))} | {pct(sel('kg', True))} |")
        crashes = sum(1 for r in rs.values() if r["why"].startswith("crash"))
        L.append(f"\nCrashes: {crashes}. Mean agent seconds: {sum(r['secs'] for r in rs.values()) / len(rs):.0f}.\n")
    L.append("### Summary: 4-split average, official scorer (mean ± sd over runs)\n")
    L.append("| model | runs | raw | prof |")
    L.append("|---|---|---|---|")
    for name, xs in summary.items():
        def ms(a):
            v = [x[a] for x in xs if a in x]
            m = sum(v) / len(v)
            sd = (sum((y - m) ** 2 for y in v) / (len(v) - 1)) ** 0.5 if len(v) > 1 else 0.0
            return f"{m:.1f} ± {sd:.1f}"
        L.append(f"| {name} | {len(xs)} | {ms('raw')} | {ms('prof')} |")
    L.append("")


def section_old(runs, L):
    L.append("## BEAVER old public version (May 2025; dw + nw full dev sets)\n")
    L.append("`ok` = lenient scorer, `strict` = exact multiset. kg (dw only) = MIT data-dictionary descriptions + "
             "join keys documented in the release (`dw_join_keys`) -- NOT a Setting-0-clean signal.\n")
    for name, rs in runs:
        L.append(f"### {name}\n")
        L.append("| set | " + " | ".join(f"{a} ok | {a} strict" for a in ARMS) + " |")
        L.append("|---|" + "---|---|" * len(ARMS))
        for s in ["dw", "nw"]:
            cells = []
            for a in ARMS:
                xs = [r for r in rs.values() if r["arm"] == a and r["set"] == s]
                cells += [pct([r["ok"] for r in xs]), pct([r["strict"] for r in xs])]
            L.append(f"| {s} | " + " | ".join(cells) + " |")
        ids = sorted({i for (i, a) in rs if a == "kg" and (i, "prof") in rs})
        if ids:
            n01, n10, p = mcnemar([rs[(i, "prof")]["ok"] for i in ids], [rs[(i, "kg")]["ok"] for i in ids])
            L.append(f"\n- dw kg vs prof (ok): +{n01} / -{n10}, McNemar p={p:.3g}")
        eg = sum(1 for r in rs.values() if "empty gold" in r["why"] and r["ok"])
        L.append(f"- matches where the gold result is empty (flagged): {eg}; "
                 f"crashes: {sum(1 for r in rs.values() if r['why'].startswith('crash'))}\n")


def near_dup_stats(L):
    """max token-Jaccard of each test question to any train question (random / strict train)"""
    tok = lambda s: set(AB._toks(s))  # noqa: E731
    L.append("Closest-train-question similarity (token Jaccard; share of test questions with max >= 0.8 / median max):\n")
    L.append("| split | random: >=0.8 | random: median | strict: >=0.8 | strict: median |")
    L.append("|---|---|---|---|---|")
    for s in ["dw", "nova", "neutron", "dw_real"]:
        test = json.load(open(AB.B / "beaver2026" / s / "dev_sampled.json", encoding="utf-8"))
        cells = []
        for var in ["random", "strict"]:
            tr = [tok(p["q"]) for p in json.load(open(AB.TKG / f"{s}_{var}.json", encoding="utf-8"))["patterns"]]
            mx = sorted(max((len(q & t) / len(q | t) for t in tr), default=0) for q in (tok(x["question"]) for x in test))
            cells += [f"{100 * sum(m >= 0.8 for m in mx) / len(mx):.0f}%", f"{mx[len(mx) // 2]:.2f}"]
        L.append(f"| {s} | " + " | ".join(cells) + " |")
    L.append("")


def section_tk(base, tkruns, L):
    """train-mined KG ablation; prof baseline = same model's first baseline run"""
    L.append("## Train-mined knowledge graph (BEAVER 2026, Setting 0 + knowledge mined from train only)\n")
    L.append("No official train split exists; train = dev minus the official 100-question sample of that split "
             "(dw_real uses the dw train). Arms on top of prof: **tkJ** = join keys used by train queries; **tkR** = "
             "annotated column aliases + values used + domain rules (business phrase => predicate); **tkP** = 3 most "
             "similar solved train questions with their SQL (BM25); **tk** = all; **tkS** = all, mined from the *strict* "
             "train (items sharing a table set with any test question removed; not possible for nova, where every test "
             "table set occurs in train). Official scorer.\n")
    near_dup_stats(L)
    arms = ["prof", "tkJ", "tkR", "tkP", "tk", "tkS"]
    for name, rs in tkruns:
        b = next((r for n, r in base if n == name), None)
        rs = dict(rs)
        if b:
            rs.update({k: v for k, v in b.items() if k[1] == "prof"})
        L.append(f"### {name}\n")
        L.append("| split | " + " | ".join(arms) + " |")
        L.append("|---|" + "---|" * len(arms))
        avg = collections.defaultdict(list)
        for s in ["dw", "nova", "neutron", "dw_real"]:
            cells = []
            for a in arms:
                xs = [bool(r.get("official")) for r in rs.values() if r["arm"] == a and r["set"] == s]
                cells.append(pct(xs))
                avg[a] += xs
            L.append(f"| {s} | " + " | ".join(cells) + " |")
        L.append("| **avg** | " + " | ".join(pct(avg[a]) for a in arms) + " |")
        ids_s = {i for (i, x) in rs if x == "tkS"}
        if ids_s:
            L.append(f"\nOn the tkS questions only (nova excluded): prof {pct([bool(rs[(i, 'prof')].get('official')) for i in ids_s if (i, 'prof') in rs])}"
                     f", tk {pct([bool(rs[(i, 'tk')].get('official')) for i in ids_s if (i, 'tk') in rs])}"
                     f", tkS {pct([bool(rs[(i, 'tkS')].get('official')) for i in ids_s])}.")
        L.append("")
        for a in ["tkJ", "tkR", "tkP", "tk", "tkS"]:
            ids = sorted({i for (i, x) in rs if x == a and (i, "prof") in rs})
            if ids:
                n01, n10, p = mcnemar([bool(rs[(i, "prof")].get("official")) for i in ids],
                                      [bool(rs[(i, a)].get("official")) for i in ids])
                L.append(f"- {a} vs prof: +{n01} / -{n10}, McNemar p={p:.3g} (n={len(ids)})")
        cats = sorted({r.get("category") or "?" for r in rs.values()})
        L.append("\nPer category (all splits; tkS excludes nova):\n")
        L.append("| category | " + " | ".join(arms) + " |")
        L.append("|---|" + "---|" * len(arms))
        for c in cats:
            L.append(f"| {c} | " + " | ".join(pct([bool(r.get("official")) for r in rs.values()
                                                     if r["arm"] == a and (r.get("category") or "?") == c]) for a in arms) + " |")
        L.append(f"\nCrashes: {sum(1 for r in rs.values() if r['why'].startswith('crash'))}.\n")


def main():
    old, v26, tk = [], [], []
    for d in sys.argv[1:]:
        p = Path(d)
        name, rs = p.name.split("-", 3)[-1], load(p)
        if not p.name.startswith("beaver26-"):
            old.append((name, rs))
        elif any(a in AB.TK_ARMS for _, a in rs):
            tk.append((name, rs))
        else:
            v26.append((name, rs))
    L = ["# BEAVER results\n"]
    if v26:
        section_v26(v26, L)
    if tk:
        section_tk(v26, tk, L)
    if old:
        section_old(old, L)
    out = ROOT / "out" / "beaver_report.md"
    out.write_text("\n".join(L), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
