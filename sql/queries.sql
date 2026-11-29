-- Analytics queries answering business questions about the store.
--
-- Shared definitions (stated once so every query means the same thing):
--   * Only orders with payment_status = 'paid' count as sales.
--     (pending/failed orders never turned into money.)
--   * NET revenue = quantity * unit_price for line items that were NOT refunded.
--   * GROSS revenue = the same, including refunded items.
--
-- Each query starts with a "-- name:" line. run_analytics.py splits the file on
-- those lines and saves each result to outputs/<name>.csv.


-- name: monthly_revenue
-- Question: How much did we sell each month, and is the business growing?
SELECT
    strftime('%Y-%m', o.order_date)                                        AS month,
    COUNT(DISTINCT o.order_id)                                             AS paid_orders,
    ROUND(SUM(i.quantity * i.unit_price), 2)                               AS gross_revenue,
    ROUND(SUM(CASE WHEN i.is_refunded = 0 THEN i.quantity * i.unit_price ELSE 0 END), 2)
                                                                           AS net_revenue
FROM orders o
JOIN order_items i ON i.order_id = o.order_id
WHERE o.payment_status = 'paid'
GROUP BY month
ORDER BY month;


-- name: top_10_products
-- Question: Which products bring in the most net revenue?
SELECT
    p.product_name,
    p.category,
    SUM(i.quantity)                               AS units_sold,
    ROUND(SUM(i.quantity * i.unit_price), 2)      AS net_revenue
FROM order_items i
JOIN orders o   ON o.order_id = i.order_id
JOIN products p ON p.product_id = i.product_id
WHERE o.payment_status = 'paid'
  AND i.is_refunded = 0
GROUP BY p.product_id, p.product_name, p.category
ORDER BY net_revenue DESC
LIMIT 10;


-- name: revenue_by_category
-- Question: Which product categories matter most, and what share of sales do they have?
SELECT
    p.category,
    ROUND(SUM(i.quantity * i.unit_price), 2) AS net_revenue,
    ROUND(100.0 * SUM(i.quantity * i.unit_price) /
          (SELECT SUM(i2.quantity * i2.unit_price)              -- subquery: store wide total
             FROM order_items i2
             JOIN orders o2 ON o2.order_id = i2.order_id
            WHERE o2.payment_status = 'paid' AND i2.is_refunded = 0), 1) AS pct_of_revenue
FROM order_items i
JOIN orders o   ON o.order_id = i.order_id
JOIN products p ON p.product_id = i.product_id
WHERE o.payment_status = 'paid'
  AND i.is_refunded = 0
GROUP BY p.category
ORDER BY net_revenue DESC;


-- name: average_order_value_by_month
-- Question: Are customers spending more or less per order over time?
-- The inner query builds ONE row per order (its total); the outer query
-- averages those totals by month. Averaging line items directly would be wrong,
-- because an order with 4 items would count 4 times.
SELECT
    strftime('%Y-%m', order_date)      AS month,
    COUNT(*)                           AS paid_orders,
    ROUND(AVG(order_total), 2)         AS avg_order_value
FROM (
    SELECT o.order_id, o.order_date, SUM(i.quantity * i.unit_price) AS order_total
    FROM orders o
    JOIN order_items i ON i.order_id = o.order_id
    WHERE o.payment_status = 'paid'
    GROUP BY o.order_id, o.order_date
) AS order_totals
GROUP BY month
ORDER BY month;


-- name: repeat_customer_rate
-- Question: What share of buying customers came back and ordered again?
SELECT
    COUNT(*)                                                   AS customers_with_paid_orders,
    SUM(CASE WHEN order_count >= 2 THEN 1 ELSE 0 END)          AS repeat_customers,
    ROUND(100.0 * SUM(CASE WHEN order_count >= 2 THEN 1 ELSE 0 END) / COUNT(*), 1)
                                                               AS repeat_customer_rate_pct
FROM (
    SELECT customer_id, COUNT(*) AS order_count
    FROM orders
    WHERE payment_status = 'paid'
    GROUP BY customer_id
) AS per_customer;


-- name: refund_rate_by_product
-- Question: Which products get refunded most often? (possible quality issue)
-- HAVING filters out products with very few sales, where a rate is misleading.
SELECT
    p.product_name,
    p.category,
    COUNT(*)                                             AS line_items_sold,
    SUM(i.is_refunded)                                   AS line_items_refunded,
    ROUND(100.0 * SUM(i.is_refunded) / COUNT(*), 1)      AS refund_rate_pct
FROM order_items i
JOIN orders o   ON o.order_id = i.order_id
JOIN products p ON p.product_id = i.product_id
WHERE o.payment_status = 'paid'
GROUP BY p.product_id, p.product_name, p.category
HAVING COUNT(*) >= 50
ORDER BY refund_rate_pct DESC, line_items_sold DESC;


-- name: top_3_products_per_category
-- Question: What are the best sellers inside EACH category?
-- WINDOW FUNCTION: RANK() OVER (PARTITION BY category ...) restarts the ranking
-- for every category, which a plain GROUP BY + LIMIT cannot do.
SELECT category, product_name, net_revenue, rank_in_category
FROM (
    SELECT
        p.category,
        p.product_name,
        ROUND(SUM(i.quantity * i.unit_price), 2) AS net_revenue,
        RANK() OVER (
            PARTITION BY p.category
            ORDER BY SUM(i.quantity * i.unit_price) DESC
        ) AS rank_in_category
    FROM order_items i
    JOIN orders o   ON o.order_id = i.order_id
    JOIN products p ON p.product_id = i.product_id
    WHERE o.payment_status = 'paid'
      AND i.is_refunded = 0
    GROUP BY p.category, p.product_id, p.product_name
) AS ranked
WHERE rank_in_category <= 3
ORDER BY category, rank_in_category;


-- name: payment_status_breakdown
-- Question: How many orders fail or stay pending, and how much money is at stake?
SELECT
    o.payment_status,
    COUNT(DISTINCT o.order_id)                                          AS orders,
    ROUND(100.0 * COUNT(DISTINCT o.order_id) / (SELECT COUNT(*) FROM orders), 1) AS pct_of_orders,
    ROUND(SUM(i.quantity * i.unit_price), 2)                            AS order_value
FROM orders o
JOIN order_items i ON i.order_id = o.order_id
GROUP BY o.payment_status
ORDER BY orders DESC;
