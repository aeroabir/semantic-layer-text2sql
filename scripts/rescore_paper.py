"""Re-score SNAILS agent runs (SBOD rows) with the paper's automatic scorer.

Writes <run_dir>/paper_scores.jsonl: {id, level, arm, ok_paper, why_paper}. Skips dirs already scored unless --force.
Usage: .venv\\Scripts\\python.exe scripts\\rescore_paper.py RUN_DIR [RUN_DIR ...] [--force]
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_snails import B, LEVEL_DB  # noqa: E402
from snails_paper_scorer import paper_match  # noqa: E402


def main():
    force = "--force" in sys.argv
    dirs = [Path(x) for x in sys.argv[1:] if x != "--force"]
    gold = {json.loads(x)["id"]: json.loads(x) for x in open(B / "snails_eval.jsonl", encoding="utf-8")}

    def score(r):
        db = LEVEL_DB[r["level"]] / "SBODemoUS.sqlite"
        try:
            ok, why = paper_match(db, gold[r["id"]][f"gold_{r['level']}"], (r.get("final") or {}).get("sql"))
        except Exception as e:  # noqa: BLE001
            ok, why = False, f"scorer error: {str(e)[:150]}"
        return {"id": r["id"], "level": r["level"], "arm": r["arm"], "ok_paper": ok, "why_paper": why, "ok": r["ok"]}

    for d in dirs:
        out = d / "paper_scores.jsonl"
        if out.exists() and not force:
            print(f"skip {d.name}")
            continue
        rows = [json.loads(x) for x in open(d / "results.jsonl", encoding="utf-8")]
        rows = [r for r in rows if r["db"] == "SBODemoUS"]
        with cf.ThreadPoolExecutor(8) as ex:
            res = list(ex.map(score, rows))
        with open(out, "w", encoding="utf-8") as f:
            for r in res:
                f.write(json.dumps(r) + "\n")
        agree = sum(r["ok"] == r["ok_paper"] for r in res)
        print(f"{d.name}: n={len(res)} ours={sum(r['ok'] for r in res)} paper={sum(r['ok_paper'] for r in res)} agree={agree}")


if __name__ == "__main__":
    main()
