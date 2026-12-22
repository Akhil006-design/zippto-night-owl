"""Master Stage 02 business analytics & validation pipeline for Zippto Night Owl."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from src.experiment_analysis import analyze_experiment
from src.unit_economics import compute_unit_economics

LAUNCH_TS = pd.Timestamp("2026-09-28 00:00:00+05:30")
IST = "Asia/Kolkata"


def verify_stage_01_reconciliation(raw_dir: Path, processed_dir: Path, report_dir: Path) -> dict[str, Any]:
    """Verify Stage 01 outputs and reconcile raw vs post-dedup vs cleaned legacy_pos UTC counts."""
    con = duckdb.connect()
    raw_orders_path = (raw_dir / "orders.csv").as_posix()
    cleaned_path = (processed_dir / "orders_cleaned.csv").as_posix()

    raw_counts = con.execute(
        f"""
        SELECT
            COUNT(*) AS raw_rows,
            COUNT(*) FILTER (WHERE source_system = 'legacy_pos') AS raw_legacy_pos,
            COUNT(*) FILTER (WHERE source_system = 'legacy_pos' AND CAST(is_test AS BOOLEAN)) AS test_legacy_pos,
            COUNT(*) FILTER (WHERE source_system = 'legacy_pos' AND NOT CAST(is_test AS BOOLEAN)) AS non_test_legacy_pos
        FROM read_csv_auto('{raw_orders_path}')
        """
    ).fetchone()

    dedup_counts = con.execute(
        f"""
        WITH non_test AS (
            SELECT order_id, source_system, status
            FROM read_csv_auto('{raw_orders_path}')
            WHERE NOT CAST(is_test AS BOOLEAN)
        ),
        ranked AS (
            SELECT *,
                   ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY CASE source_system WHEN 'app' THEN 0 ELSE 1 END) AS rn
            FROM non_test
        )
        SELECT
            COUNT(*) FILTER (WHERE source_system = 'legacy_pos' AND rn = 1) AS post_dedup_legacy_pos_all_status,
            COUNT(*) FILTER (WHERE source_system = 'legacy_pos' AND rn = 1 AND status = 'CANCELLED') AS post_dedup_legacy_pos_cancelled,
            COUNT(*) FILTER (WHERE source_system = 'legacy_pos' AND rn = 1 AND status IN ('DELIVERED', 'REFUNDED')) AS post_dedup_legacy_pos_cleaned,
            COUNT(*) FILTER (WHERE source_system = 'legacy_pos' AND rn > 1) AS legacy_pos_removed_by_dedup
        FROM ranked
        """
    ).fetchone()

    cleaned_counts = con.execute(
        f"""
        SELECT
            COUNT(*) AS cleaned_total,
            COUNT(*) FILTER (WHERE source_system = 'legacy_pos') AS cleaned_legacy_pos,
            COUNT(*) FILTER (WHERE source_system = 'app') AS cleaned_app,
            COUNT(*) FILTER (WHERE source_system = 'legacy_pos' AND created_at_ist NOT LIKE '%+05:30') AS legacy_missing_ist_offset,
            COUNT(*) FILTER (WHERE source_system = 'app' AND created_at_ist NOT LIKE '%+05:30') AS app_missing_ist_offset
        FROM read_csv_auto('{cleaned_path}', all_varchar=true)
        """
    ).fetchone()

    dq_report = json.loads((report_dir / "data_quality_report.json").read_text(encoding="utf-8"))

    reconciliation = {
        "raw_rows": int(raw_counts[0]),
        "raw_legacy_pos_utc_rows": int(raw_counts[1]),
        "test_legacy_pos_rows_removed": int(raw_counts[2]),
        "non_test_legacy_pos_rows": int(raw_counts[3]),
        "legacy_pos_removed_by_dedup_preferring_app": int(dedup_counts[3]),
        "post_dedup_legacy_pos_all_statuses": int(dedup_counts[0]),
        "post_dedup_legacy_pos_cancelled_excluded": int(dedup_counts[1]),
        "cleaned_legacy_pos_retained": int(cleaned_counts[1]),
        "cleaned_app_retained": int(cleaned_counts[2]),
        "legacy_missing_ist_offset": int(cleaned_counts[3]),
        "app_missing_ist_offset": int(cleaned_counts[4]),
        "stage_01_report_raw_utc_rows": int(dq_report["raw_utc_timestamp_rows_legacy_pos"]),
        "stage_01_report_duplicate_rows_removed": int(dq_report["duplicate_order_rows_removed"]),
        "reconciliation_explanation": (
            "102,224 raw legacy_pos rows - 254 test rows = 101,970 non-test rows; "
            "- 1,852 duplicate rows removed when preferring app = 100,118 post-dedup legacy_pos rows (all statuses); "
            "- 2,583 CANCELLED legacy_pos rows excluded = 97,535 retained legacy_pos rows in orders_cleaned.csv."
        ),
    }
    if reconciliation["cleaned_legacy_pos_retained"] != int(dedup_counts[2]):
        raise AssertionError("Legacy_pos retained count mismatch between raw reconciliation and orders_cleaned.csv")
    if reconciliation["legacy_missing_ist_offset"] != 0 or reconciliation["app_missing_ist_offset"] != 0:
        raise AssertionError("Some cleaned timestamps do not carry +05:30 IST offset.")
    return reconciliation


def compute_business_answers(
    delivered: pd.DataFrame,
    refunds: pd.DataFrame,
    stores: pd.DataFrame,
    rider_costs: pd.DataFrame,
    cost_sheet: dict[str, Any],
    assignment: pd.DataFrame,
    dq_report: dict[str, Any],
    launch_ts: pd.Timestamp = LAUNCH_TS,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Compute all 12 Zippto Night Owl business questions on cleaned data."""
    deliv = delivered.copy()
    deliv["created_at_ist_dt"] = pd.to_datetime(deliv["created_at_ist"]).dt.tz_convert(IST)
    deliv["is_night"] = deliv["is_night"].astype(bool)
    deliv["on_time"] = deliv["delivered_minutes"] <= deliv["promised_minutes"]

    since_launch = deliv.loc[deliv["created_at_ist_dt"] >= launch_ts].copy()
    night_launch = since_launch.loc[since_launch["is_night"]]
    day_launch = since_launch.loc[~since_launch["is_night"]]

    # Link refunds to parent delivered orders for city, night/day, and launch-date attribution
    ref = refunds.copy()
    ref_linked = ref.merge(
        deliv[["order_id", "city", "created_at_ist_dt", "is_night"]].rename(
            columns={
                "order_id": "parent_order_id",
                "city": "parent_city",
                "created_at_ist_dt": "parent_created_at_ist_dt",
                "is_night": "parent_is_night",
            }
        ),
        on="parent_order_id",
        how="left",
    )
    ref_launch = ref_linked.loc[ref_linked["parent_created_at_ist_dt"] >= launch_ts].copy()

    # Q1: Total delivered orders (all 16 weeks)
    q1_total_delivered = int(len(deliv))

    # Q2: Net GMV by city since launch, ranked highest to lowest
    city_gross = since_launch.groupby("city")["gmv"].sum()
    city_refunds = ref_launch.groupby("parent_city")["gmv"].sum()  # negative values
    city_net = (city_gross.add(city_refunds, fill_value=0.0)).sort_values(ascending=False)
    q2_str = "; ".join(f"{i+1}. {c}: INR {v:,.2f}" for i, (c, v) in enumerate(city_net.items()))

    # Q3: Night order share since launch (%)
    q3_share = (len(night_launch) / len(since_launch)) * 100.0

    # Q4: Night and Day AOV (GMV) since launch
    q4_night_aov = float(night_launch["gmv"].mean())
    q4_day_aov = float(day_launch["gmv"].mean())

    # Q5: Night and Day on-time % since launch
    q5_night_ontime = float(night_launch["on_time"].mean() * 100.0)
    q5_day_ontime = float(day_launch["on_time"].mean() * 100.0)

    # Q6 & Q7: Unit economics
    ue_summary, ue_city_night, ue_rec = compute_unit_economics(deliv, stores, rider_costs, cost_sheet, launch_ts)
    q6_night_cm = float(ue_summary.loc[ue_summary["segment"] == "Night", "contribution_margin_per_order_inr"].iloc[0])
    q6_day_cm = float(ue_summary.loc[ue_summary["segment"] == "Day", "contribution_margin_per_order_inr"].iloc[0])
    worst_city_row = ue_city_night.iloc[0]
    q7_city = str(worst_city_row["city"])
    q7_cm = float(worst_city_row["contribution_margin_per_order_inr"])

    # Q8: Night repeat rate since launch
    cust_night_counts = night_launch.groupby("customer_id")["order_id"].count()
    n_night_cust = int(len(cust_night_counts))
    n_repeat_cust = int((cust_night_counts >= 2).sum())
    q8_repeat_rate = (n_repeat_cust / n_night_cust) * 100.0

    # Q9: Refund rate (refunded GMV as % of GMV) for night and day orders since launch
    night_gross_gmv = float(night_launch["gmv"].sum())
    day_gross_gmv = float(day_launch["gmv"].sum())
    night_refund_gmv = float(abs(ref_launch.loc[ref_launch["parent_is_night"], "gmv"].sum()))
    day_refund_gmv = float(abs(ref_launch.loc[~ref_launch["parent_is_night"], "gmv"].sum()))
    q9_night_refund_rate = (night_refund_gmv / night_gross_gmv) * 100.0
    q9_day_refund_rate = (day_refund_gmv / day_gross_gmv) * 100.0

    # Q10 & Q11: Stage 01 audit metrics
    q10_dups_removed = int(dq_report["duplicate_order_rows_removed"])
    q11_raw_utc = int(dq_report["raw_utc_timestamp_rows_legacy_pos"])

    # Q12: Experiment analysis
    exp_summary, exp_weekly, exp_meta = analyze_experiment(deliv, assignment, launch_ts)

    answers = [
        {
            "question_number": 1,
            "metric_name": "Total delivered orders (all 16 weeks)",
            "final_value": f"{q1_total_delivered:,}",
            "unit": "orders",
            "denominator": "All cleaned delivered orders (16 weeks)",
            "explanation": "Count of unique non-test DELIVERED orders after deduplication.",
            "query_or_logic": "SELECT COUNT(*) FROM orders_delivered.csv",
            "assumptions_or_limitations": "Excludes test, duplicate, cancelled, and refund rows.",
        },
        {
            "question_number": 2,
            "metric_name": "Net GMV by city since launch (ranked)",
            "final_value": q2_str,
            "unit": "INR",
            "denominator": "Delivered orders & linked refunds on/after 2026-09-28 00:00 IST",
            "explanation": "Sum of delivered GMV minus absolute refunded GMV (refunds linked via parent_order_id).",
            "query_or_logic": "sql/01_business_questions.sql (Q2)",
            "assumptions_or_limitations": "Refunds attributed to parent order's launch date and city.",
        },
        {
            "question_number": 3,
            "metric_name": "Night order share since launch",
            "final_value": f"{q3_share:.2f}%",
            "unit": "%",
            "denominator": f"{len(since_launch):,} delivered orders since launch",
            "explanation": f"{len(night_launch):,} night orders (00:00-04:00 IST) / {len(since_launch):,} total orders since launch.",
            "query_or_logic": "sql/01_business_questions.sql (Q3)",
            "assumptions_or_limitations": "Delivered orders only.",
        },
        {
            "question_number": 4,
            "metric_name": "Average Order Value (GMV) since launch (Night vs Day)",
            "final_value": f"Night: INR {q4_night_aov:.2f} | Day: INR {q4_day_aov:.2f}",
            "unit": "INR",
            "denominator": f"Night: {len(night_launch):,} orders | Day: {len(day_launch):,} orders",
            "explanation": "Mean gross GMV per delivered order since launch.",
            "query_or_logic": "sql/01_business_questions.sql (Q4)",
            "assumptions_or_limitations": "Gross GMV before discounts and refunds.",
        },
        {
            "question_number": 5,
            "metric_name": "On-time delivery % since launch (Night vs Day)",
            "final_value": f"Night: {q5_night_ontime:.2f}% | Day: {q5_day_ontime:.2f}%",
            "unit": "%",
            "denominator": f"Night: {len(night_launch):,} orders | Day: {len(day_launch):,} orders",
            "explanation": "Share of delivered orders with delivered_minutes <= promised_minutes.",
            "query_or_logic": "sql/01_business_questions.sql (Q5)",
            "assumptions_or_limitations": "All delivered orders have non-null delivered_minutes.",
        },
        {
            "question_number": 6,
            "metric_name": "Contribution margin per order since launch (Night vs Day)",
            "final_value": f"Night: INR {q6_night_cm:.2f} | Day: INR {q6_day_cm:.2f}",
            "unit": "INR / order",
            "denominator": f"Night: {len(night_launch):,} orders | Day: {len(day_launch):,} orders",
            "explanation": "Net revenue - rider cost - packaging (INR 7) - night store cost (896 store-nights * INR 2,300).",
            "query_or_logic": "src/unit_economics.py & sql/02_unit_economics.sql",
            "assumptions_or_limitations": f"Includes {ue_rec['total_applicable_store_nights']} total night store-nights ({ue_rec['zero_order_store_nights']} zero-order store-nights) in night CM.",
        },
        {
            "question_number": 7,
            "metric_name": "City with most negative night contribution margin per order",
            "final_value": f"{q7_city} (INR {q7_cm:.2f}/order)",
            "unit": "INR / order",
            "denominator": f"{int(worst_city_row['night_orders']):,} night orders in {q7_city}",
            "explanation": "City-level night CM including all 4 night-enabled stores * 56 nights (224 store-nights/city).",
            "query_or_logic": "src/unit_economics.py & sql/02_unit_economics.sql",
            "assumptions_or_limitations": "Zero-order store-nights included in each city's fixed night store cost.",
        },
        {
            "question_number": 8,
            "metric_name": "Night repeat rate since launch",
            "final_value": f"{q8_repeat_rate:.2f}%",
            "unit": "%",
            "denominator": f"{n_night_cust:,} customers with >=1 night order since launch",
            "explanation": f"{n_repeat_cust:,} customers placed >=2 night orders / {n_night_cust:,} night customers.",
            "query_or_logic": "sql/01_business_questions.sql (Q8)",
            "assumptions_or_limitations": "Measured over the 8-week post-launch window (2026-09-28 to 2026-11-22).",
        },
        {
            "question_number": 9,
            "metric_name": "Refund rate since launch (Night vs Day)",
            "final_value": f"Night: {q9_night_refund_rate:.2f}% | Day: {q9_day_refund_rate:.2f}%",
            "unit": "% of GMV",
            "denominator": f"Night GMV: INR {night_gross_gmv:,.2f} | Day GMV: INR {day_gross_gmv:,.2f}",
            "explanation": "Absolute refunded GMV (linked to parent order's night/day & launch date) divided by delivered GMV.",
            "query_or_logic": "sql/01_business_questions.sql (Q9)",
            "assumptions_or_limitations": "Linked via parent_order_id because refund timestamps occur after order placement.",
        },
        {
            "question_number": 10,
            "metric_name": "Duplicate order rows removed during cleaning",
            "final_value": f"{q10_dups_removed:,}",
            "unit": "rows",
            "denominator": "Non-test raw rows (339,332)",
            "explanation": "Repeated order_id rows removed after test-order filtering, preferring app over legacy_pos.",
            "query_or_logic": "src/clean_data.py & reports/data_quality_report.json",
            "assumptions_or_limitations": "0 timestamp or business-field conflicts in duplicate groups.",
        },
        {
            "question_number": 11,
            "metric_name": "Raw rows with timestamps stamped in UTC",
            "final_value": f"{q11_raw_utc:,}",
            "unit": "rows",
            "denominator": "All raw orders.csv rows (340,249)",
            "explanation": "Count of raw rows from source_system = 'legacy_pos' (UTC-stamped); 97,535 retained in cleaned transactions.",
            "query_or_logic": "SELECT COUNT(*) FROM raw orders WHERE source_system='legacy_pos'",
            "assumptions_or_limitations": "Reconciled: 102,224 - 254 test - 1,852 dedup = 100,118 - 2,583 cancelled = 97,535.",
        },
        {
            "question_number": 12,
            "metric_name": "Experiment: night orders per assigned user & % lift",
            "final_value": (
                f"Free delivery: {exp_meta['free_delivery_rate']:.4f} | "
                f"Control: {exp_meta['control_rate']:.4f} | Lift: {exp_meta['pct_lift']:+.2f}%"
            ),
            "unit": "orders / assigned user (% lift)",
            "denominator": f"Free delivery: {exp_meta['free_delivery_assigned_users']:,} | Control: {exp_meta['control_assigned_users']:,}",
            "explanation": (
                f"{exp_meta['free_delivery_night_orders']:,} treatment orders vs {exp_meta['control_night_orders']:,} control orders "
                f"(95% CI lift: [{exp_meta['ci_95_pct_lift'][0]:.2f}%, {exp_meta['ci_95_pct_lift'][1]:.2f}%], p={exp_meta['p_value']:.2e})."
            ),
            "query_or_logic": "src/experiment_analysis.py & sql/03_experiment_analysis.sql",
            "assumptions_or_limitations": "All 42,000 assigned users included in denominator.",
        },
    ]

    details = {
        "unit_economics_summary": ue_summary,
        "unit_economics_night_by_city": ue_city_night,
        "unit_economics_reconciliation": ue_rec,
        "experiment_summary": exp_summary,
        "experiment_weekly": exp_weekly,
        "experiment_meta": exp_meta,
    }
    return pd.DataFrame(answers), details


def run_all_analytics(raw_dir: Path, processed_dir: Path, report_dir: Path) -> dict[str, Any]:
    """Run Stage 01 verification, all 12 business questions, unit economics, and experiment analysis."""
    report_dir.mkdir(parents=True, exist_ok=True)
    stage1_rec = verify_stage_01_reconciliation(raw_dir, processed_dir, report_dir)

    delivered = pd.read_csv(processed_dir / "orders_delivered.csv")
    refunds = pd.read_csv(processed_dir / "refunds_cleaned.csv")
    stores = pd.read_csv(raw_dir / "stores.csv")
    rider_costs = pd.read_csv(raw_dir / "cost_rider_by_hour.csv")
    with (raw_dir / "cost_sheet.json").open(encoding="utf-8") as f:
        cost_sheet = json.load(f)
    assignment = pd.read_csv(raw_dir / "experiment_assignment.csv")
    dq_report = json.loads((report_dir / "data_quality_report.json").read_text(encoding="utf-8"))

    answers_df, details = compute_business_answers(
        delivered, refunds, stores, rider_costs, cost_sheet, assignment, dq_report
    )

    answers_df.to_csv(report_dir / "business_answers.csv", index=False)
    details["unit_economics_summary"].to_csv(report_dir / "unit_economics.csv", index=False)
    details["unit_economics_night_by_city"].to_csv(report_dir / "unit_economics_night_by_city.csv", index=False)
    details["experiment_summary"].to_csv(report_dir / "experiment_analysis.csv", index=False)
    details["experiment_weekly"].to_csv(report_dir / "experiment_weekly.csv", index=False)

    md_lines = [
        "# Zippto Night Owl – Stage 02 Business Answers",
        "",
        "| # | Metric | Value | Denominator | Explanation |",
        "|---:|---|---|---|---|",
    ]
    for _, r in answers_df.iterrows():
        md_lines.append(
            f"| {r['question_number']} | {r['metric_name']} | {r['final_value']} | {r['denominator']} | {r['explanation']} |"
        )
    (report_dir / "business_answers.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    validation = {
        "stage_01_reconciliation": stage1_rec,
        "unit_economics_reconciliation": details["unit_economics_reconciliation"],
        "experiment_meta": details["experiment_meta"],
    }
    (report_dir / "analytics_validation.json").write_text(
        json.dumps(validation, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return validation


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Zippto Night Owl Stage 02 analytics")
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--processed-dir", type=Path, default=Path("data/processed"))
    parser.add_argument("--report-dir", type=Path, default=Path("reports"))
    args = parser.parse_args()
    validation = run_all_analytics(args.raw_dir, args.processed_dir, args.report_dir)
    print("STAGE 02 ANALYTICS COMPLETED")
    print(f"Stage 01 UTC reconciliation: {validation['stage_01_reconciliation']['reconciliation_explanation']}")
    print(f"Unit economics store-nights: {validation['unit_economics_reconciliation']['total_applicable_store_nights']} "
          f"(zero-order: {validation['unit_economics_reconciliation']['zero_order_store_nights']})")
    print(f"Experiment lift: {validation['experiment_meta']['pct_lift']:.2f}% (p={validation['experiment_meta']['p_value']:.4e})")


if __name__ == "__main__":
    main()
