"""Night demand forecasting and historical backtesting for Zippto Night Owl."""
from __future__ import annotations

import numpy as np
import pandas as pd

DEFAULT_HORIZON = 14
MIN_TRAIN_DAYS = 28
TREND_CAP = (0.85, 1.15)


def build_daily_demand(
    orders: pd.DataFrame,
    city: str | None = None,
) -> pd.Series:
    """Build a continuous daily night-order series from delivered orders."""
    required = {"created_at_ist", "is_night"}
    missing = required.difference(orders.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    data = orders.copy()
    timestamps = pd.to_datetime(data["created_at_ist"], errors="coerce")

    if timestamps.dt.tz is not None:
        timestamps = timestamps.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)

    data["_date"] = timestamps.dt.normalize()
    night_values = data["is_night"].astype(str).str.lower().isin(
        ["true", "1", "yes"]
    )
    data = data.loc[night_values & data["_date"].notna()].copy()

    if city is not None:
        if "city" not in data.columns:
            raise ValueError("City filtering requires a city column.")
        data = data[data["city"].astype(str).str.casefold() == city.casefold()]

    if data.empty:
        raise ValueError("No valid night orders found for the selected scope.")

    daily = data.groupby("_date").size().sort_index()
    calendar = pd.date_range(daily.index.min(), daily.index.max(), freq="D")
    daily = daily.reindex(calendar, fill_value=0).astype(float)
    daily.index.name = "date"
    daily.name = "actual_orders"
    return daily


def _forecast_from_series(
    history: pd.Series,
    horizon: int,
) -> pd.DataFrame:
    """Forecast using a 50/50 blend of recent and four-week weekday demand."""
    if horizon < 1:
        raise ValueError("Forecast horizon must be at least one day.")
    if len(history) < MIN_TRAIN_DAYS:
        raise ValueError(
            f"At least {MIN_TRAIN_DAYS} historical days are required."
        )

    history = history.astype(float).sort_index()

    dates = pd.date_range(
        history.index[-1] + pd.Timedelta(days=1),
        periods=horizon,
        freq="D",
    )

    predictions = []

    for date in dates:
        weekday_values = history[
            history.index.dayofweek == date.dayofweek
        ].tail(4)

        four_week_average = float(weekday_values.mean())
        last_week_value = float(history.iloc[-7])

        blended = 0.5 * last_week_value + 0.5 * four_week_average
        predictions.append(max(0.0, blended))

    return pd.DataFrame(
        {
            "date": dates,
            "predicted_orders": predictions,
            "weekday": dates.day_name(),
            "trend_multiplier": 1.0,
        }
    )


def forecast_night_demand(
    orders: pd.DataFrame,
    horizon: int = DEFAULT_HORIZON,
    city: str | None = None,
    interval_errors: pd.Series | None = None,
) -> pd.DataFrame:
    """Forecast daily night orders; intervals use historical backtest errors."""
    history = build_daily_demand(orders, city=city)
    forecast = _forecast_from_series(history, horizon)

    if interval_errors is None or len(interval_errors) == 0:
        error_band = float(history.std(ddof=1) or 0.0)
        lower_error, upper_error = -error_band, error_band
    else:
        errors = pd.Series(interval_errors).dropna()
        if errors.empty:
            error_band = float(history.std(ddof=1) or 0.0)
            lower_error, upper_error = -error_band, error_band
        else:
            lower_error = float(errors.quantile(0.10))
            upper_error = float(errors.quantile(0.90))

    forecast["lower_80"] = np.maximum(
        0, forecast["predicted_orders"] + lower_error
    )
    forecast["upper_80"] = np.maximum(
        0, forecast["predicted_orders"] + upper_error
    )
    forecast["scope"] = city or "All Cities"
    return forecast


def backtest_night_demand(
    orders: pd.DataFrame,
    city: str | None = None,
    test_days: int = 14,
) -> tuple[pd.DataFrame, dict[str, float]]:
    """Walk-forward backtest using only observations available at each origin."""
    if test_days < 1:
        raise ValueError("test_days must be at least one.")

    history = build_daily_demand(orders, city=city)
    if len(history) <= MIN_TRAIN_DAYS:
        raise ValueError("Not enough history for a meaningful backtest.")

    start = max(MIN_TRAIN_DAYS, len(history) - test_days)
    rows = []

    for position in range(start, len(history)):
        train = history.iloc[:position]
        actual_date = history.index[position]
        prediction = _forecast_from_series(train, 1).iloc[0]

        rows.append(
            {
                "date": actual_date,
                "actual_orders": float(history.iloc[position]),
                "predicted_orders": float(prediction["predicted_orders"]),
                "error": float(
                    history.iloc[position] - prediction["predicted_orders"]
                ),
            }
        )

    result = pd.DataFrame(rows)
    result["absolute_error"] = result["error"].abs()
    denominator = result["actual_orders"].replace(0, np.nan)

    metrics = {
        "observations": float(len(result)),
        "mae": float(result["absolute_error"].mean()),
        "rmse": float(np.sqrt(np.mean(result["error"] ** 2))),
        "mape_pct": float(
            (result["absolute_error"] / denominator).mean() * 100
        ),
        "mean_actual": float(result["actual_orders"].mean()),
        "mean_predicted": float(result["predicted_orders"].mean()),
    }
    return result, metrics
