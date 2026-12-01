"""Builds data/bangkok.db from the Inside Airbnb Bangkok files (snapshot 22 Sep 2026, CC BY 4.0, insideairbnb.com).

    python scripts/build_data.py <folder with listings.csv.gz, calendar.csv.gz, reviews.csv, neighbourhoods.csv>

Keeps what a business analyst needs and drops long text, photos and URLs so the database stays small."""
import ast
import lzma
import shutil
import sqlite3
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "bangkok.db"
TOP_AMENITIES = 60


def money(v):
    try:
        return float(str(v).replace("$", "").replace(",", "")) if v not in (None, "") and str(v) != "nan" else None
    except ValueError:
        return None


def percent(v):
    try:
        return float(str(v).rstrip("%")) if v not in (None, "") and str(v) not in ("nan", "N/A") else None
    except ValueError:
        return None


def flag(v):
    return {"t": 1, "f": 0}.get(str(v)) if v not in (None, "") else None


def amenities(v):
    try:
        items = ast.literal_eval(v) if isinstance(v, str) else []
    except (ValueError, SyntaxError):
        return []
    return list(dict.fromkeys(str(a).strip() for a in items if str(a).strip())) if isinstance(items, list) else []


def drop_empty(df):
    return df[[c for c in df.columns if df[c].notna().any()]]


def build(src):
    src = Path(src)
    L = pd.read_csv(src / "listings.csv.gz", low_memory=False)
    L = L[L["price"].map(money).fillna(0) > 0].copy()          # listings without a price can't be analysed
    H = L.drop_duplicates("host_id")
    hosts = pd.DataFrame({
        "host_id": H["host_id"], "years_as_host": H["hosts_time_as_host_years"],
        "is_superhost": H["host_is_superhost"].map(flag).astype("Int64"),
        "identity_verified": H["host_identity_verified"].map(flag).astype("Int64"),
        "response_rate_pct": H["host_response_rate"].map(percent), "acceptance_rate_pct": H["host_acceptance_rate"].map(percent),
        "listings_count": H["calculated_host_listings_count"]})

    listings = pd.DataFrame({
        "listing_id": L["id"], "host_id": L["host_id"], "neighbourhood": L["neighbourhood_cleansed"],
        "latitude": L["latitude"].round(5), "longitude": L["longitude"].round(5),
        "property_type": L["property_type"], "room_type": L["room_type"], "accommodates": L["accommodates"],
        "bedrooms": L["bedrooms"], "beds": L["beds"], "bathrooms": L["bathrooms"],
        "price_thb": L["price"].map(money), "minimum_nights": L["minimum_nights"],
        "availability_30": L["availability_30"], "availability_365": L["availability_365"],
        "number_of_reviews": L["number_of_reviews"], "reviews_last_12m": L["number_of_reviews_ltm"],
        "first_review": L["first_review"], "last_review": L["last_review"],
        "rating": L["review_scores_rating"], "rating_cleanliness": L["review_scores_cleanliness"],
        "rating_location": L["review_scores_location"], "rating_value": L["review_scores_value"],
        "instant_bookable": L["instant_bookable"].map(flag).astype("Int64"),
        "est_occupancy_days_12m": L["estimated_occupancy_l365d"], "est_revenue_thb_12m": L["estimated_revenue_l365d"],
    })

    hoods = pd.read_csv(src / "neighbourhoods.csv")[["neighbourhood"]].drop_duplicates()
    hoods = pd.concat([hoods, listings[["neighbourhood"]]]).drop_duplicates()

    R = pd.read_csv(src / "reviews.csv").rename(columns={"date": "review_date"})
    R = R[R["listing_id"].isin(set(listings["listing_id"]))]

    A = L[["id", "amenities"]].copy()
    A["amenity"] = A["amenities"].map(amenities)
    A = A.explode("amenity").dropna(subset=["amenity"]).rename(columns={"id": "listing_id"})[["listing_id", "amenity"]]
    A = A[A["amenity"].isin(A["amenity"].value_counts().head(TOP_AMENITIES).index)]

    cal = pd.DataFrame({"listing_id": pd.Series(dtype="int64"), "month": pd.Series(dtype="str"),
                        "days_in_month": pd.Series(dtype="int64"), "days_available": pd.Series(dtype="int64")})
    if (src / "calendar.csv.gz").exists():            # next 12 months of availability, summed per month
        C = pd.read_csv(src / "calendar.csv.gz", usecols=["listing_id", "date", "available"])
        C = C[C["listing_id"].isin(set(listings["listing_id"]))]
        C["month"] = C["date"].str[:7]
        C["avail"] = (C["available"] == "t").astype(int)
        cal = C.groupby(["listing_id", "month"]).agg(days_in_month=("date", "size"),
                                                     days_available=("avail", "sum")).reset_index()

    hosts, listings = drop_empty(hosts), drop_empty(listings)   # this snapshot leaves some columns blank
    OUT.parent.mkdir(exist_ok=True)
    OUT.unlink(missing_ok=True)
    con = sqlite3.connect(OUT)
    for name, df in (("neighbourhoods", hoods), ("hosts", hosts), ("listings", listings), ("reviews", R),
                     ("amenities", A), ("calendar_monthly", cal)):
        df.to_sql(name, con, index=False)
    con.executescript("""
        CREATE UNIQUE INDEX ix_listings ON listings(listing_id);
        CREATE INDEX ix_listings_host ON listings(host_id);
        CREATE INDEX ix_listings_hood ON listings(neighbourhood);
        CREATE INDEX ix_reviews ON reviews(listing_id, review_date);
        CREATE INDEX ix_amenities ON amenities(amenity, listing_id);
        CREATE INDEX ix_calendar ON calendar_monthly(listing_id, month);
        VACUUM;""")
    con.close()
    with open(OUT, "rb") as f, lzma.open(str(OUT) + ".xz", "wb", preset=9) as g:     # ~3x smaller than the db
        shutil.copyfileobj(f, g)
    return {n: len(d) for n, d in (("listings", listings), ("hosts", hosts), ("reviews", R), ("amenities", A),
                                   ("calendar_monthly", cal), ("neighbourhoods", hoods))}


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else "."))
