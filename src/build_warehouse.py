"""Build the DuckDB warehouse from the processed files, then run every data test.

  sql/01_staging.sql   typed inputs
  sql/02_core.sql      star schema: dim_date, dim_band, hourly facts
  sql/03_marts.sql     daily tables, point-in-time forecast features
  sql/tests/*.sql      each returns offending rows; any row fails the build

Output: data/warehouse.duckdb  (git-ignored, rebuilt in about a second)
Usage : .venv/bin/python src/build_warehouse.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "warehouse.duckdb"


def run_models(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("SET TimeZone = 'UTC'")
    for path in sorted((ROOT / "sql").glob("[0-9]*.sql")):
        con.execute(path.read_text())


def run_tests(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    """Return {test name: number of offending rows}."""
    return {p.stem: len(con.execute(p.read_text()).fetchall())
            for p in sorted((ROOT / "sql" / "tests").glob("*.sql"))}


def main() -> None:
    os.chdir(ROOT)                      # SQL files use paths relative to the project root
    DB.unlink(missing_ok=True)
    with duckdb.connect(str(DB)) as con:
        run_models(con)
        for schema, table, n in con.execute(
                "SELECT schema_name, table_name, estimated_size FROM duckdb_tables() ORDER BY 1, 2").fetchall():
            print(f"  {schema + '.' + table:<28} {n:>8,} rows")
        failures = 0
        for name, bad in run_tests(con).items():
            failures += bad > 0
            print(f"  {'PASS' if bad == 0 else 'FAIL'}  {name}" + (f"  ({bad} rows)" if bad else ""))
    if failures:
        sys.exit(f"{failures} data test(s) failed")
    print(f"Warehouse ready: {DB.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
