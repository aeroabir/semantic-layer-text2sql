"""Re-score the SNAILS paper's released gpt-4o SBOD predictions with our port of its automatic scorer and report agreement with result_set_match."""
import glob, json, re, sys, collections, concurrent.futures as cf
from pathlib import Path
import openpyxl, os
os.chdir(Path(__file__).resolve().parents[1]); sys.path.insert(0, "scripts")
from agent_snails import LEVEL_DB
from snails_paper_scorer import paper_match
ANN = "benchmarks/snails/data/nl-to-sql_performance_annotations"
out = []
for lv, tag in [("native", "NATIVE"), ("least", "N3")]:
    files = sorted(glob.glob(f"{ANN}/SBODemoUS-*-{tag}-{tag}-gpt-4o-evaluation-*.xlsx"))
    seen = {}
    for f in files:
        mod = re.match(r".*SBODemoUS-(.+?)-(NATIVE|N\d)-", f).group(1)
        rows = list(openpyxl.load_workbook(f, read_only=True).active.iter_rows(values_only=True))
        h = {k: i for i, k in enumerate(rows[0])}
        for r in rows[1:]:
            if r[h["number"]] is None: continue
            seen[(mod, int(r[h["number"]]))] = dict(lv=lv, mod=mod, n=int(r[h["number"]]), gold=r[h["query_gold"]],
                pred=r[h["query_predicted"]], rsm=str(r[h["result_set_match"]]) in ("1", "True"), note=str(r[h["result_set_compare_note"]]))
    out += list(seen.values())
db = LEVEL_DB["native"] / "SBODemoUS.sqlite"
def sc(x):
    try: ok, why = paper_match(db, x["gold"], x["pred"])
    except Exception as e: ok, why = None, "err " + str(e)[:80]
    return {**x, "ours": ok, "why": why}
with cf.ThreadPoolExecutor(8) as ex: res = list(ex.map(sc, out))
for lv in ["native", "least"]:
    rs = [r for r in res if r["lv"] == lv]
    ran = [r for r in rs if r["ours"] is not None and not str(r["why"]).startswith(("gen error", "gold error"))]
    print(lv, "n", len(rs), "ran", len(ran), "agree_all", sum(bool(r["ours"]) == r["rsm"] for r in rs),
          "agree_ran", sum(r["ours"] == r["rsm"] for r in ran))
    print("  why", collections.Counter(str(r["why"])[:30] for r in rs).most_common(6))
json.dump([{k: r[k] for k in ("lv","mod","n","rsm","ours","why","note")} for r in res],
          open("results/scorer_agreement_gpt4o.json", "w"), indent=1, default=str)
