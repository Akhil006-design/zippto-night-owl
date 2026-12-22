"""Offline Global Location Directory service for City Explorer and Smart Search."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
DIRECTORY_CSV = ROOT_DIR / "data" / "reference" / "global_cities.csv"

POPULAR_LOCATIONS = [
    ("Bengaluru", "IN"),
    ("Mumbai", "IN"),
    ("Hyderabad", "IN"),
    ("Gurugram", "IN"),
    ("Kochi", "IN"),
    ("Chennai", "IN"),
    ("New York City", "US"),
    ("London", "GB"),
    ("Paris", "FR"),
    ("Tokyo", "JP"),
    ("Dubai", "AE"),
    ("Sydney", "AU"),
    ("Toronto", "CA"),
]


@st.cache_data(show_spinner="Loading offline Global Location Directory...")
def load_location_directory(csv_path: Path = DIRECTORY_CSV) -> pd.DataFrame:
    """Load the locally stored GeoNames location directory."""
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Location directory not found at {csv_path}. Run `python -m src.refresh_location_directory`."
        )
    return pd.read_csv(csv_path)


def filter_directory(
    directory: pd.DataFrame,
    continent: str = "All",
    country: str = "All",
    state_province: str = "All",
    query: str = "",
) -> pd.DataFrame:
    """Filter global cities by cascading geography and partial city/state/country search."""
    df = directory
    if continent != "All":
        df = df.loc[df["continent"] == continent]
    if country != "All":
        df = df.loc[df["country_name"] == country]
    if state_province != "All":
        df = df.loc[df["state_province"] == state_province]
    q = query.strip().casefold()
    if q:
        mask = (
            df["city_name"].astype(str).str.casefold().str.contains(q, regex=False)
            | df["ascii_name"].astype(str).str.casefold().str.contains(q, regex=False)
            | df["state_province"].astype(str).str.casefold().str.contains(q, regex=False)
            | df["country_name"].astype(str).str.casefold().str.contains(q, regex=False)
        )
        df = df.loc[mask]
    return df


def paginate_directory(df: pd.DataFrame, page_num: int, page_size: int = 25) -> tuple[pd.DataFrame, int]:
    """Return a single page slice and total page count for efficient browsing."""
    total_pages = max(1, (len(df) + page_size - 1) // page_size)
    safe_page = max(1, min(page_num, total_pages))
    start = (safe_page - 1) * page_size
    return df.iloc[start : start + page_size], total_pages


def get_popular_labels(directory: pd.DataFrame) -> list[str]:
    """Return display labels for popular global & Indian cities present in the directory."""
    labels: list[str] = []
    for city, cc in POPULAR_LOCATIONS:
        match = directory.loc[(directory["city_name"] == city) & (directory["country_code"] == cc)]
        if match.empty:
            match = directory.loc[
                directory["city_name"].str.contains(city, case=False, regex=False)
                & (directory["country_code"] == cc)
            ]
        if not match.empty:
            labels.append(str(match.iloc[0]["display_label"]))
    return labels


def format_location_profile(row: pd.Series) -> dict[str, Any]:
    """Build a clean location profile dictionary strictly from verified directory columns."""
    pop = int(row["population"]) if pd.notna(row["population"]) and int(row["population"]) > 0 else None
    return {
        "city_name": str(row["city_name"]),
        "state_province": str(row["state_province"]),
        "country_name": str(row["country_name"]),
        "continent": str(row["continent"]),
        "latitude": float(row["latitude"]),
        "longitude": float(row["longitude"]),
        "population": pop,
        "timezone": str(row["timezone"]) if pd.notna(row["timezone"]) and str(row["timezone"]).strip() else "Not listed",
        "analytics_status": str(row["analytics_status"]),
        "display_label": str(row["display_label"]),
        "geoname_id": int(row["geoname_id"]),
    }


def find_nearby_cities(
    directory: pd.DataFrame,
    lat: float,
    lon: float,
    exclude_geoname_id: int,
    max_km: float = 300.0,
    limit: int = 8,
) -> pd.DataFrame:
    """Find nearby cities using vectorized Haversine distance on real GeoNames coordinates."""
    earth_radius_km = 6371.0
    lat1 = np.radians(lat)
    lon1 = np.radians(lon)
    lat2 = np.radians(directory["latitude"].to_numpy(dtype=float))
    lon2 = np.radians(directory["longitude"].to_numpy(dtype=float))

    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = np.sin(dlat / 2.0) ** 2 + np.cos(lat1) * np.cos(lat2) * (np.sin(dlon / 2.0) ** 2)
    dist_km = 2.0 * earth_radius_km * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))

    out = directory.loc[(directory["geoname_id"] != exclude_geoname_id) & (dist_km <= max_km)].copy()
    out["distance_km"] = np.round(dist_km[(directory["geoname_id"] != exclude_geoname_id) & (dist_km <= max_km)], 1)
    return out.sort_values(["distance_km", "population"], ascending=[True, False]).head(limit)


def get_country_overview(directory: pd.DataFrame, country_name: str) -> dict[str, Any]:
    """Summarize directory coverage and top cities for a selected country."""
    sub = directory.loc[directory["country_name"] == country_name]
    zippto_cities = sub.loc[sub["analytics_status"] == "Zippto Analytics Available", "city_name"].tolist()
    return {
        "country_name": country_name,
        "total_cities": int(len(sub)),
        "admin_regions": int(sub["state_province"].nunique()),
        "zippto_analytics_cities": zippto_cities,
        "top_cities": sub.sort_values("population", ascending=False)[
            ["city_name", "state_province", "population", "timezone", "analytics_status", "display_label"]
        ].head(10),
    }


def build_map_subset(
    dir_filtered: pd.DataFrame,
    selected_geoname_id: int | None = None,
    max_markers: int = 250,
) -> pd.DataFrame:
    """Cap map markers for fast rendering while always keeping Zippto cities and selected city."""
    if len(dir_filtered) <= max_markers:
        return dir_filtered.copy()

    must_keep = dir_filtered.loc[
        (dir_filtered["analytics_status"] == "Zippto Analytics Available")
        | (dir_filtered["geoname_id"] == selected_geoname_id)
    ]
    remaining_slots = max(0, max_markers - len(must_keep))
    others = (
        dir_filtered.loc[~dir_filtered["geoname_id"].isin(must_keep["geoname_id"])]
        .sort_values("population", ascending=False)
        .head(remaining_slots)
    )
    return pd.concat([must_keep, others], ignore_index=True)
