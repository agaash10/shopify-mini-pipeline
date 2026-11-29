"""
Unit tests for the cleaning rules.

WHY test with tiny hand made tables instead of the real CSVs?
    A 3 row DataFrame makes the expected answer obvious, so if a test fails you
    know exactly which rule broke. Run with:  pytest
"""

import pandas as pd

from cleaning import clean_order_items, clean_orders, parse_date, remove_duplicates


def test_parse_date_handles_every_known_format():
    # The same day written four different ways must become one standard value.
    for raw in ["2025-03-04", "03/04/2025", "04 Mar 2025", "2025/03/04"]:
        assert parse_date(raw) == "2025-03-04"


def test_parse_date_returns_none_for_garbage_and_blanks():
    # We never guess: unreadable values come back as None so the row is rejected.
    assert parse_date("not a date") is None
    assert parse_date(None) is None
    assert parse_date("") is None


def test_remove_duplicates_keeps_first_and_rejects_the_rest():
    df = pd.DataFrame({"order_id": [1, 1, 2], "note": ["first", "copy", "other"]})
    kept, rejected = remove_duplicates(df, "order_id", "orders")
    assert kept["order_id"].tolist() == [1, 2]
    assert kept["note"].tolist() == ["first", "other"]
    assert len(rejected) == 1
    assert rejected.iloc[0]["reason"] == "duplicate order_id"


def test_orders_with_unknown_customer_or_bad_date_are_rejected_with_reasons():
    raw = pd.DataFrame({
        "order_id": ["1", "2", "3"],
        "customer_id": ["10", "999", "10"],          # 999 does not exist
        "order_date": ["2025-01-05", "2025-01-06", "nope"],
        "payment_status": [" Paid ", "paid", "paid"],
    })
    clean, rejected = clean_orders(raw, valid_customer_ids=pd.Series([10]))

    assert clean["order_id"].tolist() == [1]
    assert clean.iloc[0]["payment_status"] == "paid"      # ' Paid ' was normalized
    assert set(rejected["reason"]) == {
        "customer_id not found in customers",
        "missing or unreadable order_date",
    }


def test_order_items_reject_bad_quantity_and_fill_missing_price():
    products = pd.DataFrame({"product_id": pd.array([1], dtype="Int64"), "price": [9.99]})
    raw = pd.DataFrame({
        "order_item_id": ["1", "2", "3"],
        "order_id": ["100", "100", "100"],
        "product_id": ["1", "1", "1"],
        "quantity": ["2", "-1", "0"],
        "unit_price": [None, "9.99", "9.99"],          # row 1 price is missing
        "is_refunded": ["0", "0", "0"],
    })
    clean, rejected = clean_order_items(raw, valid_order_ids=pd.Series([100]), products=products)

    assert clean["order_item_id"].tolist() == [1]
    assert clean.iloc[0]["unit_price"] == 9.99           # filled from the catalog
    assert (rejected["reason"] == "quantity must be positive").sum() == 2
