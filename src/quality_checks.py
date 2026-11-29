"""
Step 3: Data quality checks that run AFTER the load.

WHY check again if we already cleaned?
    Cleaning code can have bugs, and schemas can change. These checks look at
    what actually landed in the database and give a clear PASS/FAIL report.
    If anything fails, the script exits with code 1, which is how a scheduler
    (or GitHub Actions) would know to stop and alert someone.

Run:
    python src/quality_checks.py
"""

import sqlite3
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "shop.db"
RAW_DIR = ROOT / "data" / "raw"
REJECTED_PATH = ROOT / "data" / "rejected" / "rejected_rows.csv"

# Each SQL check counts "bad" rows. Zero bad rows means PASS.
# Written as (name, sql) pairs so adding a new check is one line.
ZERO_ROW_CHECKS = [
    ("No orphan orders (customer must exist)",
     """SELECT COUNT(*) FROM orders o
        LEFT JOIN customers c ON o.customer_id = c.customer_id
        WHERE c.customer_id IS NULL"""),
    ("No orphan order_items (order must exist)",
     """SELECT COUNT(*) FROM order_items i
        LEFT JOIN orders o ON i.order_id = o.order_id
        WHERE o.order_id IS NULL"""),
    ("No orphan order_items (product must exist)",
     """SELECT COUNT(*) FROM order_items i
        LEFT JOIN products p ON i.product_id = p.product_id
        WHERE p.product_id IS NULL"""),
    ("No zero or negative quantities",
     "SELECT COUNT(*) FROM order_items WHERE quantity <= 0"),
    ("No negative order totals",
     """SELECT COUNT(*) FROM (
            SELECT order_id, SUM(quantity * unit_price) AS total
            FROM order_items GROUP BY order_id
        ) WHERE total < 0"""),
    ("Every order has at least one line item",
     """SELECT COUNT(*) FROM orders
        WHERE order_id NOT IN (SELECT order_id FROM order_items)"""),
    ("No missing order dates",
     "SELECT COUNT(*) FROM orders WHERE order_date IS NULL"),
    ("All order dates are in 2025 (expected range)",
     "SELECT COUNT(*) FROM orders WHERE order_date NOT BETWEEN '2025-01-01' AND '2025-12-31'"),
    ("No duplicate customer emails",
     """SELECT COUNT(*) FROM (
            SELECT email FROM customers WHERE email IS NOT NULL
            GROUP BY email HAVING COUNT(*) > 1
        )"""),
]

# Business expectations: the generator made exactly this many real records,
# so the loaded table should never contain MORE than that.
MAX_EXPECTED_ROWS = {"customers": 500, "products": 50, "orders": 5000}


def run_checks(conn) -> list:
    results = []  # list of (check name, passed?, detail text)

    for name, sql in ZERO_ROW_CHECKS:
        bad = conn.execute(sql).fetchone()[0]
        results.append((name, bad == 0, f"{bad} bad rows"))

    # Reconciliation: every raw row must be either loaded or rejected.
    # This proves nothing was silently lost between the CSVs and the database.
    rejected = pd.read_csv(REJECTED_PATH)
    for table in ["customers", "products", "orders", "order_items"]:
        raw_count = len(pd.read_csv(RAW_DIR / f"{table}.csv"))
        loaded = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        rej = int((rejected["source_table"] == table).sum())
        results.append((f"Raw rows = loaded + rejected ({table})",
                        raw_count == loaded + rej,
                        f"{raw_count} = {loaded} + {rej}"))

    for table, max_rows in MAX_EXPECTED_ROWS.items():
        loaded = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        # Also require "most" data survived: losing >10% would signal a bug.
        ok = int(max_rows * 0.9) <= loaded <= max_rows
        results.append((f"Row count in expected range ({table})",
                        ok, f"{loaded} rows (expected {int(max_rows * 0.9)} to {max_rows})"))
    return results


def main() -> int:
    if not DB_PATH.exists():
        print("Database not found. Run `python src/pipeline.py` first.")
        return 1

    conn = sqlite3.connect(DB_PATH)
    try:
        results = run_checks(conn)
    finally:
        conn.close()

    print("\nDATA QUALITY REPORT")
    print("=" * 78)
    for name, passed, detail in results:
        print(f"[{'PASS' if passed else 'FAIL'}] {name:<58} {detail}")
    failed = sum(1 for _, passed, _ in results if not passed)
    print("=" * 78)
    print(f"{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
