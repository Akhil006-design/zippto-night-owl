"""Tests for Stage 02 unit economics calculations."""
from __future__ import annotations

import pandas as pd
import pytest

from src.unit_economics import compute_unit_economics


def test_unit_economics_rider_packaging_and_zero_order_store_nights():
    # 2 night-enabled stores (S1, S2), 2 nights (2026-09-28 and 2026-09-29) => 4 store-nights total
    # Only S1 has 2 night orders on 2026-09-28; S2 has 0 orders on both nights; S1 has 0 on 2026-09-29
    # => 3 zero-order store-nights!
    delivered = pd.DataFrame(
        [
            {
                "order_id": "O1",
                "store_id": "S1",
                "city": "Bengaluru",
                "created_at_ist": "2026-09-28T01:00:00+05:30",
                "is_night": True,
                "gmv": 500.0,
                "discount": 100.0,
                "delivery_fee": 25.0,
            },
            {
                "order_id": "O2",
                "store_id": "S1",
                "city": "Bengaluru",
                "created_at_ist": "2026-09-28T02:00:00+05:30",
                "is_night": True,
                "gmv": 500.0,
                "discount": 0.0,
                "delivery_fee": 25.0,
            },
            {
                "order_id": "O3",
                "store_id": "S1",
                "city": "Bengaluru",
                "created_at_ist": "2026-09-29T12:00:00+05:30",
                "is_night": False,
                "gmv": 300.0,
                "discount": 0.0,
                "delivery_fee": 15.0,
            },
        ]
    )
    stores = pd.DataFrame(
        [
            {"store_id": "S1", "city": "Bengaluru", "night_enabled": True},
            {"store_id": "S2", "city": "Mumbai", "night_enabled": True},
            {"store_id": "S3", "city": "Bengaluru", "night_enabled": False},
        ]
    )
    rider_costs = pd.DataFrame(
        [{"hour": h, "rider_cost_per_order": 58.0 if h < 4 else 34.0} for h in range(24)]
    )
    cost_sheet = {
        "gross_margin_on_goods": 0.22,
        "packaging_cost_per_order": 7.0,
        "night_store_cost_per_store_per_night_inr": 2300.0,
    }

    summary_df, _, rec = compute_unit_economics(delivered, stores, rider_costs, cost_sheet)

    assert rec["total_applicable_store_nights"] == 4
    assert rec["active_store_nights_with_orders"] == 1
    assert rec["zero_order_store_nights"] == 3
    assert rec["allocated_order_store_cost_inr"] == 2300.0
    assert rec["zero_order_store_cost_inr"] == 6900.0
    assert rec["total_night_store_cost_inr"] == 9200.0
    assert rec["reconciliation_difference_inr"] == 0.0

    night = summary_df.loc[summary_df["segment"] == "Night"].iloc[0]
    # Net rev = 0.22*(400) + 25 + 0.22*(500) + 25 = 88 + 25 + 110 + 25 = 248
    assert night["net_revenue_inr"] == pytest.approx(248.0)
    assert night["rider_costs_inr"] == pytest.approx(116.0)
    assert night["packaging_costs_inr"] == pytest.approx(14.0)
    assert night["night_store_costs_total_inr"] == pytest.approx(9200.0)
    assert night["contribution_margin_inr"] == pytest.approx(248.0 - 116.0 - 14.0 - 9200.0)
    assert night["contribution_margin_per_order_inr"] == pytest.approx((248.0 - 116.0 - 14.0 - 9200.0) / 2.0)

    day = summary_df.loc[summary_df["segment"] == "Day"].iloc[0]
    # Day net rev = 0.22*300 + 15 = 81; rider=34; pkg=7; store=0 => CM = 40
    assert day["net_revenue_inr"] == pytest.approx(81.0)
    assert day["contribution_margin_inr"] == pytest.approx(40.0)
    assert day["contribution_margin_per_order_inr"] == pytest.approx(40.0)
