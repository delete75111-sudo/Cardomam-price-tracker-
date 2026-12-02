"""Fetch small-cardamom auction and explicitly identifiable district data from Spices Board."""
import datetime as dt
import json
import re
import sys
from collections import defaultdict
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

URL = "https://www.indianspices.com/marketing/price/domestic/daily-price-small.html"
OUT = "prices.json"
IST = ZoneInfo("Asia/Kolkata")
HDR = {
    "User-Agent": "Mozilla/5.0 (compatible; KeralaCardamomPriceTracker/3.0; public farmer information page)"
}

# Only district names that appear explicitly in an official auctioneer name
# are accepted. Do not infer a district from a town or auction centre.
DISTRICT_NAMES = [
    "Thiruvananthapuram", "Kollam", "Pathanamthitta", "Alappuzha",
    "Kottayam", "Idukki", "Ernakulam", "Thrissur", "Palakkad",
    "Malappuram", "Kozhikode", "Wayanad", "Kannur", "Kasaragod",
]


def num(value):
    """Parse a numeric table cell, rejecting empty/non-numeric values."""
    cleaned = re.sub(r"[^\d.\-]", "", str(value).replace(",", ""))
    if not cleaned or cleaned in {"-", ".", "-."}:
        raise ValueError(f"not a number: {value!r}")
    return float(cleaned)


def parse_auction_date(value):
    return dt.datetime.strptime(value.strip(), "%d-%b-%Y").date()


def fetch_sessions(want_days=8, max_pages=30):
    """Read the Spices Board small-cardamom archive."""
    rows = []
    seen = set()
    session = requests.Session()
    session.headers.update(HDR)

    for page in range(max_pages):
        params = {"page": page} if page else None
        response = session.get(URL, params=params, timeout=40)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        page_rows = 0

        for tr in soup.select("table tr"):
            cells = [cell.get_text(" ", strip=True)
                     for cell in tr.find_all(["td", "th"])]
            if len(cells) != 9:
                continue

            try:
                auction_date = parse_auction_date(cells[1])
                auctioneer = cells[2].strip()
                sold = num(cells[5])
                maximum = num(cells[6])
                minimum = num(cells[7])
                average = num(cells[8])
            except (ValueError, IndexError):
                continue

            if sold <= 0 or minimum <= 0 or maximum <= 0 or average <= 0:
                continue

            key = (auction_date.isoformat(), auctioneer)
            if key in seen:
                continue
            seen.add(key)

            rows.append({
                "date": auction_date,
                "auctioneer": auctioneer,
                "sold": sold,
                "min": minimum,
                "max": maximum,
                "avg": average,
            })
            page_rows += 1

        unique_days = {row["date"] for row in rows}
        if len(unique_days) >= want_days:
            break
        if page_rows == 0:
            break

    if not rows:
        raise RuntimeError(
            "No small-cardamom auction rows found; "
            "Spices Board page layout may have changed"
        )
    return rows


def daily(rows):
    """Calculate quantity-weighted daily averages across auctioneers."""
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["date"]].append(row)

    result = []
    for date, sessions in grouped.items():
        quantity_sold = sum(item["sold"] for item in sessions)
        if quantity_sold <= 0:
            continue
        result.append({
            "d": date.isoformat(),
            "avg": round(
                sum(item["avg"] * item["sold"] for item in sessions)
                / quantity_sold
            ),
            "max": round(max(item["max"] for item in sessions)),
            "sold": round(quantity_sold, 1),
            "auctions": len(sessions),
        })
    return sorted(result, key=lambda item: item["d"])


def district_from_auctioneer(auctioneer):
    """Return a district only when its name is explicitly in the auctioneer text."""
    text = str(auctioneer).casefold()
    for district in DISTRICT_NAMES:
        # Match a whole name, allowing punctuation/spacing around it.
        pattern = r"(?<![a-z])" + re.escape(district.casefold()) + r"(?![a-z])"
        if re.search(pattern, text):
            return district
    return None


def fetch_spices_board_districts(rows):
    """
    Group official auctioneer records by district only when the auctioneer
    name itself explicitly contains a Kerala district name.

    This is an auctioneer-attributed indicator, not a claim that every
    auctioneer's entire produce originated in that district.
    """
    grouped = defaultdict(list)
    for row in rows:
        district = district_from_auctioneer(row["auctioneer"])
        if district:
            grouped[district].append(row)

    districts = []
    latest_dates = []

    for district in DISTRICT_NAMES:
        district_rows = grouped.get(district, [])
        if not district_rows:
            continue

        latest_date = max(row["date"] for row in district_rows)
        latest_rows = [
            row for row in district_rows if row["date"] == latest_date
        ]
        quantity = sum(row["sold"] for row in latest_rows)
        if quantity <= 0:
            continue

        weighted_average = (
            sum(row["avg"] * row["sold"] for row in latest_rows) / quantity
        )

        districts.append({
            "name": district,
            "min": round(min(row["min"] for row in latest_rows), 2),
            "avg": round(weighted_average, 2),
            "max": round(max(row["max"] for row in latest_rows), 2),
            "change": None,
            "date": latest_date.isoformat(),
            "centres": len({row["auctioneer"] for row in latest_rows}),
            "status": "reported",
            "source": URL,
            "source_note": "Spices Board auctioneer name explicitly identifies this district",
        })
        latest_dates.append(latest_date)

    # Missing districts are intentionally omitted from the output.
    updated = max(latest_dates).isoformat() if latest_dates else None
    return districts, updated


def main():
    sessions = fetch_sessions()
    days = daily(sessions)

    if len(days) < 2:
        raise RuntimeError(
            "Fewer than two auction dates found; refusing to replace good data"
        )

    latest, previous = days[-1], days[-2]
    today = dt.datetime.now(IST).date()
    age = (today - dt.date.fromisoformat(latest["d"])).days
    if age < 0 or age > 5:
        raise RuntimeError(
            f"Latest auction date is {latest['d']} ({age} days from today); "
            "refusing stale or future data"
        )

    districts, districts_updated = fetch_spices_board_districts(sessions)

    data = {
        "updated": latest["d"],
        "fetched_at": dt.datetime.now(IST).isoformat(timespec="minutes"),
        "auction_source": URL,
        "auction": {
            "date": latest["d"],
            "avg": latest["avg"],
            "max": latest["max"],
            "prev_date": previous["d"],
            "prev_avg": previous["avg"],
            "quantity_sold": latest["sold"],
            "auction_count": latest["auctions"],
        },
        "trend": [
            {"d": item["d"], "avg": item["avg"], "max": item["max"]}
            for item in days[-7:]
        ],
        "districts_updated": districts_updated,
        "districts": districts,
        "district_source": URL,
    }

    # Average of the districts for which an official, explicitly attributable
    # auction record exists. No values are created for absent districts.
    reported = [item["avg"] for item in districts if item.get("avg") is not None]
    data["districts_mean"] = (
        round(sum(reported) / len(reported), 2) if reported else None
    )

    with open(OUT, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)

    print(
        f"Updated {OUT}: last auction {latest['d']}, "
        f"average Rs {latest['avg']}/kg"
    )
    print(
        f"Spices Board district entries found: {len(districts)} "
        "(districts without explicit evidence omitted)"
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"::error::{exc}", file=sys.stderr)
        raise
