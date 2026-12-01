"""What the agents are told about the Bangkok data (Inside Airbnb, snapshot 22 Sep 2026, CC BY 4.0)."""
import agents

NAME = "Inside Airbnb's Bangkok data (snapshot 22 Sep 2026)"

DESCRIBE = {
    "listings": "one row per Airbnb listing: neighbourhood, room/property type, size, nightly price_thb, reviews, "
                "ratings (0-5), est_occupancy_days_12m and est_revenue_thb_12m",
    "hosts": "one row per host: years_as_host, is_superhost (0/1), identity_verified (0/1), listings_count",
    "neighbourhoods": "the 50 Bangkok districts (e.g. Vadhana, Khlong Toei, Sathon, Bang Rak)",
    "reviews": "one row per guest review with its review_date (2011-2026): a proxy for stays over time",
    "amenities": "one row per listing per amenity (60 most common, e.g. 'Pool', 'Gym', 'Wifi', 'Kitchen')",
    "calendar_monthly": "next 12 months from 25 Sep 2026: days_available to book per listing per month (YYYY-MM)",
}

NOTES = """Notes about this data:
- Prices are nightly, in Thai baht (THB). A few listings have extreme prices (up to 1.1 million THB): for averages,
  keep price_thb <= 50000 and say so in a column name such as avg_price_thb_under_50k.
- rating columns are 0-5 and NULL when a listing has no reviews; filter rating IS NOT NULL for averages.
- est_occupancy_days_12m and est_revenue_thb_12m are Inside Airbnb estimates for the last 12 months.
- reviews: strftime('%Y-%m', review_date) or substr(review_date, 1, 4) for trends; each row is one review.
- calendar_monthly: booked or blocked days = days_in_month - days_available; occupancy proxy =
  1 - SUM(days_available) * 1.0 / SUM(days_in_month).
- amenities: filter with amenity = 'Pool' etc. Compare listings WITH vs WITHOUT using EXISTS / NOT EXISTS.
- hosts.listings_count > 1 means a multi-listing (often commercial) host. Join listings to hosts USING (host_id).
- Use * 1.0 to avoid integer division."""

EXAMPLES = [
    "Which 10 neighbourhoods have the most listings, and what's their average nightly price?",
    "Do listings with a pool charge more per night than listings without one?",
    "How has the number of reviews per year changed since 2015?",
    "Are superhosts rated higher than other hosts?",
    "Which months over the next year look most booked?",
    "What share of listings belongs to hosts with more than 10 listings?",
    "Entire homes vs private rooms: average price, rating and estimated revenue",
    "Top 10 neighbourhoods by average estimated revenue per listing",
]


CAVEATS = ("The snapshot was taken on 25 Sep 2026, so 2026 is a partial year (about 9 months): say so when "
           "comparing 2026 with full years. Prices are nightly, in Thai baht (THB).")


def install():
    agents.DATASET.update({"name": NAME, "notes": NOTES + "\n- " + CAVEATS, "describe": DESCRIBE, "caveats": CAVEATS})
