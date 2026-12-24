"""Faithful port of SNAILS' automatic result-set scorer (src/semantic_compare.py::compare_gold_to_generated,
Apache-2.0, Kyle Luoma), executing against our SQLite copies instead of pyodbc/pd.read_sql.

Quirks kept on purpose (they define the paper's `result_set_match`):
- row counts must be equal;
- both results are sorted by the single most-distinct column that matches between them, then compared
  positionally as strings, so ties in that column can cause false negatives;
- a generated column counts once if it matches any gold column; the count must equal the number of gold columns;
- empty/empty with the same column count matches (the batch tool marked these UNDETERMINED for manual review).
"""
from __future__ import annotations

import re
import sqlite3
import threading
import time
from pathlib import Path

import pandas as pd

SQL_SECS = 30
_local = threading.local()


def _conn(path: Path) -> sqlite3.Connection:
    cache = _local.__dict__.setdefault("c", {})
    if path not in cache:
        cache[path] = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    return cache[path]


def do_query(db: Path, sql: str) -> pd.DataFrame:
    s = sql.strip().rstrip(";").strip()
    if not re.match(r"(?is)^\s*(with|select)\b", s) or ";" in s:
        raise ValueError("only a single SELECT/WITH statement is allowed")
    c = _conn(db)
    deadline = time.time() + SQL_SECS
    c.set_progress_handler(lambda: 1 if time.time() > deadline else 0, 20000)
    try:
        cur = c.execute(s)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(200000)
    finally:
        c.set_progress_handler(None, 0)
    # pd.read_sql builds frames the same way (object/int/float inference per column)
    return pd.DataFrame.from_records(rows, columns=cols)


def paper_match(db: Path, gold: str, generated: str | None) -> tuple[bool, str]:
    if not generated:
        return False, "no sql"
    try:
        gold_results = do_query(db, gold)
    except Exception as e:  # noqa: BLE001
        return False, f"gold query failed with error: {e}"
    try:
        generated_results = do_query(db, generated)
    except Exception as e:  # noqa: BLE001
        return False, f"predicted query failed with error: {str(e)[:150]}"

    if generated_results.shape[0] != gold_results.shape[0]:
        return False, "asymmetrical tuple result size"
    if generated_results.shape[1] == 0 or gold_results.shape[1] == 0:
        return False, "no columns"
    # duplicate column names break positional/name access the same way they would in pandas upstream; dedupe names
    generated_results.columns = [f"{c}__{i}" for i, c in enumerate(generated_results.columns)]
    gold_results.columns = [f"{c}__{i}" for i, c in enumerate(gold_results.columns)]

    generated_sort_by_col = generated_results.columns[0]
    gold_sort_by_col = gold_results.columns[0]
    max_values = 0
    try:
        for gcn in generated_results.columns:
            for dcn in gold_results.columns:
                a = generated_results[gcn].copy().astype(str).sort_values(ignore_index=True)
                b = gold_results[dcn].copy().astype(str).sort_values(ignore_index=True)
                if a.equals(b):
                    nv = generated_results[gcn].value_counts().shape[0]
                    if nv > max_values:
                        max_values, generated_sort_by_col, gold_sort_by_col = nv, gcn, dcn
    except TypeError:
        return False, "type error in column comparison"

    generated_results[generated_sort_by_col] = generated_results[generated_sort_by_col].astype(str)
    gold_results[gold_sort_by_col] = gold_results[gold_sort_by_col].astype(str)
    try:
        generated_results = generated_results.sort_values(by=[generated_sort_by_col])
        gold_results = gold_results.sort_values(by=[gold_sort_by_col])
    except Exception:  # noqa: BLE001
        pass

    G = [[str(x) for x in generated_results.iloc[:, j].tolist()] for j in range(generated_results.shape[1])]
    D = [[str(x) for x in gold_results.iloc[:, j].tolist()] for j in range(gold_results.shape[1])]
    col_matches = sum(1 for g in G if any(g == d for d in D))
    if col_matches != gold_results.shape[1]:
        return False, "full tuple compare failed"
    return True, "full tuple compare succeeded"
