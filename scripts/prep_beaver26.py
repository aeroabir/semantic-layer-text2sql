"""Prepare BEAVER (2026, gated HF) data exactly like the official data/download_hf.py, from the local parquet snapshot.

Writes benchmarks/beaver2026/<split>/{dev.json, dev_sampled.json, dev_tables.json}; sampling = random.seed(77);
random.sample(queries, 100) per split (the leaderboard protocol).
"""
from __future__ import annotations

import json
import random
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "benchmarks" / "beaver2026"
JQ = ["tables", "join_keys", "domain_knowledge", "sub_questions", "sub_sqls"]
JT = ["column_names", "column_types", "example_rows", "example_columns"]


def parse(v, default):
    if isinstance(v, str):
        try:
            return json.loads(v)
        except Exception:  # noqa: BLE001
            return default
    return v if v is not None else default


def main():
    for split in ["dw", "nova", "neutron", "dw_real"]:
        q = pd.read_parquet(D / "beaver-query" / "data" / f"{split}-00000-of-00001.parquet")
        rows = []
        for e in q.to_dict("records"):
            r = {k: e.get(k) for k in ["id", "question", "db", "sql"]}
            for k in JQ:
                r[k] = parse(e.get(k), [])
            r["column_mapping"] = parse(e.get("column_mapping"), {})
            for k in ["category", "detailed_category", "contains_domain_knowledge"]:
                v = e.get(k)
                r[k] = bool(v) if k == "contains_domain_knowledge" and v is not None else v
            rows.append(r)
        out = D / split
        out.mkdir(exist_ok=True)
        (out / "dev.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
        src = "dw" if split == "dw_real" else split
        t = pd.read_parquet(D / "beaver-table" / "data" / f"{src}-00000-of-00001.parquet")
        tabs = {e["table_name"]: {"db": e["db"], "table_name": e["table_name"], **{k: parse(e.get(k), []) for k in JT}}
                for e in t.to_dict("records")}
        (out / "dev_tables.json").write_text(json.dumps(tabs, indent=1, ensure_ascii=False), encoding="utf-8")
        random.seed(77)
        s = random.sample(rows, min(100, len(rows)))
        (out / "dev_sampled.json").write_text(json.dumps(s, indent=1, ensure_ascii=False), encoding="utf-8")
        cats = pd.Series([x["category"] for x in s]).value_counts().to_dict()
        print(f"{split}: {len(rows)} queries, {len(tabs)} tables, db={rows[0]['db']}, sampled {len(s)} {cats}")


if __name__ == "__main__":
    main()
