"""
Cleaning and validation rules (the "T" in ETL).

WHY this is its own file:
    Keeping the rules as small, separate functions (with no file reading or
    database code inside them) means we can unit test each rule on a tiny
    hand made DataFrame. pipeline.py just calls these in order.

The golden rule used everywhere here:
    A row is either CLEANED (fixed safely), or REJECTED with a reason.
    Nothing is silently dropped. That way every raw row can be accounted for.
"""

import json
from datetime import datetime

import pandas as pd

# The order matters: the first format that fits wins.
# DECISION: slash dates like 03/04/2025 are read as MONTH/DAY/YEAR because our
# (pretend) source system is a North American storefront. If a source used
# day/month, we would need to know that up front; it cannot be guessed safely.
KNOWN_DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%d %b %Y", "%Y/%m/%d"]

VALID_PAYMENT_STATUSES = {"paid", "pending", "failed"}


# ---------------------------------------------------------------------------
# Small reusable helpers
# ---------------------------------------------------------------------------

def parse_date(value):
    """Turn a date written in any known format into 'YYYY-MM-DD'.

    Returns None if the value is blank or doesn't match a known format, so the
    caller can decide to reject the row instead of guessing.
    """
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    for fmt in KNOWN_DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue  # try the next format
    return None


def normalize_status(value):
    """' PAID ' / 'Paid' / 'paid' all mean the same thing, so store 'paid'."""
    if value is None or pd.isna(value):
        return None
    return str(value).strip().lower()


def to_int_id(series: pd.Series) -> pd.Series:
    """Convert an ID column like '394.0' or '' into a whole number or <NA>.

    pandas reads a number column that has blanks as decimals (394.0), so we
    convert back. 'Int64' (capital I) is pandas' integer type that allows blanks.
    """
    return pd.to_numeric(series, errors="coerce").astype("Int64")


def make_rejected(rows: pd.DataFrame, table: str, reason: str) -> pd.DataFrame:
    """Package bad rows for the rejected_rows file: which table, why, and the
    original row as JSON (so someone can investigate or fix it at the source)."""
    clean_rows = rows.astype(object).where(rows.notna(), None)
    return pd.DataFrame({
        "source_table": table,
        "reason": reason,
        "raw_record": [json.dumps(r, default=str) for r in clean_rows.to_dict("records")],
    })


def split_rows(df: pd.DataFrame, bad_mask: pd.Series, table: str, reason: str):
    """Split df into (good rows, rejected rows) using a True/False mask."""
    bad_mask = bad_mask.fillna(True)  # if a rule can't be evaluated, treat it as failed
    return df[~bad_mask].copy(), make_rejected(df[bad_mask], table, reason)


def remove_duplicates(df: pd.DataFrame, key: str, table: str):
    """Keep the first row for each primary key; reject the extra copies.

    WHY reject instead of just dropping: it keeps the row count reconciliation
    honest (raw rows = loaded rows + rejected rows).
    """
    dup_mask = df.duplicated(subset=[key], keep="first")
    return split_rows(df, dup_mask, table, f"duplicate {key}")


# ---------------------------------------------------------------------------
# Table specific cleaning
# Each function returns (clean_df, rejected_df).
# ---------------------------------------------------------------------------

def clean_customers(raw: pd.DataFrame):
    rejected = []
    df = raw.copy()
    df["customer_id"] = to_int_id(df["customer_id"])

    df, rej = split_rows(df, df["customer_id"].isna(), "customers", "missing customer_id")
    rejected.append(rej)
    df, rej = remove_duplicates(df, "customer_id", "customers")
    rejected.append(rej)

    # Emails: trim spaces and lowercase so 'A@X.COM ' and 'a@x.com' match.
    # A missing email is allowed (kept as NULL): the customer still placed real
    # orders, and rejecting them would also wipe out their order history.
    df["email"] = df["email"].str.strip().str.lower()
    df["email"] = df["email"].mask(df["email"] == "")  # empty text counts as missing

    # Missing province becomes 'Unknown' so GROUP BY reports still show them.
    df["province"] = df["province"].fillna("Unknown")
    df["signup_date"] = df["signup_date"].apply(parse_date)
    return df, pd.concat(rejected, ignore_index=True)


def clean_products(raw: pd.DataFrame):
    rejected = []
    df = raw.copy()
    df["product_id"] = to_int_id(df["product_id"])
    df["price"] = pd.to_numeric(df["price"], errors="coerce")

    df, rej = remove_duplicates(df, "product_id", "products")
    rejected.append(rej)
    df, rej = split_rows(df, df["product_name"].isna(), "products", "missing product_name")
    rejected.append(rej)
    # A negative price is impossible. A MISSING price is allowed (NULL): it means
    # "not set in the catalog", and each order line stores its own price anyway.
    df, rej = split_rows(df, df["price"] < 0, "products", "negative price")
    rejected.append(rej)
    return df, pd.concat(rejected, ignore_index=True)


def clean_orders(raw: pd.DataFrame, valid_customer_ids):
    rejected = []
    df = raw.copy()
    df["order_id"] = to_int_id(df["order_id"])
    df["customer_id"] = to_int_id(df["customer_id"])
    df["payment_status"] = df["payment_status"].apply(normalize_status)

    df, rej = remove_duplicates(df, "order_id", "orders")
    rejected.append(rej)
    df, rej = split_rows(df, df["customer_id"].isna(), "orders", "missing customer_id")
    rejected.append(rej)
    # Orphan check: an order must belong to a customer we actually loaded,
    # otherwise the database foreign key would (correctly) refuse it.
    df, rej = split_rows(df, ~df["customer_id"].isin(valid_customer_ids),
                         "orders", "customer_id not found in customers")
    rejected.append(rej)

    # Keep the original text so the rejected file shows what was wrong.
    parsed = df["order_date"].apply(parse_date)
    df, rej = split_rows(df, parsed.isna(), "orders", "missing or unreadable order_date")
    rejected.append(rej)
    df["order_date"] = parsed[parsed.notna()]

    df, rej = split_rows(df, ~df["payment_status"].isin(VALID_PAYMENT_STATUSES),
                         "orders", "invalid payment_status")
    rejected.append(rej)
    return df, pd.concat(rejected, ignore_index=True)


def clean_order_items(raw: pd.DataFrame, valid_order_ids, products: pd.DataFrame):
    rejected = []
    df = raw.copy()
    for col in ["order_item_id", "order_id", "product_id", "quantity"]:
        df[col] = to_int_id(df[col])
    df["unit_price"] = pd.to_numeric(df["unit_price"], errors="coerce")
    df["is_refunded"] = to_int_id(df["is_refunded"]).fillna(0)

    df, rej = remove_duplicates(df, "order_item_id", "order_items")
    rejected.append(rej)
    df, rej = split_rows(df, ~df["product_id"].isin(products["product_id"]),
                         "order_items", "product_id not found in products")
    rejected.append(rej)
    # Line items whose order was rejected earlier must go too (no orphans).
    df, rej = split_rows(df, ~df["order_id"].isin(valid_order_ids),
                         "order_items", "order_id not found in clean orders")
    rejected.append(rej)
    df, rej = split_rows(df, df["quantity"] <= 0, "order_items", "quantity must be positive")
    rejected.append(rej)

    # Missing unit_price is FIXABLE: fall back to the catalog price.
    # (Assumption, stated in the README: the catalog price is a fair stand in.)
    catalog_price = df["product_id"].map(products.set_index("product_id")["price"])
    df["unit_price"] = df["unit_price"].fillna(catalog_price)
    df, rej = split_rows(df, df["unit_price"].isna(), "order_items",
                         "missing unit_price and no catalog price")
    rejected.append(rej)
    df, rej = split_rows(df, df["unit_price"] < 0, "order_items", "negative unit_price")
    rejected.append(rej)
    return df, pd.concat(rejected, ignore_index=True)


def drop_orders_without_items(orders: pd.DataFrame, items: pd.DataFrame):
    """An order with zero valid line items has no meaning (total of $0 from
    nothing), so reject it rather than load an empty shell."""
    empty_mask = ~orders["order_id"].isin(items["order_id"])
    return split_rows(orders, empty_mask, "orders", "no valid line items")
