"""Historical rider productivity and night capacity planning."""
from __future__ import annotations

import math
import pandas as pd


def build_rider_productivity(orders: pd.DataFrame) -> pd.DataFrame:
    required = {"created_at_ist", "is_night", "city", "rider_id"}
    missing = required.difference(orders.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    data = orders.copy()
    timestamps = pd.to_datetime(
        data["created_at_ist"], errors="coerce", utc=True
    ).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)

    data["date"] = timestamps.dt.normalize()
    is_night = data["is_night"].astype(str).str.lower().isin(
        ["true", "1", "yes"]
    )
    data["city"] = data["city"].astype("string").str.strip()
    data["rider_id"] = data["rider_id"].astype("string").str.strip()

    data = data[
        is_night
        & data["date"].notna()
        & data["city"].notna()
        & data["city"].ne("")
        & data["rider_id"].notna()
        & data["rider_id"].ne("")
    ].copy()

    if data.empty:
        raise ValueError("No valid night orders with rider IDs found.")

    city_daily = (
        data.groupby(["city", "date"])
        .agg(
            night_orders=("rider_id", "size"),
            active_riders=("rider_id", "nunique"),
        )
        .reset_index()
    )
    city_daily["orders_per_rider"] = (
        city_daily["night_orders"] / city_daily["active_riders"]
    )

    city_summary = (
        city_daily.groupby("city")
        .agg(
            observed_nights=("date", "nunique"),
            median_orders_per_rider=("orders_per_rider", "median"),
            mean_orders_per_rider=("orders_per_rider", "mean"),
            median_active_riders=("active_riders", "median"),
        )
        .reset_index()
    )

    overall_daily = (
        data.groupby("date")
        .agg(
            night_orders=("rider_id", "size"),
            active_riders=("rider_id", "nunique"),
        )
    )
    overall_daily["orders_per_rider"] = (
        overall_daily["night_orders"] / overall_daily["active_riders"]
    )

    overall = pd.DataFrame([{
        "city": "All Cities",
        "observed_nights": len(overall_daily),
        "median_orders_per_rider": overall_daily["orders_per_rider"].median(),
        "mean_orders_per_rider": overall_daily["orders_per_rider"].mean(),
        "median_active_riders": overall_daily["active_riders"].median(),
    }])

    return pd.concat(
        [overall, city_summary], ignore_index=True
    ).sort_values("city").reset_index(drop=True)


def estimate_required_riders(
    forecast: pd.DataFrame,
    productivity: pd.DataFrame,
    safety_buffer: float = 0.15,
) -> pd.DataFrame:
    required_forecast = {"date", "predicted_orders", "scope"}
    missing = required_forecast.difference(forecast.columns)
    if missing:
        raise ValueError(f"Forecast missing required columns: {sorted(missing)}")

    if not 0 <= safety_buffer <= 1:
        raise ValueError("Safety buffer must be between 0 and 1.")

    required_productivity = {"city", "median_orders_per_rider"}
    missing = required_productivity.difference(productivity.columns)
    if missing:
        raise ValueError(
            f"Productivity missing required columns: {sorted(missing)}"
        )

    plan = forecast.copy()
    plan["scope"] = plan["scope"].fillna("All Cities")

    plan = plan.merge(
        productivity[["city", "median_orders_per_rider"]],
        left_on="scope",
        right_on="city",
        how="left",
        validate="many_to_one",
    )

    if plan["median_orders_per_rider"].isna().any():
        unknown = sorted(
            plan.loc[
                plan["median_orders_per_rider"].isna(), "scope"
            ].unique()
        )
        raise ValueError(f"No historical rider productivity for: {unknown}")

    if (
        plan["predicted_orders"].isna().any()
        or (plan["predicted_orders"] < 0).any()
    ):
        raise ValueError("Predicted orders must be valid non-negative values.")

    plan["effective_orders_per_rider"] = (
        plan["median_orders_per_rider"] * (1 - safety_buffer)
    )
    plan["required_riders"] = plan.apply(
        lambda row: math.ceil(
            row["predicted_orders"] / row["effective_orders_per_rider"]
        ),
        axis=1,
    )
    plan["safety_buffer_pct"] = safety_buffer * 100

    return plan.drop(columns=["city"]).reset_index(drop=True)
