"""Validation tests for Zippto Night Owl Intelligence Platform (all pages, smart search, filters, workspace)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from dashboard.app import PAGES, TOP_NAV_ITEMS, _resolve_smart_search
from dashboard.data_service import (
    LAUNCH_DATE,
    apply_filters,
    compute_city_scorecard,
    compute_command_center_metrics,
    generate_command_center_alerts_and_insights,
)


def test_apply_filters_and_city_scorecard_synthetic():
    delivered = pd.DataFrame(
        [
            {
                "order_id": "O1",
                "customer_id": "C1",
                "store_id": "S1",
                "city": "Bengaluru",
                "order_date": pd.Timestamp("2026-09-28").date(),
                "order_month": "2026-09",
                "order_week": 40,
                "day_of_week": "Monday",
                "day_type": "Weekday",
                "is_night": True,
                "gmv": 400.0,
                "discount": 0.0,
                "delivery_fee": 25.0,
                "on_time": True,
                "delivery_perf": "On-Time",
                "experiment_group": "control",
                "rider_cost": 58.0,
                "packaging_cost": 7.0,
                "net_revenue": 0.22 * 400.0 + 25.0,
                "refund_gmv": -100.0,
            },
            {
                "order_id": "O2",
                "customer_id": "C2",
                "store_id": "S2",
                "city": "Hyderabad",
                "order_date": pd.Timestamp("2026-10-03").date(),
                "order_month": "2026-10",
                "order_week": 40,
                "day_of_week": "Saturday",
                "day_type": "Weekend",
                "is_night": False,
                "gmv": 600.0,
                "discount": 0.0,
                "delivery_fee": 15.0,
                "on_time": False,
                "delivery_perf": "Late",
                "experiment_group": "free_delivery",
                "rider_cost": 34.0,
                "packaging_cost": 7.0,
                "net_revenue": 0.22 * 600.0 + 15.0,
                "refund_gmv": 0.0,
            },
        ]
    )
    stores = pd.DataFrame(
        [
            {"store_id": "S1", "city": "Bengaluru", "night_enabled": True},
            {"store_id": "S2", "city": "Hyderabad", "night_enabled": True},
        ]
    )
    cost_sheet = {"night_store_cost_per_store_per_night_inr": 2300.0}

    filtered = apply_filters(
        delivered=delivered,
        cities=["Bengaluru", "Hyderabad"],
        start_date=LAUNCH_DATE,
        end_date=pd.Timestamp("2026-10-03").date(),
        months=[],
        weeks=[],
        days_of_week=[],
        day_type="Weekend",
        segment="All",
        delivery_perf="Late",
        exp_groups=["free_delivery"],
    )
    assert list(filtered["order_id"]) == ["O2"]

    scorecard = compute_city_scorecard(
        delivered, stores, cost_sheet, ["Bengaluru", "Hyderabad"], LAUNCH_DATE, pd.Timestamp("2026-09-28").date()
    )
    blr = scorecard.loc[scorecard["city"] == "Bengaluru"].iloc[0]
    assert blr["night_orders"] == 1
    assert blr["net_gmv_inr"] == pytest.approx(300.0)
    assert blr["refund_rate_pct"] == pytest.approx(25.0)

    cmd = compute_command_center_metrics(
        delivered, stores, cost_sheet, ["Bengaluru", "Hyderabad"], LAUNCH_DATE, pd.Timestamp("2026-09-28").date()
    )
    assert cmd["total_orders"] == 2
    assert cmd["gross_gmv_inr"] == pytest.approx(1000.0)
    assert cmd["net_gmv_inr"] == pytest.approx(900.0)
    assert cmd["aov_inr"] == pytest.approx(500.0)
    assert cmd["on_time_pct"] == pytest.approx(50.0)
    assert cmd["allocated_night_store_cost_inr"] == pytest.approx(4600.0)
    assert len(cmd["daily_trend"]) == 2
    assert len(cmd["night_vs_day"]) == 2

    exp_weekly = pd.DataFrame([{"experiment_week": 8, "pct_lift": -0.03}])
    alerts, insights = generate_command_center_alerts_and_insights(cmd, scorecard, exp_weekly)
    assert len(alerts) >= 2
    assert len(insights) >= 2


def test_smart_search_resolution():
    cities = ["Bengaluru", "Gurugram", "Hyderabad", "Mumbai"]
    answers = pd.DataFrame(
        [
            {"question_number": 9, "metric_name": "Refund rate since launch", "final_value": "Night: 2.72% | Day: 1.81%", "unit": "% of GMV"}
        ]
    )
    res_city = _resolve_smart_search("Show Hyderabad night profitability", cities, answers)
    assert res_city["kind"] == "navigation"
    assert res_city["target_page"] == "City Explorer"
    assert res_city["cities"] == ["Hyderabad"]

    res_cmp = _resolve_smart_search("Compare Bengaluru and Mumbai", cities, answers)
    assert res_cmp["kind"] == "navigation"
    assert res_cmp["cities"] == ["Bengaluru", "Mumbai"]

    res_exp = _resolve_smart_search("Show weekly experiment lift", cities, answers)
    assert res_exp["target_page"] == "Experiments"

    res_q = _resolve_smart_search("refund rate", cities, answers)
    assert res_q["kind"] == "question"


def test_dashboard_all_pages_and_interactions():
    app_path = Path(__file__).resolve().parent.parent / "dashboard" / "app.py"
    at = AppTest.from_file(app_path, default_timeout=45)
    at.run()
    assert not at.exception, f"Initial load exception: {at.exception}"

    # Verify Home Command Center renders charts on initial load
    assert len(at.get("plotly_chart")) >= 2

    # Verify sidebar is NOT used for primary navigation (no 'Navigation' radio in sidebar)
    assert all(r.label != "Navigation" for r in at.sidebar.radio)

    # Click every primary top-navigation destination
    for page_name, _ in TOP_NAV_ITEMS:
        at.button(key=f"topnav_{page_name}").click().run()
        assert not at.exception, f"Exception on top-nav page {page_name}: {at.exception}"
        assert at.session_state["nav_page"] == page_name

    # Test top-right theme toggle & settings button
    initial_theme = at.session_state["pref_theme"]
    at.button(key="top_theme_toggle").click().run()
    assert at.session_state["pref_theme"] != initial_theme
    at.button(key="top_settings_btn").click().run()
    assert at.session_state["nav_page"] == "Settings & Help"
    assert not at.exception

    # Test mobile/secondary menu destinations
    for sec in ["Business Opportunities", "Business Questions"]:
        at.button(key=f"mob_{sec}").click().run()
        assert at.session_state["nav_page"] == sec
        assert not at.exception

    # Test Global Explorer map rendering
    at.button(key="topnav_Global Explorer").click().run()
    assert not at.exception
    assert len(at.get("plotly_chart")) >= 1

    # Test Business Questions search
    at.button(key="mob_Business Questions").click().run()
    at.text_input[0].set_value("Hyderabad").run()
    assert not at.exception

    # Test sidebar contextual filter & Reset All Filters
    at.sidebar.multiselect[0].select("Bengaluru").run()
    assert not at.exception
    at.sidebar.button[0].click().run()
    assert not at.exception
    at.button(key="btn_reset_all_filters").click().run()
    assert not at.exception
