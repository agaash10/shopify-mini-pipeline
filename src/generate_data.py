"""
Step 1: Generate realistic (but fake) e-commerce data and save it as raw CSVs.

WHY this exists:
    Real store data is private, so we create our own. We also add mess ON PURPOSE
    (duplicates, blanks, bad numbers, mixed date formats) because real source
    systems are never clean, and the whole point of the pipeline is to prove it
    can handle that safely.

Run:
    python src/generate_data.py
"""

import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from faker import Faker

# A fixed seed means every run produces the SAME data. That makes results
# reproducible: you, a reviewer, and the tests all see identical numbers.
SEED = 42
random.seed(SEED)
fake = Faker("en_CA")
Faker.seed(SEED)

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"

NUM_CUSTOMERS = 500
NUM_PRODUCTS = 50
NUM_ORDERS = 5000
START_DATE = date(2025, 1, 1)
END_DATE = date(2025, 12, 31)

# Several ways the "same" date can arrive from different source systems.
# The cleaning step must turn all of these into one standard format.
DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%d %b %Y", "%Y/%m/%d"]

CATEGORIES = {
    "Apparel": ["Hoodie", "T-Shirt", "Joggers", "Beanie", "Rain Jacket"],
    "Home": ["Candle", "Throw Blanket", "Ceramic Mug", "Planter", "Wall Print"],
    "Beauty": ["Face Serum", "Lip Balm", "Body Lotion", "Shampoo Bar", "Bath Salts"],
    "Accessories": ["Tote Bag", "Phone Case", "Sunglasses", "Water Bottle", "Wallet"],
    "Snacks": ["Maple Granola", "Dark Chocolate", "Trail Mix", "Hot Sauce", "Coffee Beans"],
}
ADJECTIVES = ["Classic", "Organic", "Everyday", "Premium", "Eco", "Signature",
              "Mini", "Deluxe", "Vintage", "Cozy"]


def random_date(start: date, end: date) -> date:
    return start + timedelta(days=random.randint(0, (end - start).days))


def messy_date(d: date) -> str:
    """Return a date as text in a randomly chosen format (simulates many sources)."""
    return d.strftime(random.choice(DATE_FORMATS))


def make_customers() -> pd.DataFrame:
    rows = []
    for i in range(1, NUM_CUSTOMERS + 1):
        first, last = fake.first_name(), fake.last_name()
        rows.append({
            "customer_id": i,
            "first_name": first,
            "last_name": last,
            "email": f"{first}.{last}{i}@example.com".lower(),
            "province": fake.province_abbr(),
            "signup_date": messy_date(random_date(date(2023, 1, 1), date(2024, 12, 31))),
        })
    df = pd.DataFrame(rows)

    # --- Deliberate mess ---
    # Some emails are missing, and some have stray spaces / capital letters.
    df.loc[df.sample(15, random_state=1).index, "email"] = None
    idx = df.sample(20, random_state=2).index
    df.loc[idx, "email"] = "  " + df.loc[idx, "email"].str.upper() + " "
    # Some provinces are missing.
    df.loc[df.sample(10, random_state=3).index, "province"] = None
    # Exact duplicate rows (e.g. the export ran twice).
    df = pd.concat([df, df.sample(12, random_state=4)], ignore_index=True)
    return df


def make_products() -> pd.DataFrame:
    rows = []
    names_used = set()
    pid = 1
    while pid <= NUM_PRODUCTS:
        category = random.choice(list(CATEGORIES))
        name = f"{random.choice(ADJECTIVES)} {random.choice(CATEGORIES[category])}"
        if name in names_used:
            continue
        names_used.add(name)
        rows.append({
            "product_id": pid,
            "product_name": name,
            "category": category,
            "price": round(random.uniform(5, 120), 2),
        })
        pid += 1
    true_catalog = pd.DataFrame(rows)
    df = true_catalog.copy()

    # --- Deliberate mess ---
    # Two real products are missing their catalog price (data entry gap).
    df.loc[df.sample(2, random_state=5).index, "price"] = None
    # Junk rows that real catalogs often contain: a test product with an
    # impossible price, and a product with no name. No orders use them.
    junk = pd.DataFrame([
        {"product_id": 51, "product_name": "TEST PRODUCT DO NOT USE",
         "category": "Apparel", "price": -15.00},
        {"product_id": 52, "product_name": None, "category": "Home", "price": 20.00},
    ])
    df = pd.concat([df, junk, df.sample(3, random_state=7)], ignore_index=True)  # + duplicates
    return df, true_catalog


def make_orders_and_items(true_catalog: pd.DataFrame):
    # Use the TRUE prices (before we broke them) so line items carry a
    # realistic price at the time of purchase.
    price_lookup = true_catalog.set_index("product_id")["price"]

    # Real stores have a mix of shoppers: some never buy, many buy once, and a
    # loyal group buys again and again. Picking customers uniformly would make
    # EVERYONE a repeat buyer, which would make the repeat rate query pointless.
    ids = list(range(1, NUM_CUSTOMERS + 1))
    random.shuffle(ids)
    one_timers, loyal = ids[40:260], ids[260:]   # ids[:40] never order
    loyal_weights = [random.paretovariate(1.5) for _ in loyal]  # a few big spenders
    customer_for_order = one_timers + random.choices(
        loyal, weights=loyal_weights, k=NUM_ORDERS - len(one_timers))
    random.shuffle(customer_for_order)

    orders, items = [], []
    item_id = 1
    for order_id in range(1, NUM_ORDERS + 1):
        order_date = random_date(START_DATE, END_DATE)
        status = random.choices(["paid", "pending", "failed"], weights=[88, 7, 5])[0]
        orders.append({
            "order_id": order_id,
            "customer_id": customer_for_order[order_id - 1],
            "order_date": messy_date(order_date),
            "payment_status": status,
        })
        for product_id in random.sample(range(1, NUM_PRODUCTS + 1), k=random.randint(1, 4)):
            items.append({
                "order_item_id": item_id,
                "order_id": order_id,
                "product_id": product_id,
                "quantity": random.choices([1, 2, 3, 4], weights=[60, 25, 10, 5])[0],
                "unit_price": price_lookup[product_id],
                # About 6% of paid line items get refunded.
                "is_refunded": 1 if status == "paid" and random.random() < 0.06 else 0,
            })
            item_id += 1

    orders = pd.DataFrame(orders)
    items = pd.DataFrame(items)

    # --- Deliberate mess in orders ---
    # Inconsistent text for the same status value.
    idx = orders.sample(150, random_state=8).index
    orders.loc[idx, "payment_status"] = orders.loc[idx, "payment_status"].map(
        lambda s: random.choice([s.upper(), f" {s} ", s.title()]))
    orders.loc[orders.sample(20, random_state=9).index, "customer_id"] = None      # missing customer
    orders.loc[orders.sample(8, random_state=10).index, "customer_id"] = 9999      # customer that doesn't exist
    orders.loc[orders.sample(10, random_state=11).index, "order_date"] = None      # missing date
    orders.loc[orders.sample(5, random_state=12).index, "order_date"] = "not a date"
    orders = pd.concat([orders, orders.sample(40, random_state=13)], ignore_index=True)

    # --- Deliberate mess in order items ---
    neg_idx = items.sample(25, random_state=14).index
    items.loc[neg_idx, "quantity"] = [-random.randint(1, 3) for _ in neg_idx]
    items.loc[items.sample(10, random_state=15).index, "quantity"] = 0
    items.loc[items.sample(30, random_state=16).index, "unit_price"] = None   # fixable from catalog
    items.loc[items.sample(6, random_state=17).index, "product_id"] = 777     # product that doesn't exist
    items = pd.concat([items, items.sample(60, random_state=18)], ignore_index=True)

    # Shuffle so duplicates aren't conveniently sitting at the bottom.
    orders = orders.sample(frac=1, random_state=19).reset_index(drop=True)
    items = items.sample(frac=1, random_state=20).reset_index(drop=True)
    return orders, items


def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    customers = make_customers()
    products, true_catalog = make_products()
    orders, items = make_orders_and_items(true_catalog)

    for name, df in [("customers", customers), ("products", products),
                     ("orders", orders), ("order_items", items)]:
        path = RAW_DIR / f"{name}.csv"
        df.to_csv(path, index=False)
        print(f"Wrote {len(df):>6,} rows -> {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
