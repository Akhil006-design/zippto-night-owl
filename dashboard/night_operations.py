"""Stage 06 – Night Operations Intelligence calculations and hotspot engine."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import streamlit as st

from dashboard.data_service import DAY_ORDER, RAW_DIR

CITY_NORMALIZE_SQL = """
CASE LOWER(TRIM(city))
    WHEN 'bengaluru' THEN 'Bengaluru'
    WHEN 'bangalore' THEN 'Bengaluru'
    WHEN 'blr' THEN 'Bengaluru'
    WHEN 'mumbai' THEN 'Mumbai'
    WHEN 'bombay' THEN 'Mumbai'
    WHEN 'gurugram' THEN 'Gurugram'
    WHEN 'gurgaon' THEN 'Gurugram'
    WHEN 'hyderabad' THEN 'Hyderabad'
    WHEN 'hyd' THEN 'Hyderabad'
    ELSE TRIM(city)
END
"""


@st.cache_data(show_spinner="Loading valid source cancellation records...")
def load_cancelled_orders(raw_orders_path: Path = RAW_DIR / "orders.csv") -> pd.DataFrame:
    """Load non-test, deduplicated CANCELLED orders from raw orders.csv with IST timestamps."""
    if not raw_orders_path.exists():
        return pd.DataFrame(columns=["order_id", "city", "order_date", "order_hour", "is_night", "day_of_week"])

    con = duckdb.connect()
    path_str = raw_orders_path.as_posix()
    df = con.execute(
        f"""
        WITH non_test AS (
            SELECT
                order_id,
                {CITY_NORMALIZE_SQL} AS city,
                LOWER(TRIM(source_system)) AS source_system,
                UPPER(TRIM(status)) AS status,
                created_at
            FROM read_csv_auto('{path_str}', all_varchar=true)
            WHERE LOWER(TRIM(is_test)) NOT IN ('true', '1', 'yes', 'y')
        ),
        dedup AS (
            SELECT *,
                   ROW_NUMBER() OVER (
                       PARTITION BY order_id
                       ORDER BY CASE source_system WHEN 'app' THEN 0 ELSE 1 END
                   ) AS rn
            FROM non_test
        ),
        ist_converted AS (
            SELECT
                order_id,
                city,
                CASE
                    WHEN source_system = 'legacy_pos'
                    THEN (CAST(created_at AS TIMESTAMPTZ) AT TIME ZONE 'Asia/Kolkata')
                    ELSE CAST(SUBSTRING(created_at, 1, 19) AS TIMESTAMP)
                END AS created_ist
            FROM dedup
            WHERE rn = 1 AND status = 'CANCELLED'
        )
        SELECT
            order_id,
            city,
            CAST(created_ist AS DATE) AS order_date,
            EXTRACT('hour' FROM created_ist)::INTEGER AS order_hour,
            (EXTRACT('hour' FROM created_ist) >= 0 AND EXTRACT('hour' FROM created_ist) < 4) AS is_night,
            STRFTIME(created_ist, '%A') AS day_of_week
        FROM ist_converted
        """
    ).fetchdf()
    df["order_date"] = pd.to_datetime(df["order_date"]).dt.date
    df["is_night"] = df["is_night"].astype(bool)
    return df


def compute_night_operations_metrics(
    filtered_delivered: pd.DataFrame,
    cancelled_df: pd.DataFrame | None = None,
    cities: list[str] | None = None,
    start_date: Any = None,
    end_date: Any = None,
    segment: str = "All",
) -> dict[str, Any]:
    """Compute 24h demand, weekday x hour heatmap, delivery-time, late, refund & cancellation metrics."""
    df = filtered_delivered.copy()
    if df.empty:
        return {
            "total_delivered": 0,
            "hourly_24h": pd.DataFrame(),
            "heatmap": pd.DataFrame(),
            "night_city_hours": pd.DataFrame(),
            "late_by_city_period": pd.DataFrame(),
            "refund_cancel_by_city": pd.DataFrame(),
            "peak_hour_overall": None,
            "peak_hour_night": None,
            "hotspots": [],
            "recommendations": [],
        }

    df["delay_minutes"] = df["delivered_minutes"] - df["promised_minutes"]
    df["is_late"] = ~df["on_time"].astype(bool)

    # 1. 24-hour demand distribution (hours 0..23)
    all_hours = pd.DataFrame({"order_hour": list(range(24))})
    h_agg = (
        df.groupby("order_hour", as_index=False)
        .agg(
            orders=("order_id", "count"),
            on_time_orders=("on_time", "sum"),
            late_orders=("is_late", "sum"),
            avg_delivered_minutes=("delivered_minutes", "mean"),
            avg_promised_minutes=("promised_minutes", "mean"),
        )
    )
    hourly_24h = all_hours.merge(h_agg, on="order_hour", how="left")
    hourly_24h["orders"] = hourly_24h["orders"].fillna(0).astype(int)
    hourly_24h["on_time_orders"] = hourly_24h["on_time_orders"].fillna(0).astype(int)
    hourly_24h["late_orders"] = hourly_24h["late_orders"].fillna(0).astype(int)
    hourly_24h["on_time_pct"] = (
        (hourly_24h["on_time_orders"] / hourly_24h["orders"] * 100.0).where(hourly_24h["orders"] > 0)
    )
    hourly_24h["late_pct"] = (
        (hourly_24h["late_orders"] / hourly_24h["orders"] * 100.0).where(hourly_24h["orders"] > 0)
    )
    hourly_24h["period"] = hourly_24h["order_hour"].map(lambda h: "Night (00–04)" if 0 <= h < 4 else "Day (04–24)")

    active_hours = hourly_24h.loc[hourly_24h["orders"] > 0]
    peak_hour_overall = int(active_hours.sort_values("orders", ascending=False).iloc[0]["order_hour"]) if not active_hours.empty else None
    night_hours = active_hours.loc[active_hours["order_hour"] < 4]
    peak_hour_night = int(night_hours.sort_values("orders", ascending=False).iloc[0]["order_hour"]) if not night_hours.empty else None

    # 2. Weekday x Hour heatmap
    heatmap = (
        df.groupby(["day_of_week", "order_hour"], as_index=False)
        .agg(orders=("order_id", "count"), on_time_pct=("on_time", lambda s: float(s.mean() * 100.0)))
    )
    heatmap["day_of_week"] = pd.Categorical(heatmap["day_of_week"], categories=DAY_ORDER, ordered=True)
    heatmap = heatmap.sort_values(["day_of_week", "order_hour"])

    # 3. Night demand patterns by city (hours 0..3)
    night_df = df.loc[df["is_night"]]
    night_city_hours = (
        night_df.groupby(["city", "order_hour"], as_index=False)
        .agg(
            night_orders=("order_id", "count"),
            on_time_pct=("on_time", lambda s: float(s.mean() * 100.0)),
            avg_delivered_minutes=("delivered_minutes", "mean"),
        )
        if not night_df.empty
        else pd.DataFrame(columns=["city", "order_hour", "night_orders", "on_time_pct", "avg_delivered_minutes"])
    )

    # 4. Late-delivery analysis by city and time period
    late_by_city_period = (
        df.groupby(["city", "segment"], as_index=False)
        .agg(
            orders=("order_id", "count"),
            late_orders=("is_late", "sum"),
            on_time_pct=("on_time", lambda s: float(s.mean() * 100.0)),
            avg_delivered_minutes=("delivered_minutes", "mean"),
            avg_delay_late_only=("delay_minutes", lambda s: float(s[s > 0].mean()) if (s > 0).any() else 0.0),
        )
    )
    late_by_city_period["late_rate_pct"] = (late_by_city_period["late_orders"] / late_by_city_period["orders"]) * 100.0

    # 5. Refund & cancellation patterns by city (using valid source records only)
    ref_city = df.groupby("city", as_index=False).agg(
        delivered_orders=("order_id", "count"),
        gross_gmv=("gmv", "sum"),
        refund_gmv=("refund_gmv", "sum"),
        refunded_orders=("refund_gmv", lambda s: int((s < 0).sum())),
    )
    ref_city["refund_rate_pct"] = (ref_city["refund_gmv"].abs() / ref_city["gross_gmv"]) * 100.0

    if cancelled_df is not None and not cancelled_df.empty:
        c_sub = cancelled_df.copy()
        if cities:
            c_sub = c_sub.loc[c_sub["city"].isin(cities)]
        if start_date is not None:
            c_sub = c_sub.loc[c_sub["order_date"] >= start_date]
        if end_date is not None:
            c_sub = c_sub.loc[c_sub["order_date"] <= end_date]
        if segment.startswith("Night"):
            c_sub = c_sub.loc[c_sub["is_night"]]
        elif segment.startswith("Day"):
            c_sub = c_sub.loc[~c_sub["is_night"]]

        canc_city = c_sub.groupby("city", as_index=False)["order_id"].count().rename(columns={"order_id": "cancelled_orders"})
        refund_cancel_by_city = ref_city.merge(canc_city, on="city", how="left")
        refund_cancel_by_city["cancelled_orders"] = refund_cancel_by_city["cancelled_orders"].fillna(0).astype(int)
        refund_cancel_by_city["cancellation_rate_pct"] = (
            refund_cancel_by_city["cancelled_orders"]
            / (refund_cancel_by_city["delivered_orders"] + refund_cancel_by_city["cancelled_orders"])
            * 100.0
        )
    else:
        refund_cancel_by_city = ref_city.copy()
        refund_cancel_by_city["cancelled_orders"] = pd.NA
        refund_cancel_by_city["cancellation_rate_pct"] = pd.NA

    # 6. Operational Hotspots & Deterministic Recommendations
    hotspots: list[dict[str, str]] = []
    recommendations: list[dict[str, str]] = []

    worst_late = late_by_city_period.sort_values("late_rate_pct", ascending=False).iloc[0]
    hotspots.append(
        {
            "title": f"Highest Late-Delivery Hotspot: {worst_late['city']} ({worst_late['segment']})",
            "detail": (
                f"{worst_late['late_rate_pct']:.2f}% late rate ({int(worst_late['late_orders']):,} of "
                f"{int(worst_late['orders']):,} orders; avg delay when late: +{worst_late['avg_delay_late_only']:.1f} min)."
            ),
        }
    )

    if not active_hours.empty:
        slowest_hr = active_hours.sort_values("late_pct", ascending=False).iloc[0]
        hotspots.append(
            {
                "title": f"Peak Delay Hour: {int(slowest_hr['order_hour']):02d}:00 IST",
                "detail": (
                    f"{slowest_hr['late_pct']:.2f}% late deliveries across {int(slowest_hr['orders']):,} orders "
                    f"(avg {slowest_hr['avg_delivered_minutes']:.1f} min vs {slowest_hr['avg_promised_minutes']:.1f} min promised)."
                ),
            }
        )

    worst_ref = refund_cancel_by_city.sort_values("refund_rate_pct", ascending=False).iloc[0]
    hotspots.append(
        {
            "title": f"Highest Refund Hotspot: {worst_ref['city']}",
            "detail": (
                f"{worst_ref['refund_rate_pct']:.2f}% refund rate ({int(worst_ref['refunded_orders']):,} refunded orders, "
                f"₹{abs(worst_ref['refund_gmv']):,.0f} refunded GMV)."
            ),
        }
    )

    # Rule-based operational recommendations
    if worst_late["late_rate_pct"] > 20.0:
        recommendations.append(
            {
                "title": f"Rebalance Rider Shift Capacity in {worst_late['city']} ({worst_late['segment']})",
                "detail": (
                    f"Because {worst_late['city']} {worst_late['segment']} late rate is {worst_late['late_rate_pct']:.2f}%, "
                    f"increasing rider staging ahead of {int(slowest_hr['order_hour']):02d}:00 IST can reduce SLA breaches."
                ),
            }
        )
    if peak_hour_night is not None:
        recommendations.append(
            {
                "title": f"Align Night Store Prep Around {peak_hour_night:02d}:00–{peak_hour_night + 1:02d}:00 IST",
                "detail": (
                    f"Night demand peaks at {peak_hour_night:02d}:00 IST; concentrating dark-store staffing in the peak "
                    "night hour rather than flat 4-hour coverage can improve utilization."
                ),
            }
        )
    if worst_ref["refund_rate_pct"] >= 2.0:
        recommendations.append(
            {
                "title": f"Audit Order Accuracy & Cold-Chain in {worst_ref['city']}",
                "detail": (
                    f"{worst_ref['city']} leads refund rate at {worst_ref['refund_rate_pct']:.2f}%; "
                    "adding pre-dispatch QC checks on high-GMV night orders targets the largest refund leak."
                ),
            }
        )

    return {
        "total_delivered": int(len(df)),
        "hourly_24h": hourly_24h,
        "heatmap": heatmap,
        "night_city_hours": night_city_hours,
        "late_by_city_period": late_by_city_period,
        "refund_cancel_by_city": refund_cancel_by_city,
        "peak_hour_overall": peak_hour_overall,
        "peak_hour_night": peak_hour_night,
        "hotspots": hotspots,
        "recommendations": recommendations,
        "delivery_sample": df[["order_id", "city", "segment", "order_hour", "promised_minutes", "delivered_minutes", "delay_minutes", "on_time"]],
    }
