"""Reproducible cleaning pipeline for the Zippto Night Owl challenge."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pandas as pd

IST = "Asia/Kolkata"
CITY_MAP = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}
REQUIRED_ORDER_COLUMNS = {
    "order_id",
    "customer_id",
    "store_id",
    "rider_id",
    "city",
    "created_at",
    "source_system",
    "status",
    "gmv",
    "discount",
    "delivery_fee",
    "promised_minutes",
    "delivered_minutes",
    "is_test",
}
NON_NULL_CLEANED_COLUMNS = [
    "order_id",
    "customer_id",
    "store_id",
    "rider_id",
    "city",
    "created_at_ist",
    "source_system",
    "status",
    "gmv",
    "discount",
    "delivery_fee",
    "promised_minutes",
]


def normalize_city(value: Any) -> str | None:
    """Map raw city variants to canonical city names."""
    if pd.isna(value):
        return None
    return CITY_MAP.get(str(value).strip().casefold())


def parse_created_at(frame: pd.DataFrame) -> pd.Series:
    """Parse app timestamps as IST and convert legacy_pos UTC timestamps to IST."""
    result = pd.Series(pd.NaT, index=frame.index, dtype=f"datetime64[ns, {IST}]")
    app_mask = frame["source_system"].eq("app")
    legacy_mask = frame["source_system"].eq("legacy_pos")
    if app_mask.any():
        app = pd.to_datetime(frame.loc[app_mask, "created_at"], errors="coerce")
        if getattr(app.dt, "tz", None) is None:
            app = app.dt.tz_localize(IST, ambiguous="NaT", nonexistent="NaT")
        else:
            app = app.dt.tz_convert(IST)
        result.loc[app_mask] = app
    if legacy_mask.any():
        legacy = pd.to_datetime(frame.loc[legacy_mask, "created_at"], errors="coerce", utc=True)
        result.loc[legacy_mask] = legacy.dt.tz_convert(IST)
    return result


def load_inputs(raw_dir: Path) -> dict[str, Any]:
    """Load all raw CSV and JSON datasets without modifying source files."""
    names = [
        "orders",
        "customers",
        "stores",
        "riders",
        "experiment_assignment",
        "cost_rider_by_hour",
    ]
    data: dict[str, Any] = {name: pd.read_csv(raw_dir / f"{name}.csv") for name in names}
    with (raw_dir / "cost_sheet.json").open(encoding="utf-8") as f:
        data["cost_sheet"] = json.load(f)
    return data


def _validate_data_quality(
    cleaned: pd.DataFrame,
    delivered: pd.DataFrame,
    refunds: pd.DataFrame,
    reference_tables: dict[str, pd.DataFrame] | None = None,
) -> dict[str, Any]:
    """Check missing values, invalid values, and referential consistency."""
    missing_counts = {
        col: int(cleaned[col].isna().sum())
        for col in NON_NULL_CLEANED_COLUMNS
        if cleaned[col].isna().any()
    }
    if missing_counts:
        raise ValueError(f"Missing values in required cleaned columns: {missing_counts}")

    delivered_missing_minutes = int(delivered["delivered_minutes"].isna().sum())
    delivered_non_positive_minutes = int((delivered["delivered_minutes"] <= 0).sum())
    delivered_non_positive_gmv = int((delivered["gmv"] <= 0).sum())
    negative_discount_rows = int((cleaned["discount"] < 0).sum())
    negative_delivery_fee_rows = int((cleaned["delivery_fee"] < 0).sum())
    non_positive_promised_rows = int((cleaned["promised_minutes"] <= 0).sum())
    refund_non_negative_gmv = int((refunds["gmv"] >= 0).sum())
    refund_missing_suffix = int((~refunds["order_id"].astype(str).str.endswith("-R")).sum())

    if any(
        [
            delivered_missing_minutes,
            delivered_non_positive_minutes,
            delivered_non_positive_gmv,
            negative_discount_rows,
            negative_delivery_fee_rows,
            non_positive_promised_rows,
            refund_non_negative_gmv,
            refund_missing_suffix,
        ]
    ):
        raise ValueError(
            "Invalid business values detected in cleaned data: "
            f"delivered_missing_minutes={delivered_missing_minutes}, "
            f"delivered_non_positive_minutes={delivered_non_positive_minutes}, "
            f"delivered_non_positive_gmv={delivered_non_positive_gmv}, "
            f"negative_discount_rows={negative_discount_rows}, "
            f"negative_delivery_fee_rows={negative_delivery_fee_rows}, "
            f"non_positive_promised_rows={non_positive_promised_rows}, "
            f"refund_non_negative_gmv={refund_non_negative_gmv}, "
            f"refund_missing_suffix={refund_missing_suffix}"
        )

    checks: dict[str, Any] = {
        "missing_required_fields": 0,
        "delivered_missing_delivered_minutes": delivered_missing_minutes,
        "delivered_non_positive_gmv": delivered_non_positive_gmv,
        "refund_non_negative_gmv": refund_non_negative_gmv,
        "negative_discount_rows": negative_discount_rows,
        "negative_delivery_fee_rows": negative_delivery_fee_rows,
        "non_positive_promised_minutes": non_positive_promised_rows,
        "promo_code_null_rows": int(cleaned["promo_code"].isna().sum()) if "promo_code" in cleaned.columns else 0,
    }

    if reference_tables:
        checks["unmatched_customer_ids"] = int(
            (~cleaned["customer_id"].isin(reference_tables["customers"]["customer_id"])).sum()
        )
        checks["unmatched_store_ids"] = int(
            (~cleaned["store_id"].isin(reference_tables["stores"]["store_id"])).sum()
        )
        checks["unmatched_rider_ids"] = int(
            (~cleaned["rider_id"].isin(reference_tables["riders"]["rider_id"])).sum()
        )

    return checks


def clean_orders(
    raw: pd.DataFrame,
    reference_tables: dict[str, pd.DataFrame] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Clean raw orders, resolve duplicates, convert timestamps to IST, and audit quality."""
    missing = REQUIRED_ORDER_COLUMNS - set(raw.columns)
    if missing:
        raise ValueError(f"orders.csv is missing required columns: {sorted(missing)}")

    x = raw.copy()
    raw_rows = len(x)
    exact_duplicate_rows = int(x.duplicated().sum())
    x["status"] = x["status"].astype(str).str.strip().str.upper()
    x["source_system"] = x["source_system"].astype(str).str.strip().str.lower()
    raw_utc_rows = int(x["source_system"].eq("legacy_pos").sum())
    raw_ist_rows = int(x["source_system"].eq("app").sum())

    x["is_test"] = x["is_test"].astype(str).str.strip().str.lower().isin(["true", "1", "yes", "y"])
    test_rows_removed = int(x["is_test"].sum())
    x = x.loc[~x["is_test"]].copy()
    after_test_rows = len(x)

    # Count repeated order IDs after test removal. Refund IDs are distinct (-R).
    duplicate_id_rows = int(x.duplicated("order_id", keep="first").sum())
    duplicate_ids = int(x.loc[x.duplicated("order_id", keep=False), "order_id"].nunique())
    duplicate_groups = x.loc[x.duplicated("order_id", keep=False)].copy()
    duplicate_timestamp_mismatch_groups = 0
    duplicate_business_mismatch_groups = 0
    if not duplicate_groups.empty:
        duplicate_groups["_normalized_timestamp"] = parse_created_at(duplicate_groups)
        duplicate_timestamp_mismatch_groups = int(
            (duplicate_groups.groupby("order_id")["_normalized_timestamp"].nunique(dropna=False) > 1).sum()
        )
        compare_columns = [
            "customer_id",
            "store_id",
            "rider_id",
            "status",
            "gmv",
            "discount",
            "delivery_fee",
            "promised_minutes",
            "delivered_minutes",
        ]
        duplicate_business_mismatch_groups = int(
            duplicate_groups.groupby("order_id")[compare_columns]
            .nunique(dropna=False)
            .gt(1)
            .any(axis=1)
            .sum()
        )
        if duplicate_timestamp_mismatch_groups or duplicate_business_mismatch_groups:
            raise ValueError("Conflicting duplicate order IDs found. Review duplicate groups before deduplication.")

    # Prefer the app record because it is already timestamped in IST; keep legacy-only records.
    x["_source_priority"] = x["source_system"].map({"app": 0, "legacy_pos": 1}).fillna(9)
    x = x.sort_values(["order_id", "_source_priority"], kind="stable")
    x = x.drop_duplicates(subset=["order_id"], keep="first").drop(columns="_source_priority")
    after_dedup_rows = len(x)

    x["city_original"] = x["city"]
    x["city"] = x["city"].map(normalize_city)
    city_variants_normalized = int(
        (x["city_original"].astype(str).str.strip() != x["city"].astype(str)).sum()
    )
    x["created_at_ist"] = parse_created_at(x)
    x["parent_order_id"] = x["order_id"].astype(str).str.replace(r"-R$", "", regex=True)
    x["is_night"] = x["created_at_ist"].dt.hour.lt(4) & x["created_at_ist"].dt.hour.ge(0)

    supported_statuses = {"DELIVERED", "REFUNDED"}
    unsupported_status_rows = int((~x["status"].isin(supported_statuses | {"CANCELLED"})).sum())
    cancelled_rows_removed = int(x["status"].eq("CANCELLED").sum())
    x = x.loc[x["status"].isin(supported_statuses)].copy()

    bad_timestamp_rows = int(x["created_at_ist"].isna().sum())
    unknown_city_rows = int(x["city"].isna().sum())
    if bad_timestamp_rows:
        raise ValueError(f"{bad_timestamp_rows} retained rows have invalid timestamps; inspect source data.")
    if unknown_city_rows:
        raise ValueError(f"{unknown_city_rows} retained rows have unmapped cities; extend CITY_MAP.")
    if x["order_id"].duplicated().any():
        raise AssertionError("Duplicate order_id values remain after deduplication.")

    delivered = x.loc[x["status"].eq("DELIVERED")].copy()
    refunds = x.loc[x["status"].eq("REFUNDED")].copy()
    delivered_ids = set(delivered["order_id"].astype(str))
    refunds["refund_parent_found"] = refunds["parent_order_id"].isin(delivered_ids)
    x["refund_parent_found"] = pd.NA
    x.loc[x["status"].eq("REFUNDED"), "refund_parent_found"] = refunds["refund_parent_found"].values

    quality_checks = _validate_data_quality(x, delivered, refunds, reference_tables)

    summary_steps = [
        {
            "stage": "01_raw_load",
            "metric": "Raw orders loaded",
            "rows_before": raw_rows,
            "rows_affected": 0,
            "rows_after": raw_rows,
            "decision": "Preserve raw datasets unmodified; standardize status/source_system casing.",
        },
        {
            "stage": "02_test_removal",
            "metric": "Test orders removed (is_test=True)",
            "rows_before": raw_rows,
            "rows_affected": test_rows_removed,
            "rows_after": after_test_rows,
            "decision": "Remove test rows before deduplication.",
        },
        {
            "stage": "03_deduplication",
            "metric": "Duplicate order_id rows removed",
            "rows_before": after_test_rows,
            "rows_affected": duplicate_id_rows,
            "rows_after": after_dedup_rows,
            "decision": "Prefer app over legacy_pos; verify 0 timestamp and business-field conflicts.",
        },
        {
            "stage": "04_timestamp_ist",
            "metric": "UTC legacy_pos rows converted to IST",
            "rows_before": after_dedup_rows,
            "rows_affected": int(x["source_system"].eq("legacy_pos").sum()),
            "rows_after": after_dedup_rows,
            "decision": "Keep app as IST; convert legacy_pos from UTC to Asia/Kolkata.",
        },
        {
            "stage": "05_city_normalization",
            "metric": "City spellings normalized",
            "rows_before": after_dedup_rows,
            "rows_affected": city_variants_normalized,
            "rows_after": after_dedup_rows,
            "decision": "Map BLR/Bangalore->Bengaluru, Bombay->Mumbai, Gurgaon->Gurugram, Hyd->Hyderabad.",
        },
        {
            "stage": "06_status_separation",
            "metric": "Cancelled orders excluded from cleaned transactions",
            "rows_before": after_dedup_rows,
            "rows_affected": cancelled_rows_removed + unsupported_status_rows,
            "rows_after": len(x),
            "decision": "Exclude CANCELLED; keep DELIVERED and negative-GMV REFUNDED separately.",
        },
        {
            "stage": "07_delivered_split",
            "metric": "Delivered orders exported",
            "rows_before": len(x),
            "rows_affected": len(delivered),
            "rows_after": len(delivered),
            "decision": "Export DELIVERED records to orders_delivered.csv.",
        },
        {
            "stage": "08_refund_split",
            "metric": "Refund transactions exported",
            "rows_before": len(x),
            "rows_affected": len(refunds),
            "rows_after": len(refunds),
            "decision": "Preserve negative-GMV refunds in refunds_cleaned.csv linked via parent_order_id.",
        },
    ]

    report: dict[str, Any] = {
        "raw_rows": raw_rows,
        "raw_exact_duplicate_rows": exact_duplicate_rows,
        "raw_ist_timestamp_rows_app": raw_ist_rows,
        "raw_utc_timestamp_rows_legacy_pos": raw_utc_rows,
        "test_rows_removed": test_rows_removed,
        "duplicate_order_ids_found": duplicate_ids,
        "duplicate_order_rows_removed": duplicate_id_rows,
        "duplicate_groups_with_timestamp_mismatch": duplicate_timestamp_mismatch_groups,
        "duplicate_groups_with_business_field_mismatch": duplicate_business_mismatch_groups,
        "city_variants_normalized": city_variants_normalized,
        "cancelled_rows_removed": cancelled_rows_removed,
        "unsupported_status_rows_removed": unsupported_status_rows,
        "cleaned_transaction_rows_delivered_plus_refunds": len(x),
        "delivered_orders": len(delivered),
        "refund_rows": len(refunds),
        "refund_rows_with_matching_delivered_parent": int(refunds["refund_parent_found"].sum()),
        "refund_rows_without_matching_delivered_parent": int((~refunds["refund_parent_found"]).sum()),
        "city_rows_normalized_or_canonical": int(raw["city"].map(normalize_city).notna().sum()),
        "canonical_city_counts_delivered": {
            str(k): int(v) for k, v in delivered["city"].value_counts().sort_index().items()
        },
        "data_quality_checks": quality_checks,
        "timestamp_timezone_rule": {
            "app": "already IST; no offset applied",
            "legacy_pos": "UTC converted to Asia/Kolkata",
        },
        "night_definition": "00:00 <= local IST hour < 04:00",
        "cleaning_notes": [
            "Test rows removed before deduplication.",
            "Duplicate order IDs resolved by preferring app over legacy_pos; app timestamps are already IST.",
            "Refund rows remain separate negative transactions and are linked using the -R suffix convention.",
            "Cancelled rows excluded; delivered orders and refunds exported separately.",
        ],
        "cleaning_summary_steps": summary_steps,
    }
    return x, report


def run_pipeline(raw_dir: Path, processed_dir: Path, report_dir: Path) -> dict[str, Any]:
    """Execute the full Stage 01 cleaning pipeline and write CSV, JSON, and Markdown outputs."""
    processed_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)

    inputs = load_inputs(raw_dir)
    raw_orders = inputs["orders"]
    cleaned, audit = clean_orders(raw_orders, reference_tables=inputs)

    delivered = cleaned.loc[cleaned["status"].eq("DELIVERED")].copy()
    refunds = cleaned.loc[cleaned["status"].eq("REFUNDED")].copy()

    for frame in (cleaned, delivered, refunds):
        frame["created_at_ist"] = frame["created_at_ist"].map(
            lambda v: v.isoformat() if pd.notna(v) else ""
        )

    cleaned.to_csv(processed_dir / "orders_cleaned.csv", index=False)
    delivered.to_csv(processed_dir / "orders_delivered.csv", index=False)
    refunds.to_csv(processed_dir / "refunds_cleaned.csv", index=False)

    summary_df = pd.DataFrame(audit["cleaning_summary_steps"])
    summary_df.to_csv(report_dir / "cleaning_summary.csv", index=False)

    with (report_dir / "data_quality_report.json").open("w", encoding="utf-8") as f:
        json.dump(audit, f, indent=2, ensure_ascii=False)

    lines = ["# Zippto Night Owl – Data Quality Audit", "", "## Record counts"]
    lines += [
        f"- **{k.replace('_', ' ').title()}:** {v}"
        for k, v in audit.items()
        if not isinstance(v, (dict, list))
    ]
    lines += ["", "## Delivered orders by canonical city"]
    lines += [f"- {city}: {count:,}" for city, count in audit["canonical_city_counts_delivered"].items()]
    lines += ["", "## Data quality & referential checks"]
    lines += [f"- **{k.replace('_', ' ').title()}:** {v}" for k, v in audit["data_quality_checks"].items()]
    lines += ["", "## Cleaning decisions"]
    lines += [f"- {note}" for note in audit["cleaning_notes"]]
    lines += [
        "",
        "## Timestamp rules",
        "- `app`: already IST; no offset applied.",
        "- `legacy_pos`: parsed as UTC and converted to Asia/Kolkata.",
        "- Night: 00:00 inclusive to 04:00 exclusive IST.",
    ]
    (report_dir / "data_quality_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return audit


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean Zippto Night Owl raw data")
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--processed-dir", type=Path, default=Path("data/processed"))
    parser.add_argument("--report-dir", type=Path, default=Path("reports"))
    args = parser.parse_args()
    audit = run_pipeline(args.raw_dir, args.processed_dir, args.report_dir)
    print("DATA CLEANING COMPLETED")
    print(f"Raw rows: {audit['raw_rows']:,}")
    print(f"Delivered orders: {audit['delivered_orders']:,}")
    print(f"Refund rows: {audit['refund_rows']:,}")
    print(f"Duplicate order rows removed: {audit['duplicate_order_rows_removed']:,}")
    print(f"UTC rows (legacy_pos): {audit['raw_utc_timestamp_rows_legacy_pos']:,}")
    print("Reports: reports/data_quality_report.md, reports/data_quality_report.json, reports/cleaning_summary.csv")


if __name__ == "__main__":
    main()
