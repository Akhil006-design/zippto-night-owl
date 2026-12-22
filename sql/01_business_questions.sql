-- Zippto Night Owl - Stage 02: 12 Business Questions (DuckDB SQL)
-- Authoritative definitions:
--   Night = 00:00 inclusive to 04:00 exclusive IST (is_night = TRUE)
--   Since launch = created_at_ist >= '2026-09-28 00:00:00+05:30' (SUBSTRING(created_at_ist, 1, 10) >= '2026-09-28')

-- Q1: Total delivered orders after cleaning (all 16 weeks)
SELECT COUNT(*) AS total_delivered_orders
FROM read_csv_auto('data/processed/orders_delivered.csv');

-- Q2: Net GMV by city since launch, ranked highest to lowest
WITH delivered_launch AS (
    SELECT order_id, city, CAST(gmv AS DOUBLE) AS gmv
    FROM read_csv_auto('data/processed/orders_delivered.csv', all_varchar=true)
    WHERE SUBSTRING(created_at_ist, 1, 10) >= '2026-09-28'
),
refunds_launch AS (
    SELECT r.parent_order_id, d.city, CAST(r.gmv AS DOUBLE) AS refund_gmv
    FROM read_csv_auto('data/processed/refunds_cleaned.csv', all_varchar=true) r
    JOIN delivered_launch d ON r.parent_order_id = d.order_id
)
SELECT
    d.city,
    ROUND(SUM(d.gmv), 2) AS gross_gmv,
    ROUND(COALESCE(SUM(r.refund_gmv), 0), 2) AS refund_gmv,
    ROUND(SUM(d.gmv) + COALESCE(SUM(r.refund_gmv), 0), 2) AS net_gmv
FROM delivered_launch d
LEFT JOIN (
    SELECT parent_order_id, SUM(refund_gmv) AS refund_gmv
    FROM refunds_launch
    GROUP BY parent_order_id
) r ON d.order_id = r.parent_order_id
GROUP BY d.city
ORDER BY net_gmv DESC;

-- Q3: Share of orders since launch that are night orders (%)
SELECT
    COUNT(*) AS total_orders_since_launch,
    COUNT(*) FILTER (WHERE CAST(is_night AS BOOLEAN)) AS night_orders_since_launch,
    ROUND(100.0 * COUNT(*) FILTER (WHERE CAST(is_night AS BOOLEAN)) / COUNT(*), 2) AS night_order_share_pct
FROM read_csv_auto('data/processed/orders_delivered.csv', all_varchar=true)
WHERE SUBSTRING(created_at_ist, 1, 10) >= '2026-09-28';

-- Q4: Average order value (GMV) of night and day orders since launch
SELECT
    CASE WHEN CAST(is_night AS BOOLEAN) THEN 'Night' ELSE 'Day' END AS segment,
    COUNT(*) AS orders,
    ROUND(AVG(CAST(gmv AS DOUBLE)), 2) AS avg_order_value_inr
FROM read_csv_auto('data/processed/orders_delivered.csv', all_varchar=true)
WHERE SUBSTRING(created_at_ist, 1, 10) >= '2026-09-28'
GROUP BY segment;

-- Q5: On-time % (delivered_minutes <= promised_minutes) for night and day since launch
SELECT
    CASE WHEN CAST(is_night AS BOOLEAN) THEN 'Night' ELSE 'Day' END AS segment,
    COUNT(*) AS orders,
    COUNT(*) FILTER (WHERE CAST(delivered_minutes AS DOUBLE) <= CAST(promised_minutes AS DOUBLE)) AS on_time_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE CAST(delivered_minutes AS DOUBLE) <= CAST(promised_minutes AS DOUBLE)) / COUNT(*), 2) AS on_time_pct
FROM read_csv_auto('data/processed/orders_delivered.csv', all_varchar=true)
WHERE SUBSTRING(created_at_ist, 1, 10) >= '2026-09-28'
GROUP BY segment;

-- Q8: Night repeat rate since launch (% of night customers with >= 2 night orders)
WITH cust_night AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM read_csv_auto('data/processed/orders_delivered.csv', all_varchar=true)
    WHERE SUBSTRING(created_at_ist, 1, 10) >= '2026-09-28'
      AND CAST(is_night AS BOOLEAN)
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_night_customers,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*), 2) AS night_repeat_rate_pct
FROM cust_night;

-- Q9: Refund rate (refunded GMV as % of GMV) for night and day orders since launch
WITH delivered_launch AS (
    SELECT order_id, CAST(is_night AS BOOLEAN) AS is_night, CAST(gmv AS DOUBLE) AS gmv
    FROM read_csv_auto('data/processed/orders_delivered.csv', all_varchar=true)
    WHERE SUBSTRING(created_at_ist, 1, 10) >= '2026-09-28'
),
refunds_launch AS (
    SELECT r.parent_order_id, d.is_night, ABS(CAST(r.gmv AS DOUBLE)) AS refunded_gmv
    FROM read_csv_auto('data/processed/refunds_cleaned.csv', all_varchar=true) r
    JOIN delivered_launch d ON r.parent_order_id = d.order_id
)
SELECT
    CASE WHEN d.is_night THEN 'Night' ELSE 'Day' END AS segment,
    ROUND(SUM(d.gmv), 2) AS delivered_gmv,
    ROUND(COALESCE(SUM(r.refunded_gmv), 0), 2) AS refunded_gmv,
    ROUND(100.0 * COALESCE(SUM(r.refunded_gmv), 0) / SUM(d.gmv), 2) AS refund_rate_pct
FROM delivered_launch d
LEFT JOIN (
    SELECT parent_order_id, SUM(refunded_gmv) AS refunded_gmv
    FROM refunds_launch
    GROUP BY parent_order_id
) r ON d.order_id = r.parent_order_id
GROUP BY d.is_night;

-- Q11: Raw rows with timestamps stamped in UTC (legacy_pos)
SELECT COUNT(*) AS raw_utc_rows_legacy_pos
FROM read_csv_auto('data/raw/orders.csv')
WHERE source_system = 'legacy_pos';
