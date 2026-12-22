"""Data loading, filtering, and aggregation service for Zippto Night Owl Dashboard v2.0."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
REPORTS_DIR = ROOT_DIR / "reports"
PROCESSED_DIR = ROOT_DIR / "data" / "processed"
RAW_DIR = ROOT_DIR / "data" / "raw"
LAUNCH_DATE = pd.Timestamp("2026-09-28").date()

REQUIRED_FILES = [
    REPORTS_DIR / "business_answers.csv",
    REPORTS_DIR / "unit_economics.csv",
    REPORTS_DIR / "unit_economics_night_by_city.csv",
    REPORTS_DIR / "experiment_analysis.csv",
    REPORTS_DIR / "experiment_weekly.csv",
    REPORTS_DIR / "analytics_validation.json",
    PROCESSED_DIR / "orders_delivered.csv",
    PROCESSED_DIR / "refunds_cleaned.csv",
    RAW_DIR / "experiment_assignment.csv",
    RAW_DIR / "stores.csv",
    RAW_DIR / "cost_rider_by_hour.csv",
    RAW_DIR / "cost_sheet.json",
]

DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


@st.cache_data(show_spinner="Loading Stage 01 & Stage 02 datasets...")
def load_dashboard_data() -> dict[str, Any]:
    """Load precomputed Stage 02 reports and delivered/refund data without duplicating memory."""
    missing = [str(p.relative_to(ROOT_DIR)) for p in REQUIRED_FILES if not p.exists()]
    if missing:
        raise FileNotFoundError(f"Missing required project files: {', '.join(missing)}")

    answers = pd.read_csv(REPORTS_DIR / "business_answers.csv")
    ue_summary = pd.read_csv(REPORTS_DIR / "unit_economics.csv")
    ue_city = pd.read_csv(REPORTS_DIR / "unit_economics_night_by_city.csv")
    exp_summary = pd.read_csv(REPORTS_DIR / "experiment_analysis.csv")
    exp_weekly = pd.read_csv(REPORTS_DIR / "experiment_weekly.csv")
    validation = json.loads((REPORTS_DIR / "analytics_validation.json").read_text(encoding="utf-8"))

    stores = pd.read_csv(RAW_DIR / "stores.csv")
    rider_costs = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")
    cost_sheet = json.loads((RAW_DIR / "cost_sheet.json").read_text(encoding="utf-8"))
    assignment = pd.read_csv(
        RAW_DIR / "experiment_assignment.csv",
        usecols=["customer_id", "experiment_group"],
    )

    refunds = pd.read_csv(
        PROCESSED_DIR / "refunds_cleaned.csv",
        usecols=["parent_order_id", "gmv"],
    )
    refund_by_order = (
        refunds.groupby("parent_order_id", as_index=False)["gmv"]
        .sum()
        .rename(columns={"parent_order_id": "order_id", "gmv": "refund_gmv"})
    )

    delivered = pd.read_csv(
        PROCESSED_DIR / "orders_delivered.csv",
        usecols=[
            "order_id",
            "customer_id",
            "store_id",
            "city",
            "created_at_ist",
            "is_night",
            "gmv",
            "discount",
            "delivery_fee",
            "promised_minutes",
            "delivered_minutes",
        ],
    )
    dt = pd.to_datetime(delivered["created_at_ist"].str.slice(0, 10))
    delivered["order_date"] = dt.dt.date
    delivered["order_month"] = dt.dt.strftime("%Y-%m")
    delivered["order_week"] = dt.dt.isocalendar().week.astype(int)
    delivered["day_of_week"] = dt.dt.day_name()
    delivered["day_type"] = dt.dt.dayofweek.lt(5).map({True: "Weekday", False: "Weekend"})
    delivered["order_hour"] = delivered["created_at_ist"].str.slice(11, 13).astype(int)
    delivered["is_night"] = delivered["is_night"].astype(bool)
    delivered["segment"] = delivered["is_night"].map({True: "Night", False: "Day"})
    delivered["on_time"] = delivered["delivered_minutes"] <= delivered["promised_minutes"]
    delivered["delivery_perf"] = delivered["on_time"].map({True: "On-Time", False: "Late"})

    rider_map = dict(zip(rider_costs["hour"].astype(int), rider_costs["rider_cost_per_order"].astype(float)))
    delivered["rider_cost"] = delivered["order_hour"].map(rider_map)
    delivered["packaging_cost"] = float(cost_sheet["packaging_cost_per_order"])
    delivered["net_revenue"] = (
        float(cost_sheet["gross_margin_on_goods"]) * (delivered["gmv"] - delivered["discount"])
        + delivered["delivery_fee"]
    )

    delivered = delivered.merge(assignment, on="customer_id", how="left")
    delivered["experiment_group"] = delivered["experiment_group"].fillna("unassigned")
    delivered = delivered.merge(refund_by_order, on="order_id", how="left")
    delivered["refund_gmv"] = delivered["refund_gmv"].fillna(0.0)

    return {
        "answers": answers,
        "ue_summary": ue_summary,
        "ue_city": ue_city,
        "exp_summary": exp_summary,
        "exp_weekly": exp_weekly,
        "validation": validation,
        "stores": stores,
        "cost_sheet": cost_sheet,
        "delivered": delivered,
    }


def apply_filters(
    delivered: pd.DataFrame,
    cities: list[str],
    start_date: Any,
    end_date: Any,
    months: list[str],
    weeks: list[int],
    days_of_week: list[str],
    day_type: str,
    segment: str,
    delivery_perf: str,
    exp_groups: list[str],
) -> pd.DataFrame:
    """Apply all sidebar filters consistently to the delivered orders DataFrame."""
    mask = (
        delivered["city"].isin(cities)
        & (delivered["order_date"] >= start_date)
        & (delivered["order_date"] <= end_date)
    )
    if months:
        mask &= delivered["order_month"].isin(months)
    if weeks:
        mask &= delivered["order_week"].isin(weeks)
    if days_of_week:
        mask &= delivered["day_of_week"].isin(days_of_week)
    if day_type != "All":
        mask &= delivered["day_type"].eq(day_type)
    if segment.startswith("Night"):
        mask &= delivered["is_night"]
    elif segment.startswith("Day"):
        mask &= ~delivered["is_night"]
    if delivery_perf != "All":
        mask &= delivered["delivery_perf"].eq(delivery_perf)
    if exp_groups:
        mask &= delivered["experiment_group"].isin(exp_groups)
    return delivered.loc[mask]


def compute_city_scorecard(
    filtered: pd.DataFrame,
    stores: pd.DataFrame,
    cost_sheet: dict[str, Any],
    selected_cities: list[str],
    start_date: Any,
    end_date: Any,
) -> pd.DataFrame:
    """Compute city-level metrics (orders, GMV, AOV, on-time %, refund %, CM/order) for City Explorer."""
    eff_start = max(start_date, LAUNCH_DATE)
    n_nights = max((end_date - eff_start).days + 1, 0) if eff_start <= end_date else 0
    night_cost_per_night = float(cost_sheet["night_store_cost_per_store_per_night_inr"])
    night_stores = stores.loc[stores["night_enabled"].astype(bool) & stores["city"].isin(selected_cities)]
    store_counts = night_stores.groupby("city")["store_id"].nunique().to_dict()

    rows = []
    for city in sorted(selected_cities):
        c_all = filtered.loc[filtered["city"] == city]
        c_night = c_all.loc[c_all["is_night"]]
        c_day = c_all.loc[~c_all["is_night"]]

        all_n = int(len(c_all))
        night_n = int(len(c_night))
        day_n = int(len(c_day))

        gross_gmv = float(c_all["gmv"].sum())
        net_gmv = float(c_all["gmv"].sum() + c_all["refund_gmv"].sum())
        refund_rate = (abs(float(c_all["refund_gmv"].sum())) / gross_gmv * 100.0) if gross_gmv > 0 else 0.0

        n_stores = int(store_counts.get(city, 0))
        night_store_cost = n_stores * n_nights * night_cost_per_night
        night_cm = (
            float(c_night["net_revenue"].sum())
            - float(c_night["rider_cost"].sum())
            - float(c_night["packaging_cost"].sum())
            - night_store_cost
        )
        rows.append(
            {
                "city": city,
                "total_orders": all_n,
                "night_orders": night_n,
                "day_orders": day_n,
                "night_share_pct": (night_n / all_n * 100.0) if all_n > 0 else 0.0,
                "gross_gmv_inr": gross_gmv,
                "net_gmv_inr": net_gmv,
                "aov_inr": float(c_all["gmv"].mean()) if all_n > 0 else 0.0,
                "night_aov_inr": float(c_night["gmv"].mean()) if night_n > 0 else 0.0,
                "day_aov_inr": float(c_day["gmv"].mean()) if day_n > 0 else 0.0,
                "on_time_pct": float(c_all["on_time"].mean() * 100.0) if all_n > 0 else 0.0,
                "night_on_time_pct": float(c_night["on_time"].mean() * 100.0) if night_n > 0 else 0.0,
                "day_on_time_pct": float(c_day["on_time"].mean() * 100.0) if day_n > 0 else 0.0,
                "refund_rate_pct": refund_rate,
                "night_store_costs_inr": night_store_cost,
                "night_cm_inr": night_cm,
                "night_cm_per_order_inr": (night_cm / night_n) if night_n > 0 else 0.0,
            }
        )
    return pd.DataFrame(rows)


def compute_command_center_metrics(
    filtered: pd.DataFrame,
    stores: pd.DataFrame,
    cost_sheet: dict[str, Any],
    selected_cities: list[str],
    start_date: Any,
    end_date: Any,
) -> dict[str, Any]:
    """Compute filter-reactive Executive Command Center KPIs, trends, and Night vs Day comparison."""
    total_orders = int(len(filtered))
    gross_gmv = float(filtered["gmv"].sum()) if total_orders else 0.0
    net_gmv = float((filtered["gmv"] + filtered["refund_gmv"]).sum()) if total_orders else 0.0
    aov = float(filtered["gmv"].mean()) if total_orders else 0.0
    on_time_pct = float(filtered["on_time"].mean() * 100.0) if total_orders else 0.0

    # Fixed night store cost applies to night-enabled stores for nights >= LAUNCH_DATE
    eff_start = max(start_date, LAUNCH_DATE)
    n_nights = max((end_date - eff_start).days + 1, 0) if eff_start <= end_date else 0
    night_stores_count = int(
        stores.loc[stores["night_enabled"].astype(bool) & stores["city"].isin(selected_cities), "store_id"].nunique()
    )
    has_night = bool(filtered["is_night"].any()) if total_orders else False
    allocated_night_store_cost = (
        night_stores_count * n_nights * float(cost_sheet["night_store_cost_per_store_per_night_inr"])
        if has_night and n_nights > 0
        else 0.0
    )

    net_rev = float(filtered["net_revenue"].sum()) if total_orders else 0.0
    rider_cost = float(filtered["rider_cost"].sum()) if total_orders else 0.0
    pkg_cost = float(filtered["packaging_cost"].sum()) if total_orders else 0.0
    cm_total = net_rev - rider_cost - pkg_cost - allocated_night_store_cost
    cm_per_order = cm_total / total_orders if total_orders else 0.0

    daily_trend = (
        filtered.groupby("order_date", as_index=False)
        .agg(orders=("order_id", "count"), gmv=("gmv", "sum"), net_revenue=("net_revenue", "sum"))
        .sort_values("order_date")
    )

    seg_rows = []
    for seg_name, is_n in [("Night", True), ("Day", False)]:
        sub = filtered.loc[filtered["is_night"] == is_n]
        n = int(len(sub))
        s_store_cost = allocated_night_store_cost if is_n else 0.0
        s_cm = (
            float(sub["net_revenue"].sum()) - float(sub["rider_cost"].sum()) - float(sub["packaging_cost"].sum()) - s_store_cost
            if n > 0
            else 0.0
        )
        seg_rows.append(
            {
                "segment": seg_name,
                "orders": n,
                "gmv_inr": float(sub["gmv"].sum()) if n > 0 else 0.0,
                "aov_inr": float(sub["gmv"].mean()) if n > 0 else 0.0,
                "on_time_pct": float(sub["on_time"].mean() * 100.0) if n > 0 else 0.0,
                "cm_total_inr": s_cm,
                "cm_per_order_inr": s_cm / n if n > 0 else 0.0,
            }
        )

    return {
        "total_orders": total_orders,
        "gross_gmv_inr": gross_gmv,
        "net_gmv_inr": net_gmv,
        "aov_inr": aov,
        "on_time_pct": on_time_pct,
        "cm_total_inr": cm_total,
        "cm_per_order_inr": cm_per_order,
        "allocated_night_store_cost_inr": allocated_night_store_cost,
        "daily_trend": daily_trend,
        "night_vs_day": pd.DataFrame(seg_rows),
    }


def generate_command_center_alerts_and_insights(
    cmd_metrics: dict[str, Any],
    city_scorecard: pd.DataFrame,
    exp_weekly: pd.DataFrame,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Generate rule-based business alerts and insights from actual calculated metrics."""
    alerts: list[dict[str, str]] = []
    insights: list[dict[str, str]] = []

    nvd = cmd_metrics["night_vs_day"].set_index("segment")
    night_row = nvd.loc["Night"]
    day_row = nvd.loc["Day"]

    if night_row["orders"] > 0 and night_row["cm_per_order_inr"] < 0:
        alerts.append(
            {
                "severity": "critical",
                "title": "Negative Night Contribution Margin",
                "detail": (
                    f"Actual Night CM is ₹{night_row['cm_per_order_inr']:,.2f}/order "
                    f"(allocated store overhead: ₹{cmd_metrics['allocated_night_store_cost_inr']:,.0f})."
                ),
            }
        )

    if not city_scorecard.empty and city_scorecard["night_orders"].sum() > 0:
        worst_city = city_scorecard.sort_values("night_cm_per_order_inr").iloc[0]
        if worst_city["night_cm_per_order_inr"] < -25:
            alerts.append(
                {
                    "severity": "warning",
                    "title": f"High City Loss: {worst_city['city']}",
                    "detail": (
                        f"{worst_city['city']} records ₹{worst_city['night_cm_per_order_inr']:,.2f}/night order "
                        f"across {int(worst_city['night_orders']):,} night orders."
                    ),
                }
            )

    if not exp_weekly.empty:
        wk8_lift = float(exp_weekly.sort_values("experiment_week").iloc[-1]["pct_lift"])
        if wk8_lift < 1.0:
            alerts.append(
                {
                    "severity": "warning",
                    "title": "Experiment Lift Decayed to ~0%",
                    "detail": f"Week 8 free-delivery lift dropped to {wk8_lift:+.2f}% (from +36.57% in Week 1).",
                }
            )

    if night_row["orders"] > 0 and day_row["orders"] > 0:
        if night_row["on_time_pct"] > day_row["on_time_pct"]:
            insights.append(
                {
                    "title": "Stronger Night SLA Execution (Actual)",
                    "body": (
                        f"Night on-time delivery ({night_row['on_time_pct']:.2f}%) outperforms Day "
                        f"({day_row['on_time_pct']:.2f}%) by +{night_row['on_time_pct'] - day_row['on_time_pct']:.2f} pp."
                    ),
                }
            )
        aov_gap = day_row["aov_inr"] - night_row["aov_inr"]
        insights.append(
            {
                "title": "Night vs Day Basket Size Gap (Actual)",
                "body": (
                    f"Night AOV (₹{night_row['aov_inr']:,.2f}) is ₹{aov_gap:,.2f} lower than Day AOV "
                    f"(₹{day_row['aov_inr']:,.2f}), compressing unit margin."
                ),
            }
        )

    if cmd_metrics["allocated_night_store_cost_inr"] > 0 and night_row["orders"] > 0:
        per_order_overhead = cmd_metrics["allocated_night_store_cost_inr"] / night_row["orders"]
        insights.append(
            {
                "title": "Fixed Store Overhead Impact (Allocated Estimate)",
                "body": (
                    f"Allocating ₹2,300/store-night adds ₹{per_order_overhead:,.2f}/order to night unit economics "
                    f"in the selected slice."
                ),
            }
        )

    return alerts, insights
