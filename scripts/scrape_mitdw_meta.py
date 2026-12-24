"""Scrape MIT Data Warehouse public metadata (table + column descriptions) for BEAVER's `dw` tables.

Source: https://web.mit.edu/warehouse/metadata/tables/all_tables.html and fields/<table>.html
Output: benchmarks/mitdw_meta/mitdw_meta.json  {"tables": {T: desc}, "columns": {"T.C": desc}, "missing": [...]}
"""
from __future__ import annotations

import concurrent.futures as cf
import html
import json
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "benchmarks" / "mitdw_meta"
BASE = "https://web.mit.edu/warehouse/metadata/"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def cells(row):
    return [html.unescape(re.sub(r"<[^>]+>", " ", c)).split() for c in re.findall(r"(?is)<t[dh][^>]*>(.*?)</t[dh]>", row)]


def rows(page):
    for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", page):
        cs = [" ".join(c) for c in cells(tr)]
        if cs:
            yield cs


def main():
    tabs = json.loads((ROOT / "benchmarks" / "beaver" / "dev_tables.json").read_text(encoding="utf-8"))
    dw = sorted(v["table_name_original"] for v in tabs.values() if v["db_id"] == "dw")
    page = (OUT / "all_tables.html").read_text(encoding="utf-8") if (OUT / "all_tables.html").exists() else get(BASE + "tables/all_tables.html")
    tdesc = {}
    for cs in rows(page):
        if len(cs) >= 2 and re.fullmatch(r"[A-Z0-9_$#]+", cs[0]):
            tdesc[cs[0]] = cs[1]

    def fetch(t):
        try:
            p = get(BASE + f"fields/{t.lower()}.html")
        except Exception as e:  # noqa: BLE001
            return t, None, str(e)
        cols = {}
        for cs in rows(p):
            if len(cs) >= 2 and re.fullmatch(r"[A-Z0-9_$#]+", cs[0]):
                cols[cs[0]] = cs[1]
        return t, cols, None

    columns, missing = {}, []
    with cf.ThreadPoolExecutor(16) as ex:
        for t, cols, err in ex.map(fetch, dw):
            if not cols:
                missing.append(t)
                continue
            for c, d in cols.items():
                columns[f"{t}.{c}"] = d
    have_cols = {}
    for v in tabs.values():
        if v["db_id"] == "dw":
            t = v["table_name_original"]
            have_cols[t] = sum(f"{t}.{c}" in columns for c in v["column_names_original"]), len(v["column_names_original"])
    out = {"tables": {t: tdesc.get(t) for t in dw}, "columns": columns, "missing": missing}
    (OUT / "mitdw_meta.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    nt = sum(1 for t in dw if tdesc.get(t))
    hit = sum(a for a, _ in have_cols.values())
    tot = sum(b for _, b in have_cols.values())
    print(f"dw tables={len(dw)} with table desc={nt}  field pages missing={len(missing)}  column desc coverage={hit}/{tot}")
    print("missing:", missing[:30])


if __name__ == "__main__":
    main()
