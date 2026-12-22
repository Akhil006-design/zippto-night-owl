"""Demand forecasting and rider capacity planning dashboard page."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.capacity_planning import (
    build_rider_productivity,
    estimate_required_riders,
)
from src.demand_forecasting import (
    backtest_night_demand,
    build_daily_demand,
    forecast_night_demand,
)


def render_demand_forecast_page(orders: pd.DataFrame) -> None:
    st.subheader("Night Demand Forecast & Capacity Planning")
    st.caption(
        "Forecasting uses historical delivered night orders. "
        "Capacity estimates use observed rider productivity."
    )

    cities = sorted(orders["city"].dropna().unique().tolist())

    col1, col2, col3 = st.columns(3)
    with col1:
        city_label = st.selectbox(
            "Forecast scope",
            ["All Cities"] + cities,
            key="forecast_city",
        )
    with col2:
        horizon = st.slider(
            "Forecast horizon (days)",
            min_value=7,
            max_value=28,
            value=14,
            key="forecast_horizon",
        )
    with col3:
        safety_pct = st.slider(
            "Rider safety buffer",
            min_value=0,
            max_value=30,
            value=15,
            step=1,
            format="%d%%",
            key="forecast_safety_buffer",
        )

    city = None if city_label == "All Cities" else city_label

    try:
        backtest, metrics = backtest_night_demand(
            orders,
            city=city,
            test_days=14,
        )
        forecast = forecast_night_demand(
            orders,
            horizon=horizon,
            city=city,
            interval_errors=backtest["error"],
        )
        productivity = build_rider_productivity(orders)
        capacity = estimate_required_riders(
            forecast,
            productivity,
            safety_buffer=safety_pct / 100,
        )
        history = build_daily_demand(orders, city=city)

    except (ValueError, KeyError) as exc:
        st.error(f"Unable to generate forecast: {exc}")
        return

    latest_date = history.index.max().date()
    forecast_start = pd.Timestamp(forecast["date"].min()).date()
    forecast_end = pd.Timestamp(forecast["date"].max()).date()

    st.warning(
        f"Historical projection only: source data ends on {latest_date:%d %b %Y}. "
        f"This projection covers {forecast_start:%d %b} to "
        f"{forecast_end:%d %b %Y}; it is not a live forecast."
    )

    st.markdown("#### Forecast model accuracy")
    metric_cols = st.columns(4)
    metric_cols[0].metric("Backtest MAE", f'{metrics["mae"]:.2f} orders')
    metric_cols[1].metric("Backtest RMSE", f'{metrics["rmse"]:.2f} orders')
    metric_cols[2].metric("Backtest MAPE", f'{metrics["mape_pct"]:.2f}%')
    metric_cols[3].metric("Test observations", f'{int(metrics["observations"])} days')

    st.caption(
        "Backtest: 14-day expanding-window, one-day-ahead predictions. "
        "Prediction bands use historical backtest error quantiles and are "
        "approximate, not guaranteed coverage."
    )

    st.divider()
    st.markdown("#### Night demand forecast")

    recent_history = history.tail(28)

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=recent_history.index,
            y=recent_history.values,
            mode="lines+markers",
            name="Historical actual",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=forecast["date"],
            y=forecast["upper_80"],
            mode="lines",
            line=dict(width=0),
            showlegend=False,
            hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=forecast["date"],
            y=forecast["lower_80"],
            mode="lines",
            line=dict(width=0),
            fill="tonexty",
            name="Approx. 80% prediction band",
            hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=forecast["date"],
            y=forecast["predicted_orders"],
            mode="lines+markers",
            name="Forecast",
            line=dict(dash="dash", width=3),
        )
    )
    fig.update_layout(
        height=390,
        xaxis_title="Date",
        yaxis_title="Night orders",
        hovermode="x unified",
        legend=dict(orientation="h", y=1.12),
        margin=dict(t=45, b=30),
    )
    st.plotly_chart(fig, use_container_width=True)

    st.markdown("#### Walk-forward backtest")
    backtest_fig = go.Figure()
    backtest_fig.add_trace(
        go.Scatter(
            x=backtest["date"],
            y=backtest["actual_orders"],
            mode="lines+markers",
            name="Actual orders",
        )
    )
    backtest_fig.add_trace(
        go.Scatter(
            x=backtest["date"],
            y=backtest["predicted_orders"],
            mode="lines+markers",
            name="Predicted orders",
            line=dict(dash="dash"),
        )
    )
    backtest_fig.update_layout(
        height=330,
        xaxis_title="Date",
        yaxis_title="Night orders",
        hovermode="x unified",
        margin=dict(t=25, b=30),
    )
    st.plotly_chart(backtest_fig, use_container_width=True)

    st.divider()
    st.markdown("#### Rider capacity plan")

    avg_orders = float(capacity["predicted_orders"].mean())
    avg_riders = float(capacity["required_riders"].mean())
    peak_riders = int(capacity["required_riders"].max())

    cap_cols = st.columns(3)
    cap_cols[0].metric("Average forecast orders", f"{avg_orders:,.1f}")
    cap_cols[1].metric("Average required riders", f"{avg_riders:,.1f}")
    cap_cols[2].metric("Peak required riders", f"{peak_riders:,}")

    selected_productivity = productivity.loc[
        productivity["city"] == city_label
    ]
    if not selected_productivity.empty:
        prod = selected_productivity.iloc[0]
        st.caption(
            f"Historical median productivity: "
            f"{prod['median_orders_per_rider']:.2f} orders/rider/night; "
            f"median active riders: {prod['median_active_riders']:.0f}; "
            f"observed nights: {int(prod['observed_nights'])}."
        )

    display_capacity = capacity[
        [
            "date",
            "scope",
            "predicted_orders",
            "median_orders_per_rider",
            "effective_orders_per_rider",
            "required_riders",
        ]
    ].copy()
    display_capacity["date"] = pd.to_datetime(
        display_capacity["date"]
    ).dt.strftime("%Y-%m-%d")
    display_capacity["predicted_orders"] = (
        display_capacity["predicted_orders"].round(1)
    )
    display_capacity["median_orders_per_rider"] = (
        display_capacity["median_orders_per_rider"].round(2)
    )
    display_capacity["effective_orders_per_rider"] = (
        display_capacity["effective_orders_per_rider"].round(2)
    )

    st.dataframe(
        display_capacity,
        use_container_width=True,
        hide_index=True,
    )

    st.download_button(
        "Download forecast and capacity plan",
        data=capacity.to_csv(index=False).encode("utf-8"),
        file_name="zippto_night_forecast_capacity.csv",
        mime="text/csv",
        key="download_forecast_capacity",
        use_container_width=True,
    )

    st.download_button(
        "Download backtest results",
        data=backtest.to_csv(index=False).encode("utf-8"),
        file_name="zippto_night_forecast_backtest.csv",
        mime="text/csv",
        key="download_forecast_backtest",
        use_container_width=True,
    )
