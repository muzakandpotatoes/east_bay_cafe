#!/usr/bin/env python3
"""Fetch cafes in East Bay cities via Google Places API (New)."""
import csv
import json
import os
import pathlib
import sys
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).parent
PHOTOS_DIR = ROOT / "photos"
PHOTOS_PER_PLACE = 5
PHOTO_MAX_WIDTH = 1200


def load_api_key() -> str:
    env = ROOT / ".env"
    for line in env.read_text().splitlines():
        line = line.strip()
        if line.startswith("GOOGLE_MAPS_API_KEY"):
            _, _, val = line.partition("=")
            return val.strip().strip('"').strip("'")
    raise SystemExit("GOOGLE_MAPS_API_KEY not found in .env")


def post(url: str, body: dict, headers: dict) -> dict:
    data = json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


QUERIES = [
    # Oakland — tile by neighborhood to beat the 60-result cap
    "cafes in Downtown Oakland, CA",
    "cafes in Uptown Oakland, CA",
    "cafes in Temescal Oakland, CA",
    "cafes in Rockridge Oakland, CA",
    "cafes in Piedmont Avenue Oakland, CA",
    "cafes in Grand Lake Oakland, CA",
    "cafes in Lake Merritt Oakland, CA",
    "cafes in Fruitvale Oakland, CA",
    "cafes in Dimond Oakland, CA",
    "cafes in Laurel Oakland, CA",
    "cafes in Montclair Oakland, CA",
    "cafes in West Oakland, CA",
    "cafes in East Oakland, CA",
    "cafes in Jack London Square Oakland, CA",
    "cafes in Chinatown Oakland, CA",
    # Berkeley — tile too
    "cafes in Downtown Berkeley, CA",
    "cafes in North Berkeley, CA",
    "cafes in South Berkeley, CA",
    "cafes in West Berkeley, CA",
    "cafes in Elmwood Berkeley, CA",
    "cafes in Gourmet Ghetto Berkeley, CA",
    "cafes in Telegraph Avenue Berkeley, CA",
    "cafes in Solano Avenue Berkeley, CA",
    # Smaller cities
    "cafes in Piedmont, CA",
    "cafes in Albany, CA",
    "cafes in Kensington, CA",
    "cafes in El Cerrito, CA",
]


def search_text(api_key: str, query: str) -> list[dict]:
    url = "https://places.googleapis.com/v1/places:searchText"
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": "*",
    }
    results, token = [], None
    for page in range(3):
        body = {"textQuery": query, "includedType": "cafe", "pageSize": 20}
        if token:
            body["pageToken"] = token
            time.sleep(2)  # next_page_token needs a moment to become valid
        resp = post(url, body, headers)
        results.extend(resp.get("places", []))
        token = resp.get("nextPageToken")
        if not token:
            break
    return results


def download_photo(api_key: str, photo_name: str, out_path: pathlib.Path) -> bool:
    url = (
        f"https://places.googleapis.com/v1/{photo_name}/media"
        f"?maxWidthPx={PHOTO_MAX_WIDTH}&key={urllib.parse.quote(api_key)}"
    )
    try:
        with urllib.request.urlopen(url) as r:
            out_path.write_bytes(r.read())
        return True
    except Exception as e:
        print(f"  photo failed: {e}", file=sys.stderr)
        return False


DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
ORIGIN = (37.852142, -122.257251)


def haversine_mi(lat1, lng1, lat2, lng2) -> float:
    import math
    r = 3958.7613  # earth radius in miles
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2 * r * math.asin(math.sqrt(a))


def parse_hours(hours: dict | None) -> dict:
    """weekdayDescriptions is a list starting Monday, e.g. 'Monday: 7:00 AM – 5:00 PM'."""
    out = {f"hours_{d}": "" for d in DAYS}
    if not hours:
        return out
    descs = hours.get("weekdayDescriptions") or []
    for i, desc in enumerate(descs[:7]):
        _, _, rest = desc.partition(": ")
        out[f"hours_{DAYS[i]}"] = rest or desc
    return out


def flatten(p: dict) -> dict:
    loc = p.get("location", {})
    price = p.get("priceRange") or {}
    row = {
        "id": p.get("id"),
        "name": (p.get("displayName") or {}).get("text"),
        "address": p.get("formattedAddress"),
        "city": next((c["longText"] for c in p.get("addressComponents", [])
                      if "locality" in c.get("types", [])), ""),
        "lat": loc.get("latitude"),
        "lng": loc.get("longitude"),
        "distance_mi": (round(haversine_mi(ORIGIN[0], ORIGIN[1], loc["latitude"], loc["longitude"]), 3)
                        if loc.get("latitude") is not None and loc.get("longitude") is not None else ""),
        "rating": p.get("rating"),
        "user_rating_count": p.get("userRatingCount"),
        "price_level": p.get("priceLevel"),
        "price_range": f"{price.get('startPrice',{}).get('units','')}-{price.get('endPrice',{}).get('units','')}".strip("-"),
        "phone": p.get("nationalPhoneNumber") or p.get("internationalPhoneNumber"),
        "website": p.get("websiteUri"),
        "maps_url": p.get("googleMapsUri"),
        "primary_type": (p.get("primaryTypeDisplayName") or {}).get("text"),
        "types": ",".join(p.get("types", [])),
        "business_status": p.get("businessStatus"),
        "open_now": (p.get("currentOpeningHours") or {}).get("openNow"),
    }
    row.update(parse_hours(p.get("regularOpeningHours")))
    row.update({
        "serves_breakfast": p.get("servesBreakfast"),
        "serves_brunch": p.get("servesBrunch"),
        "serves_lunch": p.get("servesLunch"),
        "serves_coffee": p.get("servesCoffee"),
        "serves_dessert": p.get("servesDessert"),
        "takeout": p.get("takeout"),
        "delivery": p.get("delivery"),
        "dine_in": p.get("dineIn"),
        "curbside_pickup": p.get("curbsidePickup"),
        "reservable": p.get("reservable"),
        "outdoor_seating": p.get("outdoorSeating"),
        "good_for_children": p.get("goodForChildren"),
        "allows_dogs": p.get("allowsDogs"),
        "restroom": p.get("restroom"),
        "live_music": p.get("liveMusic"),
        "photo_count": len(p.get("photos", [])),
        "local_photos": ";".join(p.get("_local_photos", [])),
        "editorial_summary": (p.get("editorialSummary") or {}).get("text"),
        "generative_summary": (p.get("generativeSummary") or {}).get("overview", {}).get("text"),
    })
    return row


CSV_FIELDS = [
    "id", "name", "address", "city", "lat", "lng", "distance_mi", "rating", "user_rating_count",
    "price_level", "price_range", "phone", "website", "maps_url", "primary_type", "types",
    "business_status", "open_now",
    *[f"hours_{d}" for d in DAYS],
    "serves_breakfast", "serves_brunch", "serves_lunch", "serves_coffee", "serves_dessert",
    "takeout", "delivery", "dine_in", "curbside_pickup", "reservable",
    "outdoor_seating", "good_for_children", "allows_dogs", "restroom", "live_music",
    "photo_count", "local_photos", "editorial_summary", "generative_summary",
]


def write_outputs(by_id: dict[str, dict]) -> None:
    (ROOT / "cafes.json").write_text(
        json.dumps(list(by_id.values()), indent=2, ensure_ascii=False)
    )
    with (ROOT / "cafes.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        for p in by_id.values():
            w.writerow(flatten(p))


def main() -> None:
    # --regen-csv: rebuild CSV from existing cafes.json without hitting the API
    if "--regen-csv" in sys.argv:
        by_id = {p["id"]: p for p in json.loads((ROOT / "cafes.json").read_text())}
        write_outputs(by_id)
        print(f"Regenerated cafes.csv from cafes.json ({len(by_id)} rows)")
        return

    api_key = load_api_key()
    fetch_photos = "--photos" in sys.argv

    by_id: dict[str, dict] = {}
    for qi, q in enumerate(QUERIES, 1):
        print(f"[{qi}/{len(QUERIES)}] {q}", flush=True)
        try:
            places = search_text(api_key, q)
        except urllib.error.HTTPError as e:
            print(f"  ERROR {e.code}: {e.read().decode()[:300]}", file=sys.stderr)
            continue
        new = 0
        for p in places:
            pid = p.get("id")
            if not pid:
                continue
            if pid in by_id:
                continue
            by_id[pid] = p
            new += 1
            name = (p.get("displayName") or {}).get("text", "?")
            print(f"    + {name}", flush=True)
        dup = len(places) - new
        print(f"  → {len(places)} results, {new} new, {dup} dup | total unique: {len(by_id)}", flush=True)
        write_outputs(by_id)  # incremental snapshot after every query

    print(f"\nDone. {len(by_id)} unique cafes → cafes.json, cafes.csv", flush=True)

    if fetch_photos:
        PHOTOS_DIR.mkdir(exist_ok=True)
        print(f"\nDownloading up to {PHOTOS_PER_PLACE} photos per place...", flush=True)
        for i, (pid, place) in enumerate(by_id.items(), 1):
            photos = place.get("photos", [])[:PHOTOS_PER_PLACE]
            saved = []
            for j, ph in enumerate(photos):
                name = ph.get("name")
                if not name:
                    continue
                out = PHOTOS_DIR / f"{pid}_{j}.jpg"
                if out.exists() or download_photo(api_key, name, out):
                    saved.append(out.name)
            place["_local_photos"] = saved
            pname = (place.get("displayName") or {}).get("text", "?")
            print(f"  [{i}/{len(by_id)}] {pname}: {len(saved)} photos", flush=True)
        write_outputs(by_id)
        print("Photos done.", flush=True)
    else:
        print("(skipping photos — rerun with --photos to download)", flush=True)


if __name__ == "__main__":
    main()
