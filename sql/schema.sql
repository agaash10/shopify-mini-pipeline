-- Relational schema for the mini e-commerce warehouse (SQLite).
--
-- WHY a schema file instead of letting pandas create tables:
--   pandas.to_sql() would guess column types and would NOT create primary or
--   foreign keys. Writing the schema by hand makes the rules explicit, and the
--   database itself then refuses bad data (a second safety net after cleaning).
--
-- Tables are dropped children first, so foreign keys never point at a missing table.

DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS customers;

CREATE TABLE customers (
    customer_id   INTEGER PRIMARY KEY,
    first_name    TEXT NOT NULL,
    last_name     TEXT NOT NULL,
    email         TEXT,                 -- nullable: some customers never gave one
    province      TEXT NOT NULL,        -- 'Unknown' when missing in the source
    signup_date   TEXT                  -- ISO format YYYY-MM-DD
);

CREATE TABLE products (
    product_id    INTEGER PRIMARY KEY,
    product_name  TEXT NOT NULL,
    category      TEXT NOT NULL,
    price         REAL CHECK (price IS NULL OR price >= 0)  -- current catalog price
);

CREATE TABLE orders (
    order_id        INTEGER PRIMARY KEY,
    customer_id     INTEGER NOT NULL,
    order_date      TEXT NOT NULL,       -- ISO format so SQLite date functions work
    payment_status  TEXT NOT NULL CHECK (payment_status IN ('paid', 'pending', 'failed')),
    FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
);

CREATE TABLE order_items (
    order_item_id  INTEGER PRIMARY KEY,
    order_id       INTEGER NOT NULL,
    product_id     INTEGER NOT NULL,
    quantity       INTEGER NOT NULL CHECK (quantity > 0),
    unit_price     REAL NOT NULL CHECK (unit_price >= 0),  -- price at time of purchase
    is_refunded    INTEGER NOT NULL DEFAULT 0 CHECK (is_refunded IN (0, 1)),
    FOREIGN KEY (order_id) REFERENCES orders (order_id),
    FOREIGN KEY (product_id) REFERENCES products (product_id)
);

-- Indexes on foreign key columns make the analytics joins faster.
CREATE INDEX idx_orders_customer ON orders (customer_id);
CREATE INDEX idx_items_order ON order_items (order_id);
CREATE INDEX idx_items_product ON order_items (product_id);
