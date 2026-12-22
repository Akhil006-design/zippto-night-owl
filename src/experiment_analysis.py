"""Experiment analysis for Zippto Night Owl free-delivery test (Stage 02)."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

LAUNCH_TS = pd.Timestamp("2026-09-28 00:00:00+05:30")
IST = "Asia/Kolkata"


def analyze_experiment(
    delivered: pd.DataFrame,
    assignment: pd.DataFrame,
    launch_ts: pd.Timestamp = LAUNCH_TS,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Analyze night orders per assigned user between free_delivery and control since launch."""
    assign = assignment[["customer_id", "experiment_group", "assigned_at"]].drop_duplicates("customer_id").copy()
    if len(assign) != len(assignment):
        raise ValueError("Duplicate customer_id found in experiment_assignment.csv")

    orders = delivered.copy()
    orders["created_at_ist_dt"] = pd.to_datetime(orders["created_at_ist"]).dt.tz_convert(IST)
    orders["is_night"] = orders["is_night"].astype(bool)

    night_since_launch = orders.loc[
        (orders["created_at_ist_dt"] >= launch_ts) & orders["is_night"]
    ].copy()

    # Aggregate night orders per customer and left-join to ALL assigned users
    user_orders = (
        night_since_launch.groupby("customer_id", as_index=False)["order_id"]
        .count()
        .rename(columns={"order_id": "night_orders"})
    )
    user_df = assign.merge(user_orders, on="customer_id", how="left")
    user_df["night_orders"] = user_df["night_orders"].fillna(0).astype(int)

    groups = {}
    for grp in ["control", "free_delivery"]:
        sub = user_df.loc[user_df["experiment_group"] == grp, "night_orders"].to_numpy(dtype=float)
        if len(sub) == 0:
            raise ValueError(f"Missing experiment group: {grp}")
        groups[grp] = sub

    ctrl = groups["control"]
    treat = groups["free_delivery"]

    ctrl_n, treat_n = len(ctrl), len(treat)
    ctrl_orders, treat_orders = int(ctrl.sum()), int(treat.sum())
    ctrl_rate, treat_rate = float(ctrl.mean()), float(treat.mean())
    ctrl_std, treat_std = float(ctrl.std(ddof=1)), float(treat.std(ddof=1))

    diff = treat_rate - ctrl_rate
    pct_lift = (diff / ctrl_rate) * 100.0 if ctrl_rate > 0 else 0.0

    se_diff = float(np.sqrt((treat_std ** 2) / treat_n + (ctrl_std ** 2) / ctrl_n))
    t_stat, p_value = stats.ttest_ind(treat, ctrl, equal_var=False)
    # Welch-Satterthwaite degrees of freedom
    v_t = (treat_std ** 2) / treat_n
    v_c = (ctrl_std ** 2) / ctrl_n
    df_welch = ((v_t + v_c) ** 2) / ((v_t ** 2) / (treat_n - 1) + (v_c ** 2) / (ctrl_n - 1))
    t_crit = float(stats.t.ppf(0.975, df_welch))
    ci_low = diff - t_crit * se_diff
    ci_high = diff + t_crit * se_diff
    ci_lift_low = (ci_low / ctrl_rate) * 100.0 if ctrl_rate > 0 else 0.0
    ci_lift_high = (ci_high / ctrl_rate) * 100.0 if ctrl_rate > 0 else 0.0

    summary_rows = [
        {
            "experiment_group": "control",
            "assigned_users": ctrl_n,
            "users_with_night_orders": int((ctrl > 0).sum()),
            "night_orders": ctrl_orders,
            "night_orders_per_assigned_user": round(ctrl_rate, 6),
            "std_dev": round(ctrl_std, 6),
            "diff_vs_control": 0.0,
            "pct_lift_vs_control": 0.0,
            "ci_95_diff_low": 0.0,
            "ci_95_diff_high": 0.0,
            "p_value_welch": round(float(p_value), 8),
        },
        {
            "experiment_group": "free_delivery",
            "assigned_users": treat_n,
            "users_with_night_orders": int((treat > 0).sum()),
            "night_orders": treat_orders,
            "night_orders_per_assigned_user": round(treat_rate, 6),
            "std_dev": round(treat_std, 6),
            "diff_vs_control": round(diff, 6),
            "pct_lift_vs_control": round(pct_lift, 2),
            "ci_95_diff_low": round(ci_low, 6),
            "ci_95_diff_high": round(ci_high, 6),
            "p_value_welch": round(float(p_value), 8),
        },
    ]
    summary_df = pd.DataFrame(summary_rows)

    # Weekly stability analysis (experiment_week 1..N since launch_ts)
    night_since_launch = night_since_launch.merge(
        assign[["customer_id", "experiment_group"]],
        on="customer_id",
        how="inner",
    )
    days_since = (night_since_launch["created_at_ist_dt"] - launch_ts).dt.days
    night_since_launch["experiment_week"] = (days_since // 7) + 1
    max_week = int(night_since_launch["experiment_week"].max())

    weekly_rows = []
    for wk in range(1, max_week + 1):
        wk_orders = night_since_launch.loc[night_since_launch["experiment_week"] == wk]
        wk_counts = wk_orders.groupby("experiment_group")["order_id"].count().to_dict()
        c_ord = int(wk_counts.get("control", 0))
        t_ord = int(wk_counts.get("free_delivery", 0))
        c_r = c_ord / ctrl_n
        t_r = t_ord / treat_n
        wk_lift = ((t_r - c_r) / c_r) * 100.0 if c_r > 0 else 0.0
        wk_start = (launch_ts + pd.Timedelta(days=(wk - 1) * 7)).date()
        wk_end = (launch_ts + pd.Timedelta(days=wk * 7 - 1)).date()
        weekly_rows.append(
            {
                "experiment_week": wk,
                "week_start_ist": str(wk_start),
                "week_end_ist": str(wk_end),
                "control_assigned_users": ctrl_n,
                "free_delivery_assigned_users": treat_n,
                "control_night_orders": c_ord,
                "free_delivery_night_orders": t_ord,
                "control_rate": round(c_r, 6),
                "free_delivery_rate": round(t_r, 6),
                "pct_lift": round(wk_lift, 2),
            }
        )
    weekly_df = pd.DataFrame(weekly_rows)

    meta = {
        "control_assigned_users": ctrl_n,
        "free_delivery_assigned_users": treat_n,
        "control_night_orders": ctrl_orders,
        "free_delivery_night_orders": treat_orders,
        "control_rate": round(ctrl_rate, 6),
        "free_delivery_rate": round(treat_rate, 6),
        "absolute_diff": round(diff, 6),
        "pct_lift": round(pct_lift, 2),
        "ci_95_diff": [round(ci_low, 6), round(ci_high, 6)],
        "ci_95_pct_lift": [round(ci_lift_low, 2), round(ci_lift_high, 2)],
        "t_statistic": round(float(t_stat), 4),
        "p_value": float(p_value),
        "statistically_significant_at_0_05": bool(p_value < 0.05),
    }
    return summary_df, weekly_df, meta


def run_experiment_analysis(raw_dir: Path, processed_dir: Path, report_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Load processed delivered orders and experiment assignments, then export results."""
    report_dir.mkdir(parents=True, exist_ok=True)
    delivered = pd.read_csv(
        processed_dir / "orders_delivered.csv",
        usecols=["order_id", "customer_id", "created_at_ist", "is_night"],
    )
    assignment = pd.read_csv(raw_dir / "experiment_assignment.csv")
    summary_df, weekly_df, meta = analyze_experiment(delivered, assignment)
    summary_df.to_csv(report_dir / "experiment_analysis.csv", index=False)
    weekly_df.to_csv(report_dir / "experiment_weekly.csv", index=False)
    return summary_df, weekly_df, meta


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze Zippto Night Owl free-delivery experiment")
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--processed-dir", type=Path, default=Path("data/processed"))
    parser.add_argument("--report-dir", type=Path, default=Path("reports"))
    args = parser.parse_args()
    summary_df, weekly_df, meta = run_experiment_analysis(args.raw_dir, args.processed_dir, args.report_dir)
    print("EXPERIMENT ANALYSIS COMPLETED")
    print(summary_df.to_string(index=False))
    print("\nWeekly Stability:")
    print(weekly_df.to_string(index=False))
    print(f"\nLift: {meta['pct_lift']:.2f}% (95% CI: [{meta['ci_95_pct_lift'][0]:.2f}%, {meta['ci_95_pct_lift'][1]:.2f}%]), p={meta['p_value']:.4e}")


if __name__ == "__main__":
    main()
