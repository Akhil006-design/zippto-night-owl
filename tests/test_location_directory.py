"""Tests for the offline Global Location Directory (India 28+8, worldwide, disambiguation, coverage)."""
from __future__ import annotations

import pandas as pd

from dashboard.app import _resolve_smart_search
from dashboard.location_directory import (
    DIRECTORY_CSV,
    build_map_subset,
    filter_directory,
    find_nearby_cities,
    format_location_profile,
    get_country_overview,
    get_popular_labels,
    load_location_directory,
    paginate_directory,
)


def test_india_all_states_and_uts_covered():
    df = load_location_directory(DIRECTORY_CSV)
    india = df.loc[df["country_code"] == "IN"]
    # 28 states + 8 union territories = 36
    assert india["state_province"].nunique() == 36
    for state in ["Kerala", "Tamil Nadu", "Karnataka", "Maharashtra", "Lakshadweep", "Ladakh", "Delhi (NCT)"]:
        assert state in set(india["state_province"])
    for city in ["Kochi", "Thiruvananthapuram", "Chennai", "Coimbatore", "Bengaluru", "Mysuru", "Mumbai", "Pune"]:
        assert city in set(india["city_name"])


def test_worldwide_major_cities_and_cascading_filters():
    df = load_location_directory(DIRECTORY_CSV)
    assert df["country_name"].nunique() >= 200
    for city, cc in [("London", "GB"), ("Paris", "FR"), ("Tokyo", "JP"), ("Dubai", "AE"), ("Sydney", "AU"), ("Toronto", "CA")]:
        match = df.loc[(df["city_name"] == city) & (df["country_code"] == cc)]
        assert not match.empty, f"Missing {city}, {cc}"

    # Cascading filter: Asia -> India -> Kerala -> partial 'Koc'
    res = filter_directory(df, continent="Asia", country="India", state_province="Kerala", query="Koc")
    assert "Kochi" in set(res["city_name"])
    page1, total_pages = paginate_directory(df, page_num=1, page_size=25)
    assert len(page1) == 25
    assert total_pages > 100


def test_duplicate_city_names_disambiguated():
    df = load_location_directory(DIRECTORY_CSV)
    hyderabads = df.loc[df["city_name"] == "Hyderabad"]
    assert len(hyderabads) >= 2  # India & Pakistan
    assert hyderabads["has_duplicate_name"].all()
    assert hyderabads["display_label"].is_unique


def test_zippto_analytics_vs_directory_only_distinction():
    df = load_location_directory(DIRECTORY_CSV)
    zippto_rows = df.loc[df["analytics_status"] == "Zippto Analytics Available"]
    assert set(zippto_rows["city_name"]) == {"Bengaluru", "Mumbai", "Hyderabad", "Gurugram"}
    assert set(zippto_rows["country_code"]) == {"IN"}

    kochi = df.loc[(df["city_name"] == "Kochi") & (df["country_code"] == "IN")].iloc[0]
    prof = format_location_profile(kochi)
    assert prof["analytics_status"] == "Location Directory Only"
    assert prof["timezone"] == "Asia/Kolkata"
    assert prof["population"] > 0

    popular = get_popular_labels(df)
    assert len(popular) >= 10


def test_smart_search_handles_directory_only_cities():
    df = load_location_directory(DIRECTORY_CSV)
    answers = pd.DataFrame(columns=["question_number", "metric_name", "final_value", "unit"])
    res = _resolve_smart_search("Kochi", ["Bengaluru", "Gurugram", "Hyderabad", "Mumbai"], answers, directory=df)
    assert res["kind"] == "directory"
    assert "Location Directory Only" in res["summary"]


def test_nearby_cities_country_overview_and_map_subset():
    df = load_location_directory(DIRECTORY_CSV)
    blr = df.loc[(df["city_name"] == "Bengaluru") & (df["country_code"] == "IN")].iloc[0]

    nearby = find_nearby_cities(df, float(blr["latitude"]), float(blr["longitude"]), int(blr["geoname_id"]), max_km=200.0, limit=10)
    assert len(nearby) == 10
    assert int(blr["geoname_id"]) not in set(nearby["geoname_id"])
    assert (nearby["distance_km"] > 0).all()
    assert (nearby["distance_km"] <= 200.0).all()
    assert "Karnataka" in set(nearby["state_province"])

    ov_in = get_country_overview(df, "India")
    assert ov_in["total_cities"] == 3760
    assert ov_in["admin_regions"] == 36
    assert set(ov_in["zippto_analytics_cities"]) == {"Bengaluru", "Mumbai", "Hyderabad", "Gurugram"}

    ov_jp = get_country_overview(df, "Japan")
    assert ov_jp["total_cities"] > 100
    assert ov_jp["zippto_analytics_cities"] == []

    kochi = df.loc[(df["city_name"] == "Kochi") & (df["country_code"] == "IN")].iloc[0]
    subset = build_map_subset(df, selected_geoname_id=int(kochi["geoname_id"]), max_markers=100)
    assert len(subset) == 100
    assert int(kochi["geoname_id"]) in set(subset["geoname_id"])
    assert set(subset.loc[subset["analytics_status"] == "Zippto Analytics Available", "city_name"]) == {
        "Bengaluru", "Mumbai", "Hyderabad", "Gurugram"
    }
