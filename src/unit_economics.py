"""Unit economics calculation for Zippto Night Owl (Stage 02)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pandas as pd

LAUNCH_TS = pd.Timestamp("2026-09-28 00:00:00+05:30")
IST = "Asia/Kolkata"


def load_unit_economics_inputs(raw_dir: Path, processed_dir: Path) -> dict[str, Any]:
    """Load delivered orders and cost/store inputs without modifying raw data."""
    delivered = pd.read_csv(
        processed_dir / "orders_delivered.csv",
        usecols=[
            "order_id",
            "store_id",
            "city",
            "created_at_ist",
            "is_night",
            "gmv",
            "discount",
            "delivery_fee",
        ],
    )
    stores = pd.read_csv(raw_dir / "stores.csv")
    rider_costs = pd.read_csv(raw_dir / "cost_rider_by_hour.csv")
    with (raw_dir / "cost_sheet.json").open(encoding="utf-8") as f:
        cost_sheet = json.load(f)
    return {
        "delivered": delivered,
        "stores": stores,
        "rider_costs": rider_costs,
        "cost_sheet": cost_sheet,
    }


def compute_unit_economics(
    delivered: pd.DataFrame,
    stores: pd.DataFrame,
    rider_costs: pd.DataFrame,
    cost_sheet: dict[str, Any],
    launch_ts: pd.Timestamp = LAUNCH_TS,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Compute night vs day and city-level night unit economics since launch."""
    df = delivered.copy()
    df["created_at_ist_dt"] = pd.to_datetime(df["created_at_ist"]).dt.tz_convert(IST)
    df = df.loc[df["created_at_ist_dt"] >= launch_ts].copy()
    if df.empty:
        raise ValueError("No delivered orders found on or after launch date.")

    df["order_date"] = df["created_at_ist_dt"].dt.date
    df["order_hour"] = df["created_at_ist_dt"].dt.hour
    df["is_night"] = df["is_night"].astype(bool)

    # Lookup hourly rider cost from cost_rider_by_hour.csv
    rider_map = dict(zip(rider_costs["hour"].astype(int), rider_costs["rider_cost_per_order"].astype(float)))
    df["rider_cost"] = df["order_hour"].map(rider_map)
    if df["rider_cost"].isna().any():
        missing_hours = sorted(df.loc[df["rider_cost"].isna(), "order_hour"].unique().tolist())
        raise ValueError(f"Missing rider cost for hours: {missing_hours}")

    gross_margin = float(cost_sheet["gross_margin_on_goods"])
    packaging_per_order = float(cost_sheet["packaging_cost_per_order"])
    night_store_cost_per_night = float(cost_sheet["night_store_cost_per_store_per_night_inr"])

    df["packaging_cost"] = packaging_per_order
    df["net_revenue"] = gross_margin * (df["gmv"] - df["discount"]) + df["delivery_fee"]

    # Build complete store-night grid for all night-enabled stores across all nights since launch
    min_date = launch_ts.tz_convert(IST).date()
    max_date = df["order_date"].max()
    all_nights = pd.date_range(min_date, max_date, freq="D").date

    night_stores = stores.loc[stores["night_enabled"].astype(bool), ["store_id", "city"]].copy()
    store_nights = night_stores.merge(pd.DataFrame({"order_date": all_nights}), how="cross")

    night_orders = df.loc[df["is_night"]].copy()
    sn_counts = (
        night_orders.groupby(["store_id", "order_date"], as_index=False)["order_id"]
        .count()
        .rename(columns={"order_id": "night_order_count"})
    )
    store_nights = store_nights.merge(sn_counts, on=["store_id", "order_date"], how="left")
    store_nights["night_order_count"] = store_nights["night_order_count"].fillna(0).astype(int)
    store_nights["store_night_cost"] = night_store_cost_per_night
    store_nights["is_zero_order_store_night"] = store_nights["night_order_count"] == 0

    # Per-order store cost allocation on active store-nights
    store_nights["per_order_store_cost"] = 0.0
    active_mask = store_nights["night_order_count"] > 0
    store_nights.loc[active_mask, "per_order_store_cost"] = (
        night_store_cost_per_night / store_nights.loc[active_mask, "night_order_count"]
    )

    df = df.merge(
        store_nights[["store_id", "order_date", "per_order_store_cost"]],
        on=["store_id", "order_date"],
        how="left",
    )
    df["allocated_night_store_cost"] = 0.0
    df.loc[df["is_night"], "allocated_night_store_cost"] = df.loc[
        df["is_night"], "per_order_store_cost"
    ].fillna(0.0)

    total_applicable_store_nights = int(len(store_nights))
    zero_order_store_nights = int(store_nights["is_zero_order_store_night"].sum())
    active_store_nights = total_applicable_store_nights - zero_order_store_nights
    total_night_store_cost = float(store_nights["store_night_cost"].sum())
    allocated_order_store_cost = float(df.loc[df["is_night"], "allocated_night_store_cost"].sum())
    zero_order_store_cost = float(
        store_nights.loc[store_nights["is_zero_order_store_night"], "store_night_cost"].sum()
    )

    # Reconcile store cost allocation
    reconciliation_diff = abs((allocated_order_store_cost + zero_order_store_cost) - total_night_store_cost)
    if reconciliation_diff > 1e-6:
        raise AssertionError(
            f"Store-night cost reconciliation failed: diff={reconciliation_diff}"
        )

    rows = []
    for segment, sub in [("Night", df.loc[df["is_night"]]), ("Day", df.loc[~df["is_night"]]), ("Total", df)]:
        orders_n = int(len(sub))
        gmv = float(sub["gmv"].sum())
        discount = float(sub["discount"].sum())
        delivery_fee = float(sub["delivery_fee"].sum())
        net_rev = float(sub["net_revenue"].sum())
        rider = float(sub["rider_cost"].sum())
        pkg = float(sub["packaging_cost"].sum())
        if segment == "Day":
            store_cost_total = 0.0
            store_cost_allocated = 0.0
            store_cost_zero_order = 0.0
        else:
            store_cost_total = total_night_store_cost
            store_cost_allocated = allocated_order_store_cost
            store_cost_zero_order = zero_order_store_cost
        cm = net_rev - rider - pkg - store_cost_total
        cm_per_order = cm / orders_n if orders_n > 0 else 0.0
        rows.append(
            {
                "segment": segment,
                "orders": orders_n,
                "gmv_inr": round(gmv, 2),
                "discounts_inr": round(discount, 2),
                "delivery_fees_inr": round(delivery_fee, 2),
                "net_revenue_inr": round(net_rev, 2),
                "rider_costs_inr": round(rider, 2),
                "packaging_costs_inr": round(pkg, 2),
                "night_store_cost_allocated_to_orders_inr": round(store_cost_allocated, 2),
                "night_store_cost_zero_order_nights_inr": round(store_cost_zero_order, 2),
                "night_store_costs_total_inr": round(store_cost_total, 2),
                "contribution_margin_inr": round(cm, 2),
                "contribution_margin_per_order_inr": round(cm_per_order, 2),
            }
        )
    summary_df = pd.DataFrame(rows)

    # City-level night unit economics (including zero-order store-nights per city)
    city_rows = []
    for city, c_orders in night_orders.groupby("city"):
        c_sn = store_nights.loc[store_nights["city"] == city]
        c_store_cost = float(c_sn["store_night_cost"].sum())
        c_zero_nights = int(c_sn["is_zero_order_store_night"].sum())
        c_n = int(len(c_orders))
        c_net_rev = float(c_orders["net_revenue"].sum())
        c_rider = float(c_orders["rider_cost"].sum())
        c_pkg = float(c_orders["packaging_cost"].sum())
        c_cm = c_net_rev - c_rider - c_pkg - c_store_cost
        city_rows.append(
            {
                "city": city,
                "night_orders": c_n,
                "night_enabled_stores": int(c_sn["store_id"].nunique()),
                "total_store_nights": int(len(c_sn)),
                "zero_order_store_nights": c_zero_nights,
                "net_revenue_inr": round(c_net_rev, 2),
                "rider_costs_inr": round(c_rider, 2),
                "packaging_costs_inr": round(c_pkg, 2),
                "night_store_costs_inr": round(c_store_cost, 2),
                "contribution_margin_inr": round(c_cm, 2),
                "contribution_margin_per_order_inr": round(c_cm / c_n, 2) if c_n > 0 else 0.0,
            }
        )
    city_night_df = pd.DataFrame(city_rows).sort_values("contribution_margin_per_order_inr")

    reconciliation = {
        "launch_date_ist": str(min_date),
        "max_order_date_ist": str(max_date),
        "nights_since_launch": int(len(all_nights)),
        "night_enabled_stores": int(len(night_stores)),
        "total_applicable_store_nights": total_applicable_store_nights,
        "active_store_nights_with_orders": active_store_nights,
        "zero_order_store_nights": zero_order_store_nights,
        "night_store_cost_per_store_per_night_inr": night_store_cost_per_night,
        "allocated_order_store_cost_inr": round(allocated_order_store_cost, 2),
        "zero_order_store_cost_inr": round(zero_order_store_cost, 2),
        "total_night_store_cost_inr": round(total_night_store_cost, 2),
        "reconciliation_difference_inr": round(reconciliation_diff, 6),
    }
    return summary_df, city_night_df, reconciliation


def run_unit_economics(raw_dir: Path, processed_dir: Path, report_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Run unit economics pipeline and write CSV outputs."""
    report_dir.mkdir(parents=True, exist_ok=True)
    inputs = load_unit_economics_inputs(raw_dir, processed_dir)
    summary_df, city_night_df, reconciliation = compute_unit_economics(
        inputs["delivered"],
        inputs["stores"],
        inputs["rider_costs"],
        inputs["cost_sheet"],
    )
    summary_df.to_csv(report_dir / "unit_economics.csv", index=False)
    city_night_df.to_csv(report_dir / "unit_economics_night_by_city.csv", index=False)
    return summary_df, city_night_df, reconciliation


def main() -> None:
    parser = argparse.ArgumentParser(description="Compute Zippto Night Owl unit economics")
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--processed-dir", type=Path, default=Path("data/processed"))
    parser.add_argument("--report-dir", type=Path, default=Path("reports"))
    args = parser.parse_args()
    summary_df, city_night_df, rec = run_unit_economics(args.raw_dir, args.processed_dir, args.report_dir)
    print("UNIT ECONOMICS COMPLETED")
    print(summary_df.to_string(index=False))
    print("\nNight by City:")
    print(city_night_df.to_string(index=False))
    print(f"\nStore-night reconciliation: {rec['total_applicable_store_nights']} store-nights "
          f"({rec['zero_order_store_nights']} zero-order), total=INR {rec['total_night_store_cost_inr']:,.2f}")


if __name__ == "__main__":
    main()
