"""Launch N repeated runs of one agent configuration, each followed by crash retries.

Usage: .venv\\Scripts\\python.exe scripts\\repeat_runs.py --n 3 --tag sbod -- scripts\\agent_snails.py --model gpt-6-sol --dbs SBODemoUS
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def run(cmd, log):
    log.write(f"\n$ {' '.join(cmd)}\n")
    log.flush()
    p = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace")
    first = None
    for line in p.stdout:
        log.write(line)
        log.flush()
        if first is None and "->" in line:
            first = line
    return p.wait(), first


def n_crashed(run_dir):
    import json
    f = run_dir / "results.jsonl"
    return sum(json.loads(x)["why"].startswith("crash") for x in open(f, encoding="utf-8")) if f.exists() else -1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = [c for c in a.cmd if c != "--"]
    (ROOT / "out" / "logs").mkdir(parents=True, exist_ok=True)
    with open(ROOT / "out" / "logs" / f"repeat-{a.tag}.log", "a", encoding="utf-8") as log:
        for k in range(a.n):
            rc, first = run([PY, *cmd], log)
            m = re.search(r"->\s*(\S+)", first or "")
            if not m:
                log.write(f"[repeat] run {k + 1}: could not parse run dir (rc={rc})\n")
                continue
            run_dir = Path(m.group(1))
            for _ in range(a.retries):
                c = n_crashed(run_dir)
                if c <= 0:
                    break
                log.write(f"[repeat] {run_dir.name}: {c} crashed -> retry\n")
                run([PY, cmd[0], "--retry", str(run_dir)] + (["--v26"] if "--v26" in cmd else []), log)
            log.write(f"[repeat] DONE {k + 1}/{a.n} {run_dir.name} crashed={n_crashed(run_dir)}\n")
            log.flush()


if __name__ == "__main__":
    main()
