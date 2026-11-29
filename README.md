# Mini E-commerce Data Pipeline

A small, end to end data pipeline inspired by the world of online stores (orders, products, customers, refunds). It generates realistic but **deliberately messy** store data, cleans and validates it, loads it into a relational SQLite database, runs automated data quality checks, and answers business questions with SQL.

Everything runs locally with free, open source tools. No cloud accounts are needed.

![Monthly net revenue](outputs/charts/monthly_revenue.png)

## What the project does

1. **Generates** about 500 customers, 50 products, and 5,000 orders with about 12,000 line items, payment statuses, and refunds, using Faker. Messy data is added on purpose: duplicate rows, missing values, negative and zero quantities, orphan IDs, and dates in four different formats.
2. **Extracts, transforms, and loads (ETL)** with pandas. Every row is either cleaned or rejected *with a reason*. Nothing is silently dropped.
3. **Loads** the clean data into SQLite using a hand written schema with primary keys, foreign keys, and CHECK constraints.
4. **Checks data quality** after the load (16 checks), including orphan keys, negative totals, date ranges, and a reconciliation proving `raw rows = loaded rows + rejected rows`.
5. **Analyzes** the data with 8 SQL queries (joins, subqueries, aggregates, and a window function). It exports each result to CSV and draws two charts.

## Architecture

```
 generate_data.py
        |
        v
 data/raw/*.csv  (messy: duplicates, nulls, bad dates, orphans)
        |
        |  EXTRACT   read CSVs as raw text
        v
 +--------------------------- pipeline.py ---------------------------+
 |  TRANSFORM (cleaning.py)                                          |
 |   customers --> products --> orders --> order_items               |
 |   (parents cleaned first so children can be checked against them) |
 |        |                                   |                      |
 |        v                                   v                      |
 |   clean rows                     rejected rows + reason           |
 +--------|-----------------------------------|----------------------+
          |  LOAD                             v
          v                       data/rejected/rejected_rows.csv
 data/clean/*.csv
 data/shop.db  (SQLite: PKs, FKs, CHECK constraints)
          |
          v
 quality_checks.py  -->  PASS / FAIL report (exit code 1 on failure)
          |
          v
 run_analytics.py + sql/queries.sql
          |
          v
 outputs/*.csv  and  outputs/charts/*.png
```

### Database schema

```
customers (customer_id PK) 1 ---< orders (order_id PK, customer_id FK)
                                       1
                                       |
                                       ^
products (product_id PK) 1 ---< order_items (order_item_id PK, order_id FK, product_id FK)
```

## Folder structure

```
shopify-mini-pipeline/
├── data/
│   ├── raw/            generated messy CSVs (git ignored, reproducible)
│   ├── clean/          cleaned CSVs (git ignored)
│   └── rejected/       rejected_rows.csv with reasons (git ignored)
├── src/
│   ├── generate_data.py   step 1: fake data
│   ├── cleaning.py        cleaning and validation rules (unit tested)
│   ├── pipeline.py        step 2: extract, transform, load
│   ├── quality_checks.py  step 3: post load checks
│   └── run_analytics.py   step 4: run SQL, export CSVs, draw charts
├── sql/
│   ├── schema.sql         tables, keys, constraints
│   └── queries.sql        8 business questions
├── outputs/            query results and charts (committed)
├── tests/
│   └── test_cleaning.py   pytest unit tests
├── run_all.py          runs every step in order
├── requirements.txt
├── pytest.ini
└── .gitignore
```

## How to run it

You need Python 3.10 or newer. On Mac or Linux you may need to type `python3` instead of `python`.

```bash
# 1. Get the code
git clone https://github.com/agaash10/shopify-mini-pipeline.git
cd shopify-mini-pipeline

# 2. Create a virtual environment (keeps packages separate from the rest of your computer)
python -m venv venv
# Windows:
venv\Scripts\activate
# Mac/Linux:
source venv/bin/activate

# 3. Install the libraries
pip install -r requirements.txt

# 4. Run everything
python run_all.py

# ...or run each step on its own
python src/generate_data.py
python src/pipeline.py
python src/quality_checks.py
python src/run_analytics.py

# 5. Run the tests
pytest
```

To explore the database yourself, open `data/shop.db` in the free [DB Browser for SQLite](https://sqlitebrowser.org/) and paste any query from `sql/queries.sql`.

## Results from a sample run

| Table | Raw rows | Loaded | Rejected |
|---|---|---|---|
| customers | 512 | 500 | 12 |
| products | 55 | 50 | 5 |
| orders | 5,040 | 4,955 | 85 |
| order_items | 12,666 | 12,458 | 208 |

All 16 quality checks pass. Sample findings: 55.5% of buying customers placed more than one paid order, and about 88% of orders were paid, with the rest pending or failed.

![Top 10 products](outputs/charts/top_10_products.png)

## Analytics queries (`sql/queries.sql`)

| Query | Business question | SQL used |
|---|---|---|
| monthly_revenue | How much do we sell each month? | JOIN, GROUP BY, CASE inside SUM |
| top_10_products | Which products earn the most? | 3 table JOIN, ORDER BY, LIMIT |
| revenue_by_category | What share does each category have? | Subquery for the total |
| average_order_value_by_month | Are people spending more per order? | Subquery that totals each order first |
| repeat_customer_rate | Do buyers come back? | Subquery, conditional count |
| refund_rate_by_product | Which products get refunded most? | GROUP BY, HAVING |
| top_3_products_per_category | Best sellers inside each category | Window function `RANK() OVER (PARTITION BY ...)` |
| payment_status_breakdown | How much money is in failed or pending orders? | COUNT DISTINCT, percent of total |

## Tech used

* **Python 3** for scripting
* **pandas** for extract and transform
* **Faker** for realistic fake data
* **SQLite** (built into Python) as the database
* **SQL** for schema design and analytics
* **matplotlib** for charts
* **pytest** for unit tests
* **Git and GitHub** for version control

## Key decisions

* **Reject, don't silently drop.** Every bad row goes to `rejected_rows.csv` with the table name, a reason, and the original record. That makes the pipeline auditable, and it makes the row count reconciliation possible.
* **Fix only when the fix is safe.** Whitespace, capitalization, date formats, and a missing line item price (filled from the catalog) are fixed automatically. Anything that would need a guess (unknown customer, unreadable date, negative quantity) is rejected.
* **Missing is not always invalid.** A customer without an email is still a real customer with real orders, so the email is stored as NULL instead of rejecting the customer and their order history.
* **Clean parents before children.** Orders are checked against the cleaned customers, and line items against the cleaned orders and products, so no orphan rows reach the database.
* **Two safety nets.** pandas rules catch and explain problems first. Database constraints (foreign keys, CHECK, NOT NULL) refuse anything that slips through.
* **Ambiguous dates are a documented assumption.** `03/04/2025` is read as March 4 because the pretend source is a North American store.
* **Idempotent loads.** The database is rebuilt from the schema every run, so running the pipeline twice gives the same result instead of duplicated data.
* **Reproducible data.** A fixed random seed means everyone who runs the project gets identical numbers. That's why the generated data is git ignored but the outputs are committed.
* **One definition of revenue.** Only paid orders count, and net revenue excludes refunded items. It's written once at the top of `queries.sql` so every query agrees.

## What I learned

* Why ETL is split into extract, transform, and load, and why the order that tables are loaded in matters for foreign keys.
* How to design a relational schema with primary keys, foreign keys, and constraints, and why SQLite needs `PRAGMA foreign_keys = ON`.
* That data quality is something you **prove with checks**, not something you assume. Reconciling row counts catches silent data loss.
* How subqueries and window functions answer questions that a simple GROUP BY can't, and how averaging at the wrong level (line items instead of orders) gives wrong answers.
* How to write small, testable functions and check them with pytest.
* To sanity check outputs. My first version showed a 100% repeat customer rate, which led me to make the generated customer behaviour more realistic.

## Possible next steps

* Schedule the pipeline (for example with GitHub Actions) and run tests automatically on every push.
* Load only new orders each day (incremental loading) instead of rebuilding everything.
* Move the transforms into a tool like dbt and the database to PostgreSQL.
