-- Zippto Night Owl - Stage 02: Experiment Analysis (DuckDB SQL)
-- Denominator = all assigned users in experiment_assignment.csv

WITH night_orders_launch AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM read_csv_auto('data/processed/orders_delivered.csv', all_varchar=true)
    WHERE SUBSTRING(created_at_ist, 1, 10) >= '2026-09-28'
      AND CAST(is_night AS BOOLEAN)
    GROUP BY customer_id
),
user_level AS (
    SELECT
        e.customer_id,
        e.experiment_group,
        COALESCE(n.night_orders, 0) AS night_orders
    FROM read_csv_auto('data/raw/experiment_assignment.csv') e
    LEFT JOIN night_orders_launch n ON e.customer_id = n.customer_id
),
group_stats AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        AVG(night_orders) AS night_orders_per_assigned_user
    FROM user_level
    GROUP BY experiment_group
)
SELECT
    experiment_group,
    assigned_users,
    total_night_orders,
    ROUND(night_orders_per_assigned_user, 6) AS night_orders_per_assigned_user,
    ROUND(
        100.0 * (night_orders_per_assigned_user - MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_assigned_user END) OVER ())
        / MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_assigned_user END) OVER (),
        2
    ) AS pct_lift_vs_control
FROM group_stats
ORDER BY experiment_group;
