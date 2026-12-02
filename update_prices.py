"""Fetch Spices Board auction data and reported Kerala DES cardamom prices."""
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
    "User-Agent": "Mozilla/5.0 (compatible; KeralaCardamomPriceTracker/2.0; public farmer information page)"
}


def num(value):
    """Parse a numeric table cell, rejecting empty/non-numeric values."""
    cleaned = re.sub(r"[^\d.\-]", "", str(value).replace(",", ""))
    if not cleaned or cleaned in {"-", ".", "-."}:
        raise ValueError(f"not a number: {value!r}")
    return float(cleaned)


def parse_auction_date(value):
    return dt.datetime.strptime(value.strip(), "%d-%b-%Y").date()


def fetch_sessions(want_days=8, max_pages=30):
    """Read the Spices Board small-cardamom table, following archive pages."""
    rows = []
    seen = set()
    session = requests.Session()
    session.headers.update(HDR)

    for page in range(max_pages):
        params = {"page": page} if page else None
        response = session.get(URL, params=params, timeout=40)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")

        # The small-cardamom archive has nine columns. Ignore the separate
        # large-cardamom table and any search/form tables.
        page_rows = 0
        for tr in soup.select("table tr"):
            cells = [cell.get_text(" ", strip=True) for cell in tr.find_all(["td", "th"])]
            if len(cells) != 9:
                continue
            try:
                auction_date = parse_auction_date(cells[1])
                sold = num(cells[5])
                maximum = num(cells[6])
                average = num(cells[8])
            except (ValueError, IndexError):
                continue
            if sold <= 0 or maximum <= 0 or average <= 0:
                continue
            key = (auction_date.isoformat(), cells[2].strip())
            if key in seen:
                continue
            seen.add(key)
            rows.append({"date": auction_date, "sold": sold, "max": maximum, "avg": average})
            page_rows += 1

        unique_days = {row["date"] for row in rows}
        if len(unique_days) >= want_days:
            break
        # Stop if archive pagination returned no auction records.
        if page_rows == 0:
            break

    if not rows:
        raise RuntimeError("No small-cardamom auction rows found; Spices Board page layout may have changed")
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
            "avg": round(sum(item["avg"] * item["sold"] for item in sessions) / quantity_sold),
            "max": round(max(item["max"] for item in sessions)),
            "sold": round(quantity_sold, 1),
            "auctions": len(sessions),
        })
    return sorted(result, key=lambda item: item["d"])


DISTRICT_NAMES = [
    "Thiruvananthapuram", "Kollam", "Pathanamthitta", "Alappuzha",
    "Kottayam", "Idukki", "Ernakulam", "Thrissur", "Palakkad",
    "Malappuram", "Kozhikode", "Wayanad", "Kannur", "Kasaragod",
]
ECOSTAT_URL = "https://ecostat.kerala.gov.in/dataset/71"


def clean_header(value):
    return re.sub(r"[^a-z]", "", str(value).lower())


def parse_market_date(value):
    value = str(value).strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d-%b-%Y", "%m/%d/%Y"):
        try:
            return dt.datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    return None


def to_rupees_per_kg(value, item, unit):
    amount = num(value)
    marker = (str(item) + " " + str(unit)).lower()
    if "quintal" in marker or "100 kg" in marker:
        return amount / 100
    if "kg" in marker or "k.g" in marker:
        return amount
    return None


def empty_districts():
    return [{"name": name, "min": None, "avg": None, "max": None,
             "change": None, "date": None, "centres": 0, "status": "unavailable"}
            for name in DISTRICT_NAMES]


def fetch_ecostat_districts():
    """Fetch reported cardamom wholesale prices from Kerala DES MI dataset.

    The dataset is the department's public daily market-intelligence table.
    Search variants are tried because the public Data Explorer's search
    parameter has changed between portal releases. No synthetic prices are
    generated: districts without a matching current cardamom row stay blank.
    """
    session = requests.Session()
    session.headers.update(HDR)
    candidates = [
        (ECOSTAT_URL, {"search": "Cardamom"}),
        (ECOSTAT_URL, {"search_api_fulltext": "Cardamom"}),
        (ECOSTAT_URL, {"q": "Cardamom"}),
        (ECOSTAT_URL, None),
    ]
    records = []
    last_error = None
    for url, params in candidates:
        try:
            response = session.get(url, params=params, timeout=40)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            for table in soup.find_all("table"):
                rows = table.find_all("tr")
                if len(rows) < 2:
                    continue
                headers = [clean_header(c.get_text(" ", strip=True))
                           for c in rows[0].find_all(["th", "td"])]
                if not headers:
                    continue
                aliases = {
                    "date": ("date", "pricedate"),
                    "district": ("district",),
                    "centre": ("centre", "center", "marketcentre", "marketcenter"),
                    "item": ("item", "commodity", "itemname"),
                    "price": ("price", "currentprice"),
                    "unit": ("priceunit", "unit"),
                    "previous": ("prevdayprice", "previousdayprice"),
                }
                positions = {}
                for key, names in aliases.items():
                    for i, header in enumerate(headers):
                        if header in names:
                            positions[key] = i
                            break
                if not all(k in positions for k in ("date", "district", "item", "price")):
                    continue
                for tr in rows[1:]:
                    cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
                    if len(cells) <= max(positions.values()):
                        continue
                    item = cells[positions["item"]]
                    item_low = item.lower()
                    if "cardamom" not in item_low or "white" in item_low:
                        continue
                    date = parse_market_date(cells[positions["date"]])
                    district = cells[positions["district"]].strip().title()
                    if not date or district not in DISTRICT_NAMES:
                        continue
                    unit = cells[positions["unit"]] if "unit" in positions else ""
                    price = to_rupees_per_kg(cells[positions["price"]], item, unit)
                    if price is None or not (0 < price < 20000):
                        continue
                    previous = None
                    if "previous" in positions:
                        raw_prev = cells[positions["previous"]]
                        try:
                            previous = to_rupees_per_kg(raw_prev, item, unit)
                        except ValueError:
                            previous = None
                    centre = cells[positions["centre"]].strip() if "centre" in positions else district
                    records.append({"date": date, "district": district, "centre": centre,
                                    "item": item, "price": price, "previous": previous})
            if records:
                break
        except Exception as exc:
            last_error = exc

    if not records:
        print(f"::warning::No cardamom district rows could be parsed from Kerala DES dataset; district prices will show as unavailable. {last_error or ''}")
        return empty_districts(), None

    by_district = defaultdict(list)
    for row in records:
        by_district[row["district"]].append(row)

    result = []
    latest_dates = []
    for name in DISTRICT_NAMES:
        rows = by_district.get(name, [])
        if not rows:
            result.append({"name": name, "min": None, "avg": None, "max": None,
                           "change": None, "date": None, "centres": 0,
                           "status": "unavailable"})
            continue
        latest_date = max(row["date"] for row in rows)
        age_days = (dt.datetime.now(IST).date() - latest_date).days
        if age_days < 0 or age_days > 7:
            result.append({"name": name, "min": None, "avg": None, "max": None,
                           "change": None, "date": None, "centres": 0,
                           "status": "unavailable"})
            continue
        latest_rows = [row for row in rows if row["date"] == latest_date]
        values = [row["price"] for row in latest_rows]
        previous_values = [row["previous"] for row in latest_rows if row["previous"] is not None and row["previous"] > 0]
        average = sum(values) / len(values)
        change = None
        if previous_values:
            previous_average = sum(previous_values) / len(previous_values)
            change = round((average - previous_average) / previous_average * 100, 2)
        result.append({
            "name": name,
            "min": round(min(values), 2),
            "avg": round(average, 2),
            "max": round(max(values), 2),
            "change": change,
            "date": latest_date.isoformat(),
            "centres": len({row["centre"] for row in latest_rows}),
            "status": "reported",
            "source": ECOSTAT_URL,
        })
        latest_dates.append(latest_date)
    return result, max(latest_dates).isoformat() if latest_dates else None


def main():
    days = daily(fetch_sessions())
    if len(days) < 2:
        raise RuntimeError("Fewer than two auction dates found; refusing to replace good data")

    latest, previous = days[-1], days[-2]
    today = dt.datetime.now(IST).date()
    age = (today - dt.date.fromisoformat(latest["d"])).days
    if age < 0 or age > 5:
        raise RuntimeError(f"Latest auction date is {latest['d']} ({age} days from today); refusing stale or future data")

    districts, districts_updated = fetch_ecostat_districts()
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
        "trend": [{"d": item["d"], "avg": item["avg"], "max": item["max"]} for item in days[-7:]],
        "districts_updated": districts_updated,
        "districts": districts,
    }
    # Average only the districts with current, reported cardamom observations.
    reported = [item["avg"] for item in districts if item.get("avg") is not None]
    data["districts_mean"] = round(sum(reported) / len(reported), 2) if reported else None
    data["district_source"] = ECOSTAT_URL

    with open(OUT, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
    print(f"Updated {OUT}: last auction {latest['d']}, average Rs {latest['avg']}/kg")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"::error::{exc}", file=sys.stderr)
        raise
