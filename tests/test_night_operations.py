"""Tests for Stage 06 Night Operations Intelligence module."""
from __future__ import annotations

import pandas as pd
import pytest

from dashboard.night_operations import compute_night_operations_metrics, load_cancelled_orders


def _synthetic_delivered() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "order_id": "O1",
                "city": "Hyderabad",
                "order_date": pd.Timestamp("2026-10-01").date(),
                "day_of_week": "Thursday",
                "order_hour": 1,
                "is_night": True,
                "segment": "Night",
                "promised_minutes": 15,
                "delivered_minutes": 22.0,
                "on_time": False,
                "gmv": 400.0,
                "refund_gmv": -100.0,
            },
            {
                "order_id": "O2",
                "city": "Hyderabad",
                "order_date": pd.Timestamp("2026-10-01").date(),
                "day_of_week": "Thursday",
                "order_hour": 1,
                "is_night": True,
                "segment": "Night",
                "promised_minutes": 15,
                "delivered_minutes": 12.0,
                "on_time": True,
                "gmv": 600.0,
                "refund_gmv": 0.0,
            },
            {
                "order_id": "O3",
                "city": "Bengaluru",
                "order_date": pd.Timestamp("2026-10-02").date(),
                "day_of_week": "Friday",
                "order_hour": 19,
                "is_night": False,
                "segment": "Day",
                "promised_minutes": 10,
                "delivered_minutes": 9.0,
                "on_time": True,
                "gmv": 500.0,
                "refund_gmv": 0.0,
            },
        ]
    )


def test_night_operations_metrics_and_hotspots():
    df = _synthetic_delivered()
    cancelled = pd.DataFrame(
        [
            {
                "order_id": "C1",
                "city": "Hyderabad",
                "order_date": pd.Timestamp("2026-10-01").date(),
                "order_hour": 1,
                "is_night": True,
                "day_of_week": "Thursday",
            }
        ]
    )
    ops = compute_night_operations_metrics(
        df,
        cancelled_df=cancelled,
        cities=["Hyderabad", "Bengaluru"],
        start_date=pd.Timestamp("2026-10-01").date(),
        end_date=pd.Timestamp("2026-10-02").date(),
        segment="All",
    )
    assert ops["total_delivered"] == 3
    assert len(ops["hourly_24h"]) == 24
    assert ops["peak_hour_overall"] == 1
    assert ops["peak_hour_night"] == 1
    assert not ops["heatmap"].empty
    assert not ops["night_city_hours"].empty

    rc = ops["refund_cancel_by_city"].set_index("city")
    assert rc.loc["Hyderabad", "refund_rate_pct"] == pytest.approx(10.0)
    assert rc.loc["Hyderabad", "cancelled_orders"] == 1
    assert rc.loc["Hyderabad", "cancellation_rate_pct"] == pytest.approx(1 / 3 * 100.0)
    assert len(ops["hotspots"]) >= 2
    assert len(ops["recommendations"]) >= 1


def test_unavailable_cancellations_distinguished_from_zero():
    df = _synthetic_delivered()
    ops = compute_night_operations_metrics(df, cancelled_df=None)
    assert ops["refund_cancel_by_city"]["cancelled_orders"].isna().all()
    assert ops["refund_cancel_by_city"]["cancellation_rate_pct"].isna().all()


def test_load_cancelled_orders_matches_stage_01_count():
    canc = load_cancelled_orders()
    assert len(canc) == 8661
    assert set(canc["city"].unique()) == {"Bengaluru", "Gurugram", "Hyderabad", "Mumbai"}
