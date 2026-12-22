"""Tests for Stage 07 Profitability Simulator & What-If Studio."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from dashboard.profitability_simulator import (
    build_night_baseline,
    compute_break_even_curve,
    compute_sensitivity_analysis,
    simulate_scenario,
)


def test_baseline_matches_stage_02_night_economics():
    root = Path(__file__).resolve().parent.parent
    ue_summary = pd.read_csv(root / "reports" / "unit_economics.csv")
    cost_sheet = json.loads((root / "data" / "raw" / "cost_sheet.json").read_text(encoding="utf-8"))
    val = json.loads((root / "reports" / "analytics_validation.json").read_text(encoding="utf-8"))

    base = build_night_baseline(ue_summary, cost_sheet, val["unit_economics_reconciliation"])
    res = simulate_scenario(**base)
    assert res["record_type"] == "Actual Historical Result"
    assert res["fixed_night_store_overhead_total_inr"] == pytest.approx(2060800.0)
    assert res["cm_per_order_inr"] == pytest.approx(-21.52, abs=0.05)


def test_scenario_calculations_and_edge_cases():
    # Profitable scenario: AOV=550, fee=25, disc=10, margin=22% => net_rev = 0.22*540 + 25 = 143.80
    # var_cost = 58 + 7 = 65 => var_margin = 78.80; overhead = 2300 * 16 * 56 = 2,060,800
    # break_even = ceil(2060800 / 78.80) = 26,153
    res = simulate_scenario(
        scenario_name="Turnaround",
        aov_inr=550.0,
        delivery_fee_inr=25.0,
        discount_per_order_inr=10.0,
        rider_cost_per_order_inr=58.0,
        packaging_cost_per_order_inr=7.0,
        gross_margin_pct=22.0,
        night_store_cost_per_store_night_inr=2300.0,
        night_enabled_stores=16,
        nights_count=56,
        expected_orders=30000,
    )
    assert res["record_type"] == "Hypothetical Projection"
    assert res["net_revenue_per_order_inr"] == pytest.approx(143.80)
    assert res["variable_cost_per_order_inr"] == pytest.approx(65.0)
    assert res["variable_margin_per_order_inr"] == pytest.approx(78.80)
    assert res["break_even_orders"] == 26153
    assert res["total_projected_cm_inr"] > 0
    assert res["required_margin_improvement_per_order_inr"] == 0.0

    # Edge case: 0 expected orders
    zero_ord = simulate_scenario("Zero", 500, 15, 0, 58, 7, 22, 2300, 16, 56, 0)
    assert zero_ord["cm_per_order_inr"] is None
    assert zero_ord["total_projected_cm_inr"] == pytest.approx(-2060800.0)

    # Edge case: negative variable margin (cannot break even)
    neg_vm = simulate_scenario("NegVM", 100, 0, 0, 80, 10, 10, 2300, 16, 56, 1000)
    assert neg_vm["break_even_orders"] is None


def test_break_even_curve_and_sensitivity_analysis():
    params = {
        "scenario_name": "Test",
        "aov_inr": 475.08,
        "delivery_fee_inr": 11.58,
        "discount_per_order_inr": 10.84,
        "rider_cost_per_order_inr": 58.0,
        "packaging_cost_per_order_inr": 7.0,
        "gross_margin_pct": 22.0,
        "night_store_cost_per_store_night_inr": 2300.0,
        "night_enabled_stores": 16,
        "nights_count": 56,
        "expected_orders": 29343,
    }
    be_df = compute_break_even_curve(params)
    assert not be_df.empty
    assert (be_df["order_volume"].diff().dropna() > 0).all()

    sens_df, expl = compute_sensitivity_analysis(params)
    assert len(sens_df) == 7
    assert "largest single-lever impact" in expl


def test_simulator_ui_in_apptest():
    app_path = Path(__file__).resolve().parent.parent / "dashboard" / "app.py"
    at = AppTest.from_file(app_path, default_timeout=45)
    at.run()
    at.button(key="topnav_Unit Economics").click().run()
    assert not at.exception
    assert len(at.get("plotly_chart")) >= 5
    at.button(key="btn_save_scenario").click().run()
    assert not at.exception
    assert len(at.session_state["saved_scenarios"]) == 1
