"""Tests for Stage 02 business analytics calculations."""
from __future__ import annotations

import pandas as pd
import pytest

from src.analytics import compute_business_answers


def _sample_inputs():
    delivered = pd.DataFrame(
        [
            # Pre-launch (should be excluded from since-launch metrics, included in Q1)
            {
                "order_id": "O0",
                "customer_id": "C1",
                "store_id": "S1",
                "rider_id": "R1",
                "city": "Bengaluru",
                "created_at_ist": "2026-09-27T23:59:59+05:30",
                "is_night": False,
                "gmv": 500.0,
                "discount": 0.0,
                "delivery_fee": 15.0,
                "promised_minutes": 10,
                "delivered_minutes": 9.0,
            },
            # Post-launch Night (on-time)
            {
                "order_id": "O1",
                "customer_id": "C1",
                "store_id": "S1",
                "rider_id": "R1",
                "city": "Bengaluru",
                "created_at_ist": "2026-09-28T00:30:00+05:30",
                "is_night": True,
                "gmv": 200.0,
                "discount": 0.0,
                "delivery_fee": 25.0,
                "promised_minutes": 15,
                "delivered_minutes": 12.0,
            },
            # Post-launch Night (late, same customer C1 -> repeat customer)
            {
                "order_id": "O2",
                "customer_id": "C1",
                "store_id": "S1",
                "rider_id": "R1",
                "city": "Bengaluru",
                "created_at_ist": "2026-09-28T03:59:00+05:30",
                "is_night": True,
                "gmv": 400.0,
                "discount": 0.0,
                "delivery_fee": 25.0,
                "promised_minutes": 15,
                "delivered_minutes": 20.0,
            },
            # Post-launch Night (C2 -> 1 night order)
            {
                "order_id": "O3",
                "customer_id": "C2",
                "store_id": "S2",
                "rider_id": "R2",
                "city": "Mumbai",
                "created_at_ist": "2026-09-28T01:00:00+05:30",
                "is_night": True,
                "gmv": 300.0,
                "discount": 0.0,
                "delivery_fee": 0.0,
                "promised_minutes": 15,
                "delivered_minutes": 15.0,
            },
            # Post-launch Day (on-time)
            {
                "order_id": "O4",
                "customer_id": "C3",
                "store_id": "S1",
                "rider_id": "R1",
                "city": "Bengaluru",
                "created_at_ist": "2026-09-28T04:00:00+05:30",
                "is_night": False,
                "gmv": 100.0,
                "discount": 0.0,
                "delivery_fee": 15.0,
                "promised_minutes": 10,
                "delivered_minutes": 8.0,
            },
        ]
    )
    refunds = pd.DataFrame(
        [
            # Refund for O1 (night) processed during day hours -> must link to O1's night flag
            {
                "order_id": "O1-R",
                "parent_order_id": "O1",
                "city": "Bengaluru",
                "created_at_ist": "2026-09-28T14:00:00+05:30",
                "is_night": False,
                "gmv": -100.0,
            },
            # Refund for pre-launch O0 -> excluded from since-launch net GMV & refund rate
            {
                "order_id": "O0-R",
                "parent_order_id": "O0",
                "city": "Bengaluru",
                "created_at_ist": "2026-09-28T10:00:00+05:30",
                "is_night": False,
                "gmv": -500.0,
            },
        ]
    )
    stores = pd.DataFrame(
        [
            {"store_id": "S1", "city": "Bengaluru", "night_enabled": True},
            {"store_id": "S2", "city": "Mumbai", "night_enabled": True},
        ]
    )
    rider_costs = pd.DataFrame(
        [{"hour": h, "rider_cost_per_order": 58.0 if h < 4 else 42.0} for h in range(24)]
    )
    cost_sheet = {
        "gross_margin_on_goods": 0.22,
        "packaging_cost_per_order": 7.0,
        "night_store_cost_per_store_per_night_inr": 2300.0,
    }
    assignment = pd.DataFrame(
        [
            {"customer_id": "C1", "experiment_group": "control", "assigned_at": "2026-09-28"},
            {"customer_id": "C2", "experiment_group": "free_delivery", "assigned_at": "2026-09-28"},
            {"customer_id": "C3", "experiment_group": "control", "assigned_at": "2026-09-28"},
            {"customer_id": "C4", "experiment_group": "free_delivery", "assigned_at": "2026-09-28"},
        ]
    )
    dq_report = {
        "duplicate_order_rows_removed": 5,
        "raw_utc_timestamp_rows_legacy_pos": 10,
    }
    return delivered, refunds, stores, rider_costs, cost_sheet, assignment, dq_report


def test_business_answers_synthetic():
    delivered, refunds, stores, rider_costs, cost_sheet, assignment, dq_report = _sample_inputs()
    answers_df, _ = compute_business_answers(
        delivered, refunds, stores, rider_costs, cost_sheet, assignment, dq_report
    )
    ans = dict(zip(answers_df["question_number"], answers_df["final_value"]))

    # Q1: all 5 delivered orders (including pre-launch O0)
    assert ans[1] == "5"
    # Q2: Bengaluru = 200+400+100 - 100 = 600; Mumbai = 300 (O0-R excluded because O0 is pre-launch)
    assert "1. Bengaluru: INR 600.00" in ans[2]
    assert "2. Mumbai: INR 300.00" in ans[2]
    # Q3: 3 night / 4 since launch = 75.00%
    assert ans[3] == "75.00%"
    # Q4: Night AOV = (200+400+300)/3 = 300.00; Day AOV = 100.00
    assert ans[4] == "Night: INR 300.00 | Day: INR 100.00"
    # Q5: Night on-time = 2/3 = 66.67%; Day on-time = 1/1 = 100.00%
    assert ans[5] == "Night: 66.67% | Day: 100.00%"
    # Q8: Night repeat rate = 1 repeat (C1) / 2 night customers (C1, C2) = 50.00%
    assert ans[8] == "50.00%"
    # Q9: Night refund rate = 100 / 900 = 11.11%; Day = 0 / 100 = 0.00%
    assert ans[9] == "Night: 11.11% | Day: 0.00%"
    assert ans[10] == "5"
    assert ans[11] == "10"
