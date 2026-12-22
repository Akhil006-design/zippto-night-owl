import pandas as pd
import pytest

from src.demand_forecasting import (
    build_daily_demand,
    forecast_night_demand,
    backtest_night_demand,
)


def make_orders(days=56):
    rows = []
    dates = pd.date_range("2026-09-28", periods=days, freq="D")

    for i, date in enumerate(dates):
        if i == 10:
            continue

        for city in ["Bengaluru", "Mumbai"]:
            for _ in range(2 + (i % 3)):
                rows.append({
                    "created_at_ist": f"{date.date()}T01:00:00+05:30",
                    "is_night": True,
                    "city": city,
                })

        rows.append({
            "created_at_ist": f"{date.date()}T14:00:00+05:30",
            "is_night": False,
            "city": "Bengaluru",
        })

    return pd.DataFrame(rows)


def test_daily_demand_filters_night_and_fills_missing_dates():
    orders = make_orders()
    daily = build_daily_demand(orders)

    assert len(daily) == 56
    assert daily.iloc[10] == 0
    assert daily.sum() == orders["is_night"].sum() - 0


def test_city_filter_returns_only_selected_city():
    orders = make_orders()
    daily = build_daily_demand(orders, city="Bengaluru")

    assert len(daily) == 56
    assert daily.sum() > 0
    assert daily.sum() < build_daily_demand(orders).sum()


def test_forecast_returns_requested_horizon():
    orders = make_orders()
    forecast = forecast_night_demand(orders, horizon=14)

    assert len(forecast) == 14
    assert forecast["predicted_orders"].ge(0).all()
    assert forecast["lower_80"].le(forecast["predicted_orders"]).all()
    assert forecast["upper_80"].ge(forecast["predicted_orders"]).all()
    assert forecast["scope"].eq("All Cities").all()


def test_backtest_returns_valid_metrics():
    orders = make_orders()
    results, metrics = backtest_night_demand(orders, test_days=14)

    assert len(results) == 14
    assert metrics["observations"] == 14
    assert metrics["mae"] >= 0
    assert metrics["rmse"] >= 0
    assert metrics["mape_pct"] >= 0


def test_insufficient_history_is_rejected():
    orders = make_orders(days=20)

    with pytest.raises(ValueError):
        forecast_night_demand(orders)


def test_missing_city_column_is_rejected():
    orders = make_orders().drop(columns=["city"])

    with pytest.raises(ValueError):
        build_daily_demand(orders, city="Bengaluru")
