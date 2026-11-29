"""
Step 2: The ETL pipeline. Extract raw CSVs, Transform (clean + validate),
Load into SQLite.

Run:
    python src/pipeline.py

Outputs:
    data/clean/*.csv               cleaned tables (easy to inspect in Excel)
    data/rejected/rejected_rows.csv  every rejected row with a reason
    data/shop.db                   the SQLite database with a real schema
"""

import sqlite3
from pathlib import Path

import pandas as pd

import cleaning

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
CLEAN_DIR = ROOT / "data" / "clean"
REJECTED_DIR = ROOT / "data" / "rejected"
DB_PATH = ROOT / "data" / "shop.db"
SCHEMA_PATH = ROOT / "sql" / "schema.sql"

# Parents must be loaded before children, or the foreign keys would fail.
LOAD_ORDER = ["customers", "products", "orders", "order_items"]


# ---------------------------------------------------------------------------
# EXTRACT
# ---------------------------------------------------------------------------
def extract() -> dict:
    """Read every raw CSV. dtype=str on purpose: we want the RAW text (e.g.
    '03/04/2025', ' PAID ') and let the cleaning rules decide what it means,
    instead of pandas guessing types for us."""
    raw = {}
    for name in LOAD_ORDER:
        raw[name] = pd.read_csv(RAW_DIR / f"{name}.csv", dtype=str)
        print(f"  extracted {len(raw[name]):>6,} rows from {name}.csv")
    return raw


# ---------------------------------------------------------------------------
# TRANSFORM
# ---------------------------------------------------------------------------
def transform(raw: dict):
    """Clean tables in dependency order: each child is checked against the
    already cleaned parent, so no orphan rows can reach the database."""
    customers, rej_c = cleaning.clean_customers(raw["customers"])
    products, rej_p = cleaning.clean_products(raw["products"])
    orders, rej_o = cleaning.clean_orders(raw["orders"], customers["customer_id"])
    items, rej_i = cleaning.clean_order_items(raw["order_items"], orders["order_id"], products)
    orders, rej_empty = cleaning.drop_orders_without_items(orders, items)

    clean = {"customers": customers, "products": products,
             "orders": orders, "order_items": items}
    rejected = pd.concat([rej_c, rej_p, rej_o, rej_i, rej_empty], ignore_index=True)
    return clean, rejected


# ---------------------------------------------------------------------------
# LOAD
# ---------------------------------------------------------------------------
def load(clean: dict, rejected: pd.DataFrame):
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    REJECTED_DIR.mkdir(parents=True, exist_ok=True)

    for name, df in clean.items():
        df.to_csv(CLEAN_DIR / f"{name}.csv", index=False)
    rejected.to_csv(REJECTED_DIR / "rejected_rows.csv", index=False)

    conn = sqlite3.connect(DB_PATH)
    try:
        # SQLite ignores foreign keys unless you switch them on per connection.
        conn.execute("PRAGMA foreign_keys = ON;")
        # Rebuild from scratch each run so the pipeline is repeatable
        # ("idempotent"): running it twice gives the same result, not doubles.
        conn.executescript(SCHEMA_PATH.read_text())
        for name in LOAD_ORDER:
            # if_exists="append" inserts into OUR table (with its keys and
            # checks) instead of letting pandas create a loose one.
            clean[name].to_sql(name, conn, if_exists="append", index=False)
            print(f"  loaded    {len(clean[name]):>6,} rows into {name}")
        conn.commit()
    finally:
        conn.close()


def main():
    print("EXTRACT")
    raw = extract()
    print("TRANSFORM")
    clean, rejected = transform(raw)
    print(f"  rejected  {len(rejected):>6,} rows in total. Reasons:")
    summary = rejected.groupby(["source_table", "reason"]).size()
    for (table, reason), count in summary.items():
        print(f"     {table:<12} {reason:<40} {count:>5}")
    print("LOAD")
    load(clean, rejected)
    print(f"Done. Database at {DB_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
