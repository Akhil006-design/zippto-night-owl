import pandas as pd
import pytest

from src.capacity_planning import (
    build_rider_productivity,
    estimate_required_riders,
)


def make_orders():
    rows = []

    for city, riders in [
        ("Bengaluru", ["R1", "R2"]),
        ("Mumbai", ["R3", "R4"]),
    ]:
        for rider in riders:
            for _ in range(3):
                rows.append({
                    "created_at_ist": "2026-10-01T01:00:00+05:30",
                    "is_night": True,
                    "city": city,
                    "rider_id": rider,
                })

    return pd.DataFrame(rows)


def test_city_productivity_is_calculated():
    productivity = build_rider_productivity(make_orders())

    bengaluru = productivity[
        productivity["city"] == "Bengaluru"
    ].iloc[0]

    assert bengaluru["median_orders_per_rider"] == 3
    assert bengaluru["observed_nights"] == 1


def test_overall_productivity_is_available():
    productivity = build_rider_productivity(make_orders())

    overall = productivity[
        productivity["city"] == "All Cities"
    ].iloc[0]

    assert overall["median_orders_per_rider"] == 3


def test_required_riders_include_safety_buffer():
    forecast = pd.DataFrame({
        "date": [pd.Timestamp("2026-10-02")],
        "predicted_orders": [100],
        "scope": ["Bengaluru"],
    })

    productivity = build_rider_productivity(make_orders())
    result = estimate_required_riders(forecast, productivity)

    assert result.iloc[0]["required_riders"] == 40


def test_unknown_city_is_rejected():
    forecast = pd.DataFrame({
        "date": [pd.Timestamp("2026-10-02")],
        "predicted_orders": [100],
        "scope": ["Hyderabad"],
    })

    productivity = build_rider_productivity(make_orders())

    with pytest.raises(ValueError):
        estimate_required_riders(forecast, productivity)


def test_invalid_safety_buffer_is_rejected():
    forecast = pd.DataFrame({
        "date": [pd.Timestamp("2026-10-02")],
        "predicted_orders": [100],
        "scope": ["Bengaluru"],
    })

    productivity = build_rider_productivity(make_orders())

    with pytest.raises(ValueError):
        estimate_required_riders(
            forecast, productivity, safety_buffer=1.5
        )
