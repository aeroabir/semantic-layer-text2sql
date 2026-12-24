"""Mine a train-only knowledge graph for BEAVER 2026 (no official train split exists, so train = dev minus the
official leaderboard sample `dev_sampled.json` of that split; dw_real is mined from the dw train).

Components (all aggregated over train questions only):
  joins    -- join-key pairs actually used by train queries, with usage counts       (JOIN_USED edges)
  aliases  -- question phrases mapped to columns by the annotators (column_mapping)  (ALIAS_OF edges)
  rules    -- domain rules: business phrase -> SQL predicate (domain_knowledge)       (RULE nodes)
  values   -- literal values used in predicates per column (from train gold SQL)      (VALUE nodes)
  patterns -- solved train questions + SQL, retrieved by BM25 at inference            (PATTERN nodes)

Variants: random = all of train; strict = train minus items whose table set equals that of any test item
(template-disjoint check against leakage from template-synthesized questions).
Output: out/beaver26_trainkg/<split>_<variant>.json
"""
import collections
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "benchmarks" / "beaver2026"
OUT = ROOT / "out" / "beaver26_trainkg"
RULE = re.compile(r'^"(.*)" is predicated by "(.*)"$', re.S)
PRED_COL = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|<>|!=|>=|<=|>|<|\bIN\b|\bLIKE\b)\s*"
                      r"('(?:[^']|'')*'|-?\d+(?:\.\d+)?)", re.I)


def load(sp, name):
    return json.load(open(D / sp / name, encoding="utf-8"))


def tset(it):
    return frozenset(t.lower() for t in it["tables"])


def alias_map(sql):
    """FROM/JOIN aliases -> table (lowercase)"""
    m = {}
    for t, a in re.findall(r"\b(?:FROM|JOIN)\s+`?([A-Za-z_][A-Za-z0-9_]*)`?(?:\s+(?:AS\s+)?([A-Za-z_][A-Za-z0-9_]*))?", sql, re.I):
        m[t.lower()] = t.lower()
        if a and a.upper() not in {"ON", "WHERE", "JOIN", "LEFT", "RIGHT", "INNER", "GROUP", "ORDER", "LIMIT", "USING", "CROSS"}:
            m[a.lower()] = t.lower()
    return m


def mine(train, tables):
    cols_of = {t.lower(): {c.lower() for c in v["column_names"]} for t, v in tables.items()}
    tables = set(cols_of)
    joins, aliases, rules, values = collections.Counter(), collections.defaultdict(collections.Counter), \
        collections.Counter(), collections.defaultdict(collections.Counter)
    for it in train:
        for a, b in it["join_keys"] or []:
            a, b = sorted([a.lower(), b.lower()])
            joins[(a, b)] += 1
        cm = it["column_mapping"] or {}
        for phrase, cols in cm.items():
            for c in cols:
                aliases[c.lower()][phrase.lower().strip()] += 1
        for r in it["domain_knowledge"] or []:
            m = RULE.match(r.strip())
            if not m:
                continue
            phrase, pred = m.group(1).strip(), m.group(2).strip()
            cols = [c.lower() for c in cm.get(phrase, []) if "." in c]
            tbl = next((c.split(".")[0] for c in cols if c.split(".")[1] in pred.lower()), None)
            if tbl is None:  # resolve via schema: a table of this query that has the predicate's column
                pc = re.search(r"TABLE\.([A-Za-z0-9_]+)", pred)
                cand = [t for t in sorted(tset(it)) if pc and pc.group(1).lower() in cols_of.get(t, ())]
                tbl = cand[0] if cand else "TABLE"
            pred = re.sub(r"\bTABLE\.", f"{tbl.upper()}.", pred)
            rules[(phrase.lower(), pred)] += 1
        am = alias_map(it["sql"])
        for t, c, v in PRED_COL.findall(it["sql"]):
            t = am.get(t.lower(), t.lower())
            if t in tables:
                values[f"{t}.{c.lower()}"][v] += 1
    pats = [{"id": it["id"], "q": it["question"], "sql": it["sql"], "tables": sorted(tset(it))} for it in train]
    return {
        "n_train": len(train),
        "joins": [[a, b, n] for (a, b), n in joins.most_common()],
        "aliases": {c: [p for p, _ in ps.most_common(8)] for c, ps in aliases.items()},
        "rules": [[p, pred, n] for (p, pred), n in rules.most_common()],
        "values": {c: [v for v, _ in vs.most_common(10)] for c, vs in values.items()},
        "patterns": pats,
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    train_of = {}
    for sp in ["dw", "nova", "neutron"]:
        test_ids = {x["id"] for x in load(sp, "dev_sampled.json")}
        train_of[sp] = [x for x in load(sp, "dev.json") if x["id"] not in test_ids]
    for sp in ["dw", "nova", "neutron", "dw_real"]:
        tables = load(sp, "dev_tables.json")
        train = train_of["dw" if sp == "dw_real" else sp]
        test = load(sp, "dev_sampled.json")
        assert not ({x["id"] for x in train} & {x["id"] for x in test})
        test_sets = {tset(x) for x in test}
        strict = [x for x in train if tset(x) not in test_sets]
        for var, tr in [("random", train), ("strict", strict)]:
            kg = mine(tr, tables)
            (OUT / f"{sp}_{var}.json").write_text(json.dumps(kg), encoding="utf-8")
            print(f"{sp:8} {var:6} train={kg['n_train']:5} joins={len(kg['joins']):4} aliased_cols={len(kg['aliases']):4} "
                  f"rules={len(kg['rules']):5} valued_cols={len(kg['values']):4}")


if __name__ == "__main__":
    main()
