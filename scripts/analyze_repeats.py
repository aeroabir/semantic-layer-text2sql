"""Repeated-run analysis for GPT-6-Sol (and GPT-4.1 reference) on SBOD, using the SNAILS-port scorer.

Per question, success is averaged across runs; arms are compared with a paired bootstrap over questions
(95% CI of the mean difference) and an exact paired sign-flip permutation test on per-question differences.
Usage: .venv\\Scripts\\python.exe scripts\\analyze_repeats.py [runs.json]
  -> out/analysis/repeats_sbod.json, repeats_beaver.json, paper_numbers_6sol.json
Run-dir lists default to the runs reported in the paper; pass a JSON file to point at your own runs.
"""
import json
import math
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "out" / "runs"
RUNS = {
    "gpt-6-sol": {"legacy": ["snails-20261213-121322-gpt-6-sol"],
                  "final": ["snails-20261213-155209-gpt-6-sol", "snails-20261213-160947-gpt-6-sol",
                            "snails-20261224-085742-gpt-6-sol", "snails-20261224-110722-gpt-6-sol",
                            "snails-20261224-123831-gpt-6-sol"]},
    "gpt-4.1": {"legacy": ["snails-20261213-121317-gpt-4.1"],
                "final": ["snails-20261213-155205-gpt-4.1", "snails-20261213-173322-gpt-4.1"]},
}
ARMS, LEVELS, PAIRS = ["raw", "prof", "kg"], ["native", "least"], [("raw", "prof"), ("prof", "kg"), ("raw", "kg")]


def load(d):
    return {(p["id"], p["level"], p["arm"]): bool(p["ok_paper"]) for p in map(json.loads, open(R / d / "paper_scores.jsonl"))}


def mcnemar(a, b):
    n01 = sum(1 for x, y in zip(a, b) if not x and y)
    n10 = sum(1 for x, y in zip(a, b) if x and not y)
    n, k = n01 + n10, min(n01, n10)
    return [n01, n10, 1.0 if n == 0 else min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)]


def signflip_p(diffs, iters=200_000, seed=0):
    d = [x for x in diffs if x != 0]
    if not d:
        return 1.0
    obs, rng = abs(sum(d)), random.Random(seed)
    hit = sum(abs(sum(x if rng.random() < 0.5 else -x for x in d)) >= obs - 1e-12 for _ in range(iters))
    return (hit + 1) / (iters + 1)


def boot_ci(diffs, iters=20_000, seed=1):
    rng, n = random.Random(seed), len(diffs)
    ms = sorted(sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(iters))
    return [100 * ms[int(0.025 * iters)], 100 * ms[int(0.975 * iters)]]


def holm(ps):
    order, m, adj, run = sorted(range(len(ps)), key=lambda i: ps[i]), len(ps), [0.0] * len(ps), 0.0
    for r, i in enumerate(order):
        run = max(run, min(1.0, (m - r) * ps[i]))
        adj[i] = run
    return adj


def main():
    out = {}
    for model, groups in RUNS.items():
        runs = {d: load(d) for g in groups.values() for d in g}
        for lv in LEVELS:
            ids = sorted({i for (i, l, a) in runs[groups["final"][0]] if l == lv})
            base = f"{model}|{lv}"
            for arm in ARMS:
                accs = {d: 100 * sum(runs[d][(i, lv, arm)] for i in ids) / len(ids) for d in runs}
                fin = [accs[d] for d in groups["final"]]
                out[f"{base}|{arm}"] = dict(per_run=accs, final_mean=sum(fin) / len(fin),
                                           final_sd=(sum((x - sum(fin) / len(fin)) ** 2 for x in fin) / max(1, len(fin) - 1)) ** .5,
                                           n_final=len(fin))
            for x, y in PAIRS:
                fin = groups["final"]
                px = [sum(runs[d][(i, lv, x)] for d in fin) / len(fin) for i in ids]
                py = [sum(runs[d][(i, lv, y)] for d in fin) / len(fin) for i in ids]
                diffs = [b - a for a, b in zip(px, py)]
                out[f"{base}|{x}->{y}"] = dict(
                    mean_diff=100 * sum(diffs) / len(diffs), ci95=boot_ci(diffs), p_signflip=signflip_p(diffs),
                    q_improved=sum(d > 0 for d in diffs), q_worse=sum(d < 0 for d in diffs),
                    mcnemar_per_run={d: mcnemar([runs[d][(i, lv, x)] for i in ids], [runs[d][(i, lv, y)] for i in ids]) for d in runs})
    for model in RUNS:
        keys = [k for k in out if k.startswith(model) and "->" in k]
        for k, a in zip(keys, holm([out[k]["p_signflip"] for k in keys])):
            out[k]["p_holm"] = a
    (ROOT / "out" / "analysis").mkdir(parents=True, exist_ok=True)
    json.dump(out, open(ROOT / "out" / "analysis" / "repeats_sbod.json", "w"), indent=1)
    beaver()
    paper_numbers()
    for k, v in out.items():
        if "->" in k:
            print(f"{k:28} diff={v['mean_diff']:+5.1f} CI=[{v['ci95'][0]:+.1f},{v['ci95'][1]:+.1f}] "
                  f"+{v['q_improved']}/-{v['q_worse']} p={v['p_signflip']:.2g} holm={v['p_holm']:.2g}")
        else:
            print(f"{k:28} mean={v['final_mean']:.1f} sd={v['final_sd']:.1f} n={v['n_final']} runs={[round(x) for x in v['per_run'].values()]}")


def wilson(k, n, z=1.96):
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** .5) / (1 + z * z / n)
    return [round(100 * (c - h), 1), round(100 * (c + h), 1)]


def paper_numbers():
    """Every GPT-6-Sol number quoted in the paper, with the paper's statistics (majority vote over runs + exact McNemar)."""
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import report_beaver as RB
    import agent_beaver as AB
    out = {}
    # --- SBOD: majority-vote McNemar for both models (GPT-4.1: 3 runs as in the paper; GPT-6-Sol: 5 final-code runs)
    sb = {"gpt-4.1": RUNS["gpt-4.1"]["legacy"] + RUNS["gpt-4.1"]["final"], "gpt-6-sol": RUNS["gpt-6-sol"]["final"]}
    tests = []
    for model, ds in sb.items():
        runs = [load(d) for d in ds]
        for lv in LEVELS:
            ids = sorted({i for (i, l, a) in runs[0] if l == lv})
            maj = {a: [sum(r[(i, lv, a)] for r in runs) * 2 > len(runs) for i in ids] for a in ARMS}
            for a in ARMS:
                out[f"sbod|{model}|{lv}|{a}|maj_wilson"] = wilson(sum(maj[a]), len(ids))
            for x, y in PAIRS:
                k = f"sbod|{model}|{lv}|{x}->{y}"
                out[k] = mcnemar(maj[x], maj[y])
                tests.append(k)
        calls = {}
        for d in ds:
            for x in map(json.loads, open(R / d / "results.jsonl", encoding="utf-8")):
                calls.setdefault((x["level"], x["arm"]), []).append(x["calls"])
        for (lv, a), v in calls.items():
            out[f"sbod|{model}|{lv}|{a}|calls"] = sum(v) / len(v)
    for k, a in zip(tests, holm([out[k][2] for k in tests])):
        out[k].append(a)
    # --- BEAVER (GPT-6-Sol, 5 runs each)
    for s in ["dw", "nova", "neutron", "dw_real"]:
        for it in json.load(open(AB.B / "beaver2026" / s / "dev_sampled.json", encoding="utf-8")):
            RB.gold26[f"{s}#{it['id']}"] = it["sql"]
    M, U = [RB.load(R / d) for d in BEAVER_MAIN], [RB.load(R / d) for d in BEAVER_USAGE]
    for runs, arms in [(M, ["raw", "prof"]), (U, ["tk"])]:
        for a in arms:
            per = [100 * sum(bool(r.get("official")) for (i, x), r in run.items() if x == a) / 400 for run in runs]
            m = sum(per) / len(per)
            out[f"beaver|{a}|avg_per_run"] = per
            out[f"beaver|{a}|avg_mean_sd"] = [m, (sum((p - m) ** 2 for p in per) / (len(per) - 1)) ** .5]
    allruns = M + U

    def maj(runs, arm, sets):
        ids = sorted(i for (i, a), r in runs[0].items() if a == arm and r["set"] in sets)
        return {i: sum(bool(r[(i, arm)].get("official")) for r in runs) * 2 > len(runs) for i in ids}

    S4, S3 = ["dw", "nova", "neutron", "dw_real"], ["dw", "neutron", "dw_real"]
    for (x, rx), (y, ry), sets, tag in [(("raw", M), ("prof", M), S4, "all"), (("prof", M), ("kg", M), ["dw", "dw_real"], "dw2"),
                                       (("prof", M), ("tk", U), S4, "all"), (("prof", M), ("tkS", U), S3, "all3"),
                                       (("prof", M), ("tk", U), ["dw_real"], "dw_real"), (("prof", M), ("tkS", U), ["dw_real"], "dw_real"),
                                       (("raw", M), ("prof", M), ["dw_real"], "dw_real")]:
        a, b = maj(rx, x, sets), maj(ry, y, sets)
        ids = sorted(set(a) & set(b))
        out[f"beaver|{x}->{y}|{tag}|mcnemar_maj"] = mcnemar([a[i] for i in ids], [b[i] for i in ids]) + [len(ids)]
    for a, runs in [("prof", M), ("tk", U)]:
        m = maj(runs, a, S4)
        out[f"beaver|{a}|maj_wilson400"] = [sum(m.values()), wilson(sum(m.values()), len(m))]
        cats = {}
        for run in runs:
            for (i, x), r in run.items():
                if x == a:
                    cats.setdefault(r.get("category") or "?", []).append(bool(r.get("official")))
        out[f"beaver|{a}|category_mean"] = {c: 100 * sum(v) / len(v) for c, v in cats.items()}
    for a, runs in [("prof", M), ("tk", U), ("tkS", U)]:
        per = [100 * sum(bool(r.get("official")) for (i, x), r in run.items() if x == a and r["set"] in S3) / 300 for run in runs]
        out[f"beaver|{a}|same300_mean"] = sum(per) / len(per)
    eg = RB.empty_gold_ids(M[0])
    rng = {}
    for d, run in zip(BEAVER_MAIN + BEAVER_USAGE, allruns):
        for (i, a), r in run.items():
            if r["set"] == "dw_real" and i not in eg:
                rng.setdefault((d, a), 0)
                rng[(d, a)] += bool(r.get("official"))
    out["beaver|dw_real_nonempty_range"] = [min(rng.values()), max(rng.values()), len(eg)]
    out["beaver|dw_real_nonempty_by_arm"] = {a: sorted(v for (d, x), v in rng.items() if x == a) for a in {x for _, x in rng}}
    json.dump(out, open(ROOT / "out" / "analysis" / "paper_numbers_6sol.json", "w"), indent=1)
    for k, v in out.items():
        print(k, v)


BEAVER_MAIN = ["beaver26-20261213-204652-gpt-6-sol", "beaver26-20261213-222425-gpt-6-sol", "beaver26-20261224-085746-gpt-6-sol",
               "beaver26-20261224-162343-gpt-6-sol", "beaver26-20261224-193954-gpt-6-sol"]
BEAVER_USAGE = ["beaver26-20261214-190836-gpt-6-sol", "beaver26-20261224-085750-gpt-6-sol", "beaver26-20261224-120142-gpt-6-sol",
                "beaver26-20261224-143557-gpt-6-sol", "beaver26-20261224-163126-gpt-6-sol"]


def beaver():
    """GPT-6-Sol BEAVER 2026: per-set accuracy (official scorer) over 5 runs and paired per-question comparisons."""
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import report_beaver as RB
    M, U = [RB.load(R / d) for d in BEAVER_MAIN], [RB.load(R / d) for d in BEAVER_USAGE]

    def rate(runs, arm, s):
        ids = sorted({i for (i, a), r in runs[0].items() if a == arm and r["set"] == s})
        return {i: sum(bool(r[(i, arm)].get("official")) for r in runs) / len(runs) for i in ids}

    out, sets = {}, ["dw", "nova", "neutron", "dw_real"]
    for runs, arms in [(M, ["raw", "prof", "kg"]), (U, ["tk", "tkS"])]:
        for s in sets:
            for arm in arms:
                per = [100 * sum(bool(r.get("official")) for (i, a), r in run.items() if a == arm and r["set"] == s)
                       / max(1, sum(1 for (i, a), r in run.items() if a == arm and r["set"] == s)) for run in runs]
                if any((i, arm) in runs[0] for i in rate(runs, arm, s)):
                    m = sum(per) / len(per)
                    out[f"{s}|{arm}"] = dict(per_run=per, mean=m, sd=(sum((x - m) ** 2 for x in per) / (len(per) - 1)) ** .5)
    for s in sets:
        r = {arm: rate(M, arm, s) for arm in ["raw", "prof", "kg"]} | {arm: rate(U, arm, s) for arm in ["tk", "tkS"]}
        for x, y in [("raw", "prof"), ("raw", "kg"), ("prof", "kg"), ("prof", "tk"), ("prof", "tkS"), ("raw", "tk")]:
            if not r[x] or not r[y]:
                continue
            ids = sorted(set(r[x]) & set(r[y]))
            d = [r[y][i] - r[x][i] for i in ids]
            out[f"{s}|{x}->{y}"] = dict(n=len(ids), mean_diff=100 * sum(d) / len(d), ci95=boot_ci(d), p_signflip=signflip_p(d),
                                        q_improved=sum(v > 0 for v in d), q_worse=sum(v < 0 for v in d))
    keys = [k for k in out if "->" in k]
    for k, a in zip(keys, holm([out[k]["p_signflip"] for k in keys])):
        out[k]["p_holm"] = a
    for arm in ["raw", "prof", "kg", "tk", "tkS"]:
        ks = [f"{s}|{arm}" for s in sets if f"{s}|{arm}" in out]
        out[f"avg|{arm}"] = dict(sets=[k.split("|")[0] for k in ks], mean=sum(out[k]["mean"] for k in ks) / len(ks))
    json.dump(out, open(ROOT / "out" / "analysis" / "repeats_beaver.json", "w"), indent=1)
    for k, v in out.items():
        if "->" in k:
            print(f"BEAVER {k:20} diff={v['mean_diff']:+5.1f} CI=[{v['ci95'][0]:+.1f},{v['ci95'][1]:+.1f}] "
                  f"+{v['q_improved']}/-{v['q_worse']} p={v['p_signflip']:.2g} holm={v['p_holm']:.2g}")
        elif k.startswith("avg"):
            print(f"BEAVER {k:20} mean={v['mean']:.1f} over {v['sets']}")
        else:
            print(f"BEAVER {k:20} mean={v['mean']:.1f} sd={v['sd']:.1f} runs={[round(x) for x in v['per_run']]}")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:  # optional JSON {"sbod": {model: {"legacy": [...], "final": [...]}}, "beaver_main": [...], "beaver_usage": [...]}
        cfg = json.load(open(sys.argv[1], encoding="utf-8"))
        RUNS.update(cfg.get("sbod", {}))
        BEAVER_MAIN[:] = cfg.get("beaver_main", BEAVER_MAIN)
        BEAVER_USAGE[:] = cfg.get("beaver_usage", BEAVER_USAGE)
    main()
