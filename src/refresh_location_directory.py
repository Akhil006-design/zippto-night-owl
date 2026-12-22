"""Refresh and validate the offline Global Location Directory from GeoNames (CC BY 4.0)."""
from __future__ import annotations

import argparse
import io
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

GEONAMES_CITIES_URL = "https://download.geonames.org/export/dump/cities15000.zip"
GEONAMES_IN_URL = "https://download.geonames.org/export/dump/IN.zip"
GEONAMES_ADMIN1_URL = "https://download.geonames.org/export/dump/admin1CodesASCII.txt"
GEONAMES_COUNTRY_URL = "https://download.geonames.org/export/dump/countryInfo.txt"

CONTINENT_NAMES = {
    "AF": "Africa",
    "AN": "Antarctica",
    "AS": "Asia",
    "EU": "Europe",
    "NA": "North America",
    "OC": "Oceania",
    "SA": "South America",
}

# Canonical Zippto Night Owl analytics cities (exact Stage 01/02 coverage)
ZIPPTO_CITY_KEYS = {
    ("Bengaluru", "IN"),
    ("Mumbai", "IN"),
    ("Hyderabad", "IN"),
    ("Gurugram", "IN"),
}

# GeoNames alternate/historical names -> canonical Zippto names
NAME_NORMALIZATION = {
    ("Bangalore", "IN"): "Bengaluru",
    ("Gurgaon", "IN"): "Gurugram",
}

# GeoNames uses "Andaman and Nicobar" / "NCT" / etc.; normalize India admin1 labels if needed
INDIA_ADMIN1_ALIASES = {
    "Andaman and Nicobar": "Andaman and Nicobar Islands",
    "Delhi": "Delhi (NCT)",
    "National Capital Territory of Delhi": "Delhi (NCT)",
    "Dadra and Nagar Haveli and Daman and Diu": "Dadra and Nagar Haveli and Daman and Diu",
    "Jammu and Kashmir": "Jammu and Kashmir",
    "Laccadives": "Lakshadweep",
    "Pondicherry": "Puducherry",
    "Orissa": "Odisha",
    "Uttaranchal": "Uttarakhand",
}


def _download_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "ZipptoNightOwl-LocationDirectory/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def build_location_directory(output_dir: Path) -> pd.DataFrame:
    """Download GeoNames cities15000, admin1, and countryInfo, then validate and save locally."""
    output_dir.mkdir(parents=True, exist_ok=True)

    country_raw = _download_bytes(GEONAMES_COUNTRY_URL).decode("utf-8")
    country_lines = [line for line in country_raw.splitlines() if line and not line.startswith("#")]
    country_df = pd.read_csv(
        io.StringIO("\n".join(country_lines)),
        sep="\t",
        header=None,
        usecols=[0, 4, 8],
        names=["country_code", "country_name", "continent_code"],
        dtype=str,
        keep_default_na=False,
    )
    country_df["continent"] = country_df["continent_code"].map(CONTINENT_NAMES).fillna("Other")

    admin1_raw = _download_bytes(GEONAMES_ADMIN1_URL).decode("utf-8")
    admin1_df = pd.read_csv(
        io.StringIO(admin1_raw),
        sep="\t",
        header=None,
        usecols=[0, 1],
        names=["admin1_key", "state_province"],
        dtype=str,
        keep_default_na=False,
    )

    cities_zip = _download_bytes(GEONAMES_CITIES_URL)
    with zipfile.ZipFile(io.BytesIO(cities_zip)) as zf:
        with zf.open("cities15000.txt") as f:
            cities_df = pd.read_csv(
                f,
                sep="\t",
                header=None,
                usecols=[0, 1, 2, 4, 5, 8, 10, 14, 17],
                names=[
                    "geoname_id",
                    "city_name",
                    "ascii_name",
                    "latitude",
                    "longitude",
                    "country_code",
                    "admin1_code",
                    "population",
                    "timezone",
                ],
                dtype={
                    "geoname_id": int,
                    "city_name": str,
                    "ascii_name": str,
                    "latitude": float,
                    "longitude": float,
                    "country_code": str,
                    "admin1_code": str,
                    "population": int,
                    "timezone": str,
                },
                keep_default_na=False,
            )

    cities_df["admin1_key"] = cities_df["country_code"] + "." + cities_df["admin1_code"]
    # Ensure all 28 Indian states & 8 UTs are represented (e.g., Lakshadweep where capital < 15k pop)
    in_admin1_keys = set(admin1_df.loc[admin1_df["admin1_key"].str.startswith("IN."), "admin1_key"])
    present_in_keys = set(cities_df.loc[cities_df["country_code"] == "IN", "admin1_key"])
    missing_in_keys = in_admin1_keys - present_in_keys
    if missing_in_keys:
        in_zip = _download_bytes(GEONAMES_IN_URL)
        with zipfile.ZipFile(io.BytesIO(in_zip)) as zf:
            with zf.open("IN.txt") as f:
                in_all = pd.read_csv(
                    f,
                    sep="\t",
                    header=None,
                    usecols=[0, 1, 2, 4, 5, 6, 8, 10, 14, 17],
                    names=[
                        "geoname_id", "city_name", "ascii_name", "latitude", "longitude",
                        "feature_class", "country_code", "admin1_code", "population", "timezone",
                    ],
                    dtype={
                        "geoname_id": int, "city_name": str, "ascii_name": str,
                        "latitude": float, "longitude": float, "feature_class": str,
                        "country_code": str, "admin1_code": str, "population": int, "timezone": str,
                    },
                    keep_default_na=False,
                )
        in_all["admin1_key"] = in_all["country_code"] + "." + in_all["admin1_code"]
        supplement = (
            in_all.loc[(in_all["feature_class"] == "P") & (in_all["admin1_key"].isin(missing_in_keys))]
            .sort_values("population", ascending=False)
            .drop_duplicates(subset=["admin1_key"], keep="first")
            .drop(columns=["feature_class"])
        )
        if not supplement.empty:
            cities_df = pd.concat([cities_df, supplement], ignore_index=True)

    merged = cities_df.merge(country_df[["country_code", "country_name", "continent"]], on="country_code", how="left")
    merged = merged.merge(admin1_df, on="admin1_key", how="left")

    merged["state_province"] = merged["state_province"].replace("", pd.NA).fillna("Administrative Region Not Listed")
    in_mask = merged["country_code"] == "IN"
    merged.loc[in_mask, "state_province"] = merged.loc[in_mask, "state_province"].replace(INDIA_ADMIN1_ALIASES)

    # Normalize Bangalore->Bengaluru and Gurgaon->Gurugram for Zippto matching
    for (old_name, cc), new_name in NAME_NORMALIZATION.items():
        m = (merged["city_name"] == old_name) & (merged["country_code"] == cc)
        merged.loc[m, "city_name"] = new_name
        merged.loc[m, "ascii_name"] = new_name

    # Mark Zippto analytics availability strictly for the 4 operational cities
    merged["analytics_status"] = "Location Directory Only"
    for city_name, cc in ZIPPTO_CITY_KEYS:
        m = (merged["city_name"] == city_name) & (merged["country_code"] == cc)
        merged.loc[m, "analytics_status"] = "Zippto Analytics Available"

    # Sort by population descending so popular cities appear first, and deduplicate exact (city, state, country)
    merged = merged.sort_values(["population", "city_name"], ascending=[False, True])
    merged = merged.drop_duplicates(subset=["city_name", "state_province", "country_code"], keep="first")

    # Add disambiguation label for duplicate city names
    name_counts = merged["city_name"].value_counts()
    merged["has_duplicate_name"] = merged["city_name"].map(name_counts) > 1
    merged["display_label"] = merged.apply(
        lambda r: f"{r['city_name']} ({r['state_province']}, {r['country_name']})"
        if r["has_duplicate_name"]
        else f"{r['city_name']}, {r['country_name']}",
        axis=1,
    )

    cols = [
        "geoname_id",
        "city_name",
        "ascii_name",
        "state_province",
        "country_code",
        "country_name",
        "continent",
        "latitude",
        "longitude",
        "population",
        "timezone",
        "analytics_status",
        "has_duplicate_name",
        "display_label",
    ]
    out_df = merged[cols].reset_index(drop=True)
    out_csv = output_dir / "global_cities.csv"
    out_df.to_csv(out_csv, index=False, encoding="utf-8")

    license_md = output_dir / "LOCATION_DIRECTORY_LICENSE.md"
    license_md.write_text(
        "# Global Location Directory Attribution & License\n\n"
        "- **Source:** GeoNames (`cities15000.zip`, `admin1CodesASCII.txt`, `countryInfo.txt`)\n"
        "- **URL:** https://download.geonames.org/export/dump/\n"
        "- **License:** Creative Commons Attribution 4.0 International (CC BY 4.0) — https://creativecommons.org/licenses/by/4.0/\n"
        "- **Usage:** Stored locally for offline browsing in `data/reference/global_cities.csv`, completely separate from Stage 01 and Stage 02 analytical files.\n",
        encoding="utf-8",
    )
    return out_df


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh offline Global Location Directory from GeoNames")
    parser.add_argument("--output-dir", type=Path, default=Path("data/reference"))
    args = parser.parse_args()
    df = build_location_directory(args.output_dir)
    india = df.loc[df["country_code"] == "IN"]
    zippto = df.loc[df["analytics_status"] == "Zippto Analytics Available"]
    print(f"Global cities saved: {len(df):,} across {df['country_name'].nunique()} countries")
    print(f"India cities: {len(india):,} across {india['state_province'].nunique()} states/UTs")
    print(f"Zippto Analytics Available cities: {sorted(zippto['city_name'].tolist())}")


if __name__ == "__main__":
    main()
