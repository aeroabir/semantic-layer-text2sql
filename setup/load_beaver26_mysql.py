"""Load the BEAVER 2026 MySQL dumps (HF beaverbench/beaver-table, beaver_db.zip) into a local MySQL 8.x server.

`dw.sql` is loaded as database `dw26` (the scripts use that name for the 2026 data warehouse); nova and neutron keep
their names. Also creates the read-only user the agent connects with (SELECT/SHOW VIEW only).

Usage: python setup/load_beaver26_mysql.py benchmarks/beaver2026/db/beaver_db [--mysql path/to/mysql] [--port 3307]
Admin credentials: BEAVER_MYSQL_USER (default root) / BEAVER_MYSQL_PASSWORD (default empty).
Read-only user:    BEAVER_MYSQL_RO_USER (default ro) / BEAVER_MYSQL_RO_PASSWORD (default ro).
The server should run with lower_case_table_names=1 (see setup/mysql.ini).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import os
import re
import shutil
import subprocess
from pathlib import Path

DUMPS = {"dw.sql": "dw26", "nova.sql": "nova", "neutron.sql": "neutron"}


def client(a) -> list[str]:
    cmd = [a.mysql, "-h", a.host, "--port", str(a.port), "-u", os.environ.get("BEAVER_MYSQL_USER", "root")]
    pw = os.environ.get("BEAVER_MYSQL_PASSWORD", "")
    return cmd + ([f"-p{pw}"] if pw else [])


def load(a, path: Path, db: str) -> str:
    proc = subprocess.Popen(client(a), stdin=subprocess.PIPE)
    src = path.stem
    head = re.compile(rf"^(CREATE DATABASE|USE)\s+`?{re.escape(src)}`?\s*;", re.I)
    with open(path, "rb") as fh:
        proc.stdin.write(f"DROP DATABASE IF EXISTS {db};\n".encode())
        for i, line in enumerate(fh):
            if i < 50 and db != src:
                text = line.decode("utf-8", "replace")
                if head.match(text):
                    line = head.sub(lambda m: f"{m.group(1)} {db};", text).encode()
            proc.stdin.write(line)
    proc.stdin.close()
    if proc.wait():
        raise RuntimeError(f"mysql import of {path.name} failed")
    return db


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dump_dir")
    ap.add_argument("--mysql", default=shutil.which("mysql") or "mysql")
    ap.add_argument("--host", default=os.environ.get("BEAVER_MYSQL_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("BEAVER_MYSQL_PORT", 3307)))
    a = ap.parse_args()
    d = Path(a.dump_dir)
    with cf.ThreadPoolExecutor(len(DUMPS)) as ex:
        for db in ex.map(lambda kv: load(a, d / kv[0], kv[1]), DUMPS.items()):
            print(f"loaded {db}")
    ro, pw = os.environ.get("BEAVER_MYSQL_RO_USER", "ro"), os.environ.get("BEAVER_MYSQL_RO_PASSWORD", "ro")
    subprocess.run(client(a) + ["-e", f"CREATE USER IF NOT EXISTS '{ro}'@'%' IDENTIFIED BY '{pw}'; "
                                      f"GRANT SELECT, SHOW VIEW ON *.* TO '{ro}'@'%';"], check=True)
    print(f"read-only user '{ro}' ready")


if __name__ == "__main__":
    main()
