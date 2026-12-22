-- Zippto Night Owl - Stage 02: Unit Economics (DuckDB SQL)
-- Reads cost_sheet.json, cost_rider_by_hour.csv, stores.csv, and orders_delivered.csv.

WITH cost_params AS (
    SELECT
        CAST(gross_margin_on_goods AS DOUBLE) AS gross_margin,
        CAST(packaging_cost_per_order AS DOUBLE) AS packaging_cost,
        CAST(night_store_cost_per_store_per_night_inr AS DOUBLE) AS night_store_cost
    FROM read_json_auto('data/raw/cost_sheet.json')
),
orders_launch AS (
    SELECT
        o.order_id,
        o.store_id,
        o.city,
        CAST(o.is_night AS BOOLEAN) AS is_night,
        CAST(SUBSTRING(o.created_at_ist, 1, 10) AS DATE) AS order_date,
        CAST(SUBSTRING(o.created_at_ist, 12, 2) AS INTEGER) AS order_hour,
        CAST(o.gmv AS DOUBLE) AS gmv,
        CAST(o.discount AS DOUBLE) AS discount,
        CAST(o.delivery_fee AS DOUBLE) AS delivery_fee
    FROM read_csv_auto('data/processed/orders_delivered.csv', all_varchar=true) o
    WHERE SUBSTRING(o.created_at_ist, 1, 10) >= '2026-09-28'
),
orders_costed AS (
    SELECT
        o.*,
        r.rider_cost_per_order AS rider_cost,
        c.packaging_cost,
        c.gross_margin * (o.gmv - o.discount) + o.delivery_fee AS net_revenue
    FROM orders_launch o
    JOIN read_csv_auto('data/raw/cost_rider_by_hour.csv') r
      ON o.order_hour = r.hour
    CROSS JOIN cost_params c
),
date_bounds AS (
    SELECT DATE '2026-09-28' AS start_date, MAX(order_date) AS end_date FROM orders_launch
),
all_nights AS (
    SELECT UNNEST(GENERATE_SERIES(start_date, end_date, INTERVAL 1 DAY))::DATE AS order_date
    FROM date_bounds
),
night_store_grid AS (
    SELECT s.store_id, s.city, n.order_date, c.night_store_cost
    FROM read_csv_auto('data/raw/stores.csv') s
    CROSS JOIN all_nights n
    CROSS JOIN cost_params c
    WHERE s.night_enabled
),
total_night_store_cost AS (
    SELECT SUM(night_store_cost) AS total_store_cost FROM night_store_grid
)
-- Q6: Night vs Day Unit Economics & Contribution Margin per Order
SELECT
    CASE WHEN o.is_night THEN 'Night' ELSE 'Day' END AS segment,
    COUNT(*) AS orders,
    ROUND(SUM(o.gmv), 2) AS gmv_inr,
    ROUND(SUM(o.discount), 2) AS discounts_inr,
    ROUND(SUM(o.delivery_fee), 2) AS delivery_fees_inr,
    ROUND(SUM(o.net_revenue), 2) AS net_revenue_inr,
    ROUND(SUM(o.rider_cost), 2) AS rider_costs_inr,
    ROUND(SUM(o.packaging_cost), 2) AS packaging_costs_inr,
    ROUND(CASE WHEN o.is_night THEN MAX(t.total_store_cost) ELSE 0 END, 2) AS night_store_costs_inr,
    ROUND(SUM(o.net_revenue) - SUM(o.rider_cost) - SUM(o.packaging_cost) - CASE WHEN o.is_night THEN MAX(t.total_store_cost) ELSE 0 END, 2) AS contribution_margin_inr,
    ROUND((SUM(o.net_revenue) - SUM(o.rider_cost) - SUM(o.packaging_cost) - CASE WHEN o.is_night THEN MAX(t.total_store_cost) ELSE 0 END) / COUNT(*), 2) AS contribution_margin_per_order_inr
FROM orders_costed o
CROSS JOIN total_night_store_cost t
GROUP BY o.is_night
ORDER BY o.is_night DESC;
