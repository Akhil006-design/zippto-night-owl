"""Tests for Stage 02 experiment analysis."""
from __future__ import annotations

import pandas as pd
import pytest

from src.experiment_analysis import analyze_experiment


def test_experiment_denominator_and_lift_formula():
    # 4 control users (2 orders total => 0.50/user), 4 treatment users (3 orders total => 0.75/user)
    # Lift = ((0.75 - 0.50) / 0.50) * 100 = +50.00%
    # Pre-launch order O0 and day order O4 must be excluded.
    assignment = pd.DataFrame(
        [
            {"customer_id": "C1", "experiment_group": "control", "assigned_at": "2026-09-28"},
            {"customer_id": "C2", "experiment_group": "control", "assigned_at": "2026-09-28"},
            {"customer_id": "C3", "experiment_group": "control", "assigned_at": "2026-09-28"},
            {"customer_id": "C4", "experiment_group": "control", "assigned_at": "2026-09-28"},
            {"customer_id": "T1", "experiment_group": "free_delivery", "assigned_at": "2026-09-28"},
            {"customer_id": "T2", "experiment_group": "free_delivery", "assigned_at": "2026-09-28"},
            {"customer_id": "T3", "experiment_group": "free_delivery", "assigned_at": "2026-09-28"},
            {"customer_id": "T4", "experiment_group": "free_delivery", "assigned_at": "2026-09-28"},
        ]
    )
    delivered = pd.DataFrame(
        [
            {"order_id": "O0", "customer_id": "C1", "created_at_ist": "2026-09-27T01:00:00+05:30", "is_night": True},
            {"order_id": "O1", "customer_id": "C1", "created_at_ist": "2026-09-28T01:00:00+05:30", "is_night": True},
            {"order_id": "O2", "customer_id": "C1", "created_at_ist": "2026-09-29T02:00:00+05:30", "is_night": True},
            {"order_id": "O3", "customer_id": "C2", "created_at_ist": "2026-09-28T15:00:00+05:30", "is_night": False},
            {"order_id": "O4", "customer_id": "T1", "created_at_ist": "2026-09-28T00:30:00+05:30", "is_night": True},
            {"order_id": "O5", "customer_id": "T2", "created_at_ist": "2026-10-05T03:00:00+05:30", "is_night": True},
            {"order_id": "O6", "customer_id": "T2", "created_at_ist": "2026-10-06T03:00:00+05:30", "is_night": True},
        ]
    )

    summary_df, weekly_df, meta = analyze_experiment(delivered, assignment)
    assert meta["control_assigned_users"] == 4
    assert meta["free_delivery_assigned_users"] == 4
    assert meta["control_night_orders"] == 2
    assert meta["free_delivery_night_orders"] == 3
    assert meta["control_rate"] == pytest.approx(0.5)
    assert meta["free_delivery_rate"] == pytest.approx(0.75)
    assert meta["pct_lift"] == pytest.approx(50.0)
    assert len(summary_df) == 2
    assert len(weekly_df) == 2
