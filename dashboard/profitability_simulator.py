"""Stage 07 – Profitability Simulator & What-If Studio for Zippto Night Owl."""
from __future__ import annotations

import math
from typing import Any

import pandas as pd


def build_night_baseline(
    ue_summary: pd.DataFrame,
    cost_sheet: dict[str, Any],
    ue_rec: dict[str, Any],
) -> dict[str, Any]:
    """Extract the exact Stage 02 Night baseline without modifying historical reports."""
    night = ue_summary.loc[ue_summary["segment"] == "Night"].iloc[0]
    orders = int(night["orders"])
    return {
        "scenario_name": "Actual Historical Baseline (Night)",
        "is_actual_baseline": True,
        "aov_inr": round(float(night["gmv_inr"]) / orders, 2),
        "delivery_fee_inr": round(float(night["delivery_fees_inr"]) / orders, 2),
        "discount_per_order_inr": round(float(night["discounts_inr"]) / orders, 2),
        "rider_cost_per_order_inr": round(float(night["rider_costs_inr"]) / orders, 2),
        "packaging_cost_per_order_inr": float(cost_sheet["packaging_cost_per_order"]),
        "gross_margin_pct": float(cost_sheet["gross_margin_on_goods"]) * 100.0,
        "night_store_cost_per_store_night_inr": float(cost_sheet["night_store_cost_per_store_per_night_inr"]),
        "night_enabled_stores": int(ue_rec["night_enabled_stores"]),
        "nights_count": int(ue_rec["nights_since_launch"]),
        "expected_orders": orders,
    }


def simulate_scenario(
    scenario_name: str,
    aov_inr: float,
    delivery_fee_inr: float,
    discount_per_order_inr: float,
    rider_cost_per_order_inr: float,
    packaging_cost_per_order_inr: float,
    gross_margin_pct: float,
    night_store_cost_per_store_night_inr: float,
    night_enabled_stores: int,
    nights_count: int,
    expected_orders: int,
    is_actual_baseline: bool = False,
) -> dict[str, Any]:
    """Compute hypothetical or baseline night unit economics without double-counting store overhead."""
    effective_goods_value = max(0.0, aov_inr - discount_per_order_inr)
    net_revenue_per_order = (gross_margin_pct / 100.0) * effective_goods_value + delivery_fee_inr
    variable_cost_per_order = rider_cost_per_order_inr + packaging_cost_per_order_inr
    variable_margin_per_order = net_revenue_per_order - variable_cost_per_order

    fixed_overhead_total = (
        float(night_store_cost_per_store_night_inr) * int(night_enabled_stores) * int(nights_count)
    )
    total_projected_cm = (variable_margin_per_order * expected_orders) - fixed_overhead_total
    cm_per_order = (total_projected_cm / expected_orders) if expected_orders > 0 else None

    if variable_margin_per_order > 0:
        break_even_orders: int | None = int(math.ceil(fixed_overhead_total / variable_margin_per_order))
        required_volume_increase: int | None = max(0, break_even_orders - expected_orders)
    else:
        break_even_orders = None
        required_volume_increase = None

    if expected_orders > 0:
        required_margin_improvement_per_order: float | None = max(0.0, -total_projected_cm / expected_orders)
    else:
        required_margin_improvement_per_order = None

    return {
        "scenario_name": scenario_name,
        "record_type": "Actual Historical Result" if is_actual_baseline else "Hypothetical Projection",
        "aov_inr": round(aov_inr, 2),
        "delivery_fee_inr": round(delivery_fee_inr, 2),
        "discount_per_order_inr": round(discount_per_order_inr, 2),
        "gross_margin_pct": round(gross_margin_pct, 2),
        "net_revenue_per_order_inr": round(net_revenue_per_order, 2),
        "rider_cost_per_order_inr": round(rider_cost_per_order_inr, 2),
        "packaging_cost_per_order_inr": round(packaging_cost_per_order_inr, 2),
        "variable_cost_per_order_inr": round(variable_cost_per_order, 2),
        "variable_margin_per_order_inr": round(variable_margin_per_order, 2),
        "night_store_cost_per_store_night_inr": round(night_store_cost_per_store_night_inr, 2),
        "night_enabled_stores": int(night_enabled_stores),
        "nights_count": int(nights_count),
        "fixed_night_store_overhead_total_inr": round(fixed_overhead_total, 2),
        "expected_orders": int(expected_orders),
        "total_projected_cm_inr": round(total_projected_cm, 2),
        "cm_per_order_inr": round(cm_per_order, 2) if cm_per_order is not None else None,
        "break_even_orders": break_even_orders,
        "required_volume_increase": required_volume_increase,
        "required_margin_improvement_per_order_inr": (
            round(required_margin_improvement_per_order, 2)
            if required_margin_improvement_per_order is not None
            else None
        ),
    }


def compute_break_even_curve(scenario_params: dict[str, Any], max_multiplier: float = 2.5) -> pd.DataFrame:
    """Generate projected contribution margin across a range of night order volumes."""
    base_orders = max(1000, int(scenario_params["expected_orders"]))
    step = max(500, int((base_orders * max_multiplier) // 20))
    volumes = list(range(0, int(base_orders * max_multiplier) + step, step))
    if base_orders not in volumes:
        volumes.append(base_orders)
        volumes.sort()

    rows = []
    for vol in volumes:
        res = simulate_scenario(
            scenario_name=scenario_params["scenario_name"],
            aov_inr=scenario_params["aov_inr"],
            delivery_fee_inr=scenario_params["delivery_fee_inr"],
            discount_per_order_inr=scenario_params["discount_per_order_inr"],
            rider_cost_per_order_inr=scenario_params["rider_cost_per_order_inr"],
            packaging_cost_per_order_inr=scenario_params["packaging_cost_per_order_inr"],
            gross_margin_pct=scenario_params["gross_margin_pct"],
            night_store_cost_per_store_night_inr=scenario_params["night_store_cost_per_store_night_inr"],
            night_enabled_stores=scenario_params["night_enabled_stores"],
            nights_count=scenario_params["nights_count"],
            expected_orders=vol,
        )
        rows.append(
            {
                "order_volume": vol,
                "projected_cm_inr": res["total_projected_cm_inr"],
                "cm_per_order_inr": res["cm_per_order_inr"] if res["cm_per_order_inr"] is not None else 0.0,
            }
        )
    return pd.DataFrame(rows)


def compute_sensitivity_analysis(scenario_params: dict[str, Any]) -> tuple[pd.DataFrame, str]:
    """Evaluate single-lever sensitivity and return a deterministic explanation of top drivers."""
    base_res = simulate_scenario(
        scenario_name="Base",
        aov_inr=scenario_params["aov_inr"],
        delivery_fee_inr=scenario_params["delivery_fee_inr"],
        discount_per_order_inr=scenario_params["discount_per_order_inr"],
        rider_cost_per_order_inr=scenario_params["rider_cost_per_order_inr"],
        packaging_cost_per_order_inr=scenario_params["packaging_cost_per_order_inr"],
        gross_margin_pct=scenario_params["gross_margin_pct"],
        night_store_cost_per_store_night_inr=scenario_params["night_store_cost_per_store_night_inr"],
        night_enabled_stores=scenario_params["night_enabled_stores"],
        nights_count=scenario_params["nights_count"],
        expected_orders=scenario_params["expected_orders"],
    )
    base_cm = base_res["total_projected_cm_inr"]

    levers = [
        ("Delivery Fee (+₹10/order)", {"delivery_fee_inr": scenario_params["delivery_fee_inr"] + 10.0}),
        ("Rider Cost (-₹10/order)", {"rider_cost_per_order_inr": max(0.0, scenario_params["rider_cost_per_order_inr"] - 10.0)}),
        ("Discount (-₹5/order)", {"discount_per_order_inr": max(0.0, scenario_params["discount_per_order_inr"] - 5.0)}),
        ("Gross Margin (+2 pp)", {"gross_margin_pct": scenario_params["gross_margin_pct"] + 2.0}),
        ("Packaging (-₹2/order)", {"packaging_cost_per_order_inr": max(0.0, scenario_params["packaging_cost_per_order_inr"] - 2.0)}),
        ("Night Store Cost (-₹500/store-night)", {"night_store_cost_per_store_night_inr": max(0.0, scenario_params["night_store_cost_per_store_night_inr"] - 500.0)}),
        ("Order Volume (+20%)", {"expected_orders": int(round(scenario_params["expected_orders"] * 1.20))}),
    ]

    rows = []
    for label, override in levers:
        params = {**scenario_params, **override}
        r = simulate_scenario(
            scenario_name=label,
            aov_inr=params["aov_inr"],
            delivery_fee_inr=params["delivery_fee_inr"],
            discount_per_order_inr=params["discount_per_order_inr"],
            rider_cost_per_order_inr=params["rider_cost_per_order_inr"],
            packaging_cost_per_order_inr=params["packaging_cost_per_order_inr"],
            gross_margin_pct=params["gross_margin_pct"],
            night_store_cost_per_store_night_inr=params["night_store_cost_per_store_night_inr"],
            night_enabled_stores=params["night_enabled_stores"],
            nights_count=params["nights_count"],
            expected_orders=params["expected_orders"],
        )
        delta_cm = r["total_projected_cm_inr"] - base_cm
        rows.append(
            {
                "lever": label,
                "projected_cm_inr": r["total_projected_cm_inr"],
                "cm_impact_inr": round(delta_cm, 2),
            }
        )

    sens_df = pd.DataFrame(rows).sort_values("cm_impact_inr", ascending=False)
    top = sens_df.iloc[0]
    second = sens_df.iloc[1]
    explanation = (
        f"Under the current assumptions, **{top['lever']}** has the largest single-lever impact "
        f"(**+₹{top['cm_impact_inr']:,.0f}** total CM), followed by **{second['lever']}** "
        f"(**+₹{second['cm_impact_inr']:,.0f}**)."
    )
    return sens_df, explanation
