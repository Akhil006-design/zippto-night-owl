"""Automated validation tests for Stage 01 data cleaning pipeline."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from src.clean_data import clean_orders, normalize_city, parse_created_at, run_pipeline


def _make_row(
    order_id: str = "O1",
    customer_id: str = "C1",
    store_id: str = "S1",
    rider_id: str = "R1",
    city: str = "Bengaluru",
    created_at: str = "2026-09-28 00:30:00",
    source_system: str = "app",
    status: str = "DELIVERED",
    gmv: float = 100.0,
    discount: float = 0.0,
    delivery_fee: float = 10.0,
    promo_code: str | None = None,
    promised_minutes: int = 10,
    delivered_minutes: float | None = 8.0,
    is_test: bool = False,
) -> list:
    return [
        order_id,
        customer_id,
        store_id,
        rider_id,
        city,
        created_at,
        source_system,
        status,
        gmv,
        discount,
        delivery_fee,
        promo_code,
        promised_minutes,
        delivered_minutes,
        is_test,
    ]


COLUMNS = [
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
    "promo_code",
    "promised_minutes",
    "delivered_minutes",
    "is_test",
]


def test_city_normalization():
    assert normalize_city(" BLR ") == "Bengaluru"
    assert normalize_city("Bangalore") == "Bengaluru"
    assert normalize_city("bengaluru ") == "Bengaluru"
    assert normalize_city("Bombay") == "Mumbai"
    assert normalize_city("mumbai") == "Mumbai"
    assert normalize_city("Gurgaon") == "Gurugram"
    assert normalize_city("gurugram") == "Gurugram"
    assert normalize_city("Hyd") == "Hyderabad"
    assert normalize_city("hyderabad ") == "Hyderabad"
    assert normalize_city("UnknownCity") is None
    assert normalize_city(None) is None


def test_utc_to_ist_and_ist_preservation():
    frame = pd.DataFrame(
        {
            "source_system": ["app", "legacy_pos"],
            "created_at": ["2026-09-28 00:30:00", "2026-09-27T19:00:00Z"],
        }
    )
    parsed = parse_created_at(frame)
    # app timestamp preserved at 00:30 IST
    assert parsed.iloc[0].hour == 0
    assert parsed.iloc[0].minute == 30
    assert str(parsed.iloc[0].tz) == "Asia/Kolkata"
    # legacy_pos 19:00 UTC -> 00:30 IST next day
    assert parsed.iloc[1].hour == 0
    assert parsed.iloc[1].minute == 30
    assert parsed.iloc[0] == parsed.iloc[1]


def test_duplicate_handling_prefers_app_and_keeps_legacy_only():
    raw = pd.DataFrame(
        [
            _make_row(order_id="O1", city="Bangalore", created_at="2026-09-28 00:30:00", source_system="app"),
            _make_row(order_id="O1", city="Bengaluru", created_at="2026-09-27T19:00:00Z", source_system="legacy_pos"),
            _make_row(order_id="O2", city="Hyd", created_at="2026-09-28T20:00:00Z", source_system="legacy_pos"),
        ],
        columns=COLUMNS,
    )
    cleaned, report = clean_orders(raw)
    assert len(cleaned) == 2
    assert report["duplicate_order_rows_removed"] == 1
    assert cleaned.loc[cleaned["order_id"].eq("O1"), "source_system"].iloc[0] == "app"
    assert cleaned.loc[cleaned["order_id"].eq("O2"), "source_system"].iloc[0] == "legacy_pos"
    assert cleaned.loc[cleaned["order_id"].eq("O2"), "created_at_ist"].iloc[0].hour == 1


def test_duplicate_conflict_raises_error():
    raw = pd.DataFrame(
        [
            _make_row(order_id="O1", gmv=100.0, source_system="app"),
            _make_row(order_id="O1", gmv=150.0, created_at="2026-09-27T19:00:00Z", source_system="legacy_pos"),
        ],
        columns=COLUMNS,
    )
    with pytest.raises(ValueError, match="Conflicting duplicate"):
        clean_orders(raw)


def test_test_order_removal_and_cancelled_filtering():
    raw = pd.DataFrame(
        [
            _make_row(order_id="O1", status="DELIVERED", is_test=False),
            _make_row(order_id="O2", status="DELIVERED", is_test=True),
            _make_row(order_id="O3", status="CANCELLED", delivered_minutes=None, is_test=False),
        ],
        columns=COLUMNS,
    )
    cleaned, report = clean_orders(raw)
    assert list(cleaned["order_id"]) == ["O1"]
    assert report["test_rows_removed"] == 1
    assert report["cancelled_rows_removed"] == 1
    assert report["delivered_orders"] == 1


def test_refund_preservation_and_linkage():
    raw = pd.DataFrame(
        [
            _make_row(order_id="O1", status="DELIVERED", gmv=250.0, delivered_minutes=9.0),
            _make_row(order_id="O1-R", status="REFUNDED", gmv=-250.0, delivery_fee=0.0, delivered_minutes=None),
            _make_row(order_id="O999-R", status="REFUNDED", gmv=-50.0, delivery_fee=0.0, delivered_minutes=None),
        ],
        columns=COLUMNS,
    )
    cleaned, report = clean_orders(raw)
    assert len(cleaned) == 3
    assert report["delivered_orders"] == 1
    assert report["refund_rows"] == 2
    assert report["refund_rows_with_matching_delivered_parent"] == 1
    assert report["refund_rows_without_matching_delivered_parent"] == 1
    refunds = cleaned.loc[cleaned["status"].eq("REFUNDED")]
    assert (refunds["gmv"] < 0).all()
    assert set(refunds["parent_order_id"]) == {"O1", "O999"}


def test_missing_and_invalid_data_checks():
    # Missing required column
    bad_cols = pd.DataFrame([_make_row()], columns=COLUMNS).drop(columns=["gmv"])
    with pytest.raises(ValueError, match="missing required columns"):
        clean_orders(bad_cols)

    # Unmapped city
    bad_city = pd.DataFrame([_make_row(city="Atlantis")], columns=COLUMNS)
    with pytest.raises(ValueError, match="unmapped cities"):
        clean_orders(bad_city)

    # Invalid timestamp
    bad_ts = pd.DataFrame([_make_row(created_at="not-a-timestamp")], columns=COLUMNS)
    with pytest.raises(ValueError, match="invalid timestamps"):
        clean_orders(bad_ts)

    # Delivered order missing delivered_minutes
    bad_deliv = pd.DataFrame([_make_row(delivered_minutes=None)], columns=COLUMNS)
    with pytest.raises(ValueError, match="Invalid business values"):
        clean_orders(bad_deliv)

    # Refund with positive GMV
    bad_refund = pd.DataFrame(
        [_make_row(order_id="O1-R", status="REFUNDED", gmv=100.0, delivered_minutes=None)],
        columns=COLUMNS,
    )
    with pytest.raises(ValueError, match="Invalid business values"):
        clean_orders(bad_refund)


def test_end_to_end_pipeline_and_output_consistency(tmp_path: Path):
    raw_dir = tmp_path / "raw"
    proc_dir = tmp_path / "processed"
    rep_dir = tmp_path / "reports"
    raw_dir.mkdir()

    orders = pd.DataFrame(
        [
            _make_row(order_id="O1", customer_id="C1", store_id="S1", rider_id="R1", city="BLR", gmv=200.0),
            _make_row(order_id="O1-R", customer_id="C1", store_id="S1", rider_id="R1", city="Bengaluru", status="REFUNDED", gmv=-200.0, delivery_fee=0.0, delivered_minutes=None),
            _make_row(order_id="O2", customer_id="C1", store_id="S1", rider_id="R1", city="Bombay", status="CANCELLED", delivered_minutes=None),
        ],
        columns=COLUMNS,
    )
    orders.to_csv(raw_dir / "orders.csv", index=False)
    pd.DataFrame({"customer_id": ["C1"], "city": ["Bengaluru"], "signup_date": ["2026-09-01"]}).to_csv(raw_dir / "customers.csv", index=False)
    pd.DataFrame({"store_id": ["S1"], "city": ["Bengaluru"], "night_enabled": [True]}).to_csv(raw_dir / "stores.csv", index=False)
    pd.DataFrame({"rider_id": ["R1"], "city": ["Bengaluru"]}).to_csv(raw_dir / "riders.csv", index=False)
    pd.DataFrame({"customer_id": ["C1"], "experiment_group": ["control"], "assigned_at": ["2026-09-28"]}).to_csv(raw_dir / "experiment_assignment.csv", index=False)
    pd.DataFrame({"hour": [0], "rider_cost_per_order": [58.0]}).to_csv(raw_dir / "cost_rider_by_hour.csv", index=False)
    (raw_dir / "cost_sheet.json").write_text('{"gross_margin_on_goods": 0.22}', encoding="utf-8")

    audit = run_pipeline(raw_dir, proc_dir, rep_dir)
    assert (proc_dir / "orders_cleaned.csv").exists()
    assert (proc_dir / "orders_delivered.csv").exists()
    assert (proc_dir / "refunds_cleaned.csv").exists()
    assert (rep_dir / "data_quality_report.json").exists()
    assert (rep_dir / "data_quality_report.md").exists()
    assert (rep_dir / "cleaning_summary.csv").exists()

    cleaned_df = pd.read_csv(proc_dir / "orders_cleaned.csv")
    delivered_df = pd.read_csv(proc_dir / "orders_delivered.csv")
    refunds_df = pd.read_csv(proc_dir / "refunds_cleaned.csv")
    assert len(cleaned_df) == len(delivered_df) + len(refunds_df) == audit["cleaned_transaction_rows_delivered_plus_refunds"]
    assert delivered_df["order_id"].is_unique
    assert refunds_df["refund_parent_found"].all()
    report_json = json.loads((rep_dir / "data_quality_report.json").read_text(encoding="utf-8"))
    assert report_json["data_quality_checks"]["unmatched_customer_ids"] == 0
