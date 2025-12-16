# -*- coding: utf-8 -*-
"""
get_data_yelp.py
================
Purpose:
- Load Michelin-starred restaurant details in the United States
- Query the Yelp Fusion API to search and match corresponding Yelp businesses
- Merge Yelp attributes into the Michelin dataset and save as a combined CSV file
- Support batch execution and resume capability to avoid unnecessary API usage

Notes:
- Yelp Fusion API key is read from an environment variable (YELP_API_KEY)
- API requests are executed in controlled batches to comply with rate limits
- This script retrieves Yelp business metadata only (no review text)
"""


import time
import argparse
from pathlib import Path

import pandas as pd
import requests
import os


# =====================================================
# 1. Yelp Fusion API Key（Read from environment variables）
# Set in the system: YELP_API_KEY="your key"
# =====================================================
YELP_API_KEY = os.getenv("YELP_API_KEY")

if not YELP_API_KEY:
    raise ValueError("YELP_API_KEY is not set. Please set it as an environment variable.")


# =====================================================
# 2. Yelp API Basics
# =====================================================
YELP_SEARCH_URL = "https://api.yelp.com/v3/businesses/search"

HEADERS = {
    "Authorization": f"Bearer {YELP_API_KEY}"
}

# Delay between API requests (seconds)
REQUEST_SLEEP = 0.6


# =====================================================
# 3. Single Yelp Search Function
# =====================================================
def yelp_search_one(term: str, location: str, session: requests.Session):
    """
    Search for restaurants using the Yelp Business Search API (limit=1)

    Parameters:
    - term: Restaurant name
    - location: City + State
    - session: requests.Session

    Returns:
    - (status_code, response_json)
    - (None, None) in case of network error
    """

    params = {
        "term": term,
        "location": location,
        "categories": "restaurants",
        "limit": 1
    }

    try:
        r = session.get(
            YELP_SEARCH_URL,
            headers=HEADERS,
            params=params,
            timeout=20
        )
        return r.status_code, r.json()

    except requests.exceptions.RequestException as e:
        print(f"[NETWORK ERROR] {e}")
        return None, None


# =====================================================
# 4. Main Process
# =====================================================
def main(michelin_csv: str, limit: int, max_requests: int):
    """
    Main Function:
    - michelin_csv: Michelin details CSV (includes name / city / state / michelin_url)
    - limit: Maximum number of establishments to process per run (0 = all)
    - max_requests: Maximum number of Yelp API requests to make per run
    """

    # ---------- Project Path ----------
    BASE_DIR = Path(__file__).resolve().parents[1]
    MICHELIN_PATH = BASE_DIR / michelin_csv
    OUT_PATH = BASE_DIR / "data" / "raw" / "get_data_yelp.csv"

    # ---------- Read Michelin data ----------
    if not MICHELIN_PATH.exists():
        raise FileNotFoundError(f"❌ Cannot locate the Michelin file：{MICHELIN_PATH}")

    df_m = pd.read_csv(MICHELIN_PATH)

    # Required columns
    required_cols = ["name", "city", "state", "michelin_url"]
    for c in required_cols:
        if c not in df_m.columns:
            raise RuntimeError(f"❌ Michelin CSV is missing required columns: {c}")

    # ---------- Resume from breakpoint: Previously captured data will not be captured again. ----------
    if OUT_PATH.exists():
        df_existing = pd.read_csv(OUT_PATH)
        done_urls = set(df_existing["michelin_url"].astype(str))
    else:
        df_existing = pd.DataFrame()
        done_urls = set()

    df_m["michelin_url"] = df_m["michelin_url"].astype(str)
    todo_df = df_m[~df_m["michelin_url"].isin(done_urls)].copy()

    if limit > 0:
        todo_df = todo_df.head(limit)

    print(
        f"[Yelp] Michelin total={len(df_m)} | "
        f"done={len(done_urls)} | todo now={len(todo_df)}"
    )
    print("[DEBUG] Yelp API key length =", len(YELP_API_KEY))

    # ---------- Begin request ----------
    session = requests.Session()
    results = []
    requests_used = 0

    for i, row in enumerate(todo_df.itertuples(index=False), start=1):

        if requests_used >= max_requests:
            print("⚠️ Reached max_requests, request terminated.")
            break

        term = str(row.name).strip()
        location = f"{row.city}, {row.state}"

        print(f"\n[{i}/{len(todo_df)}] term={term} | location={location}")

        status, body = yelp_search_one(term, location, session)
        requests_used += 1

        # ---------- Network error ----------
        if status is None:
            results.append({
                "michelin_url": row.michelin_url,
                "michelin_name": term,
                "michelin_city": row.city,
                "michelin_state": row.state,
                "match_status": "NETWORK_ERROR"
            })
            time.sleep(REQUEST_SLEEP)
            continue

        # ---------- HTTP error ----------
        if status != 200:
            print(f"[HTTP {status}]")
            results.append({
                "michelin_url": row.michelin_url,
                "michelin_name": term,
                "michelin_city": row.city,
                "michelin_state": row.state,
                "match_status": f"HTTP_{status}",
                "error": str(body)
            })
            time.sleep(REQUEST_SLEEP)
            continue

        businesses = body.get("businesses", [])
        if not businesses:
            print("[NO MATCH]")
            results.append({
                "michelin_url": row.michelin_url,
                "michelin_name": term,
                "michelin_city": row.city,
                "michelin_state": row.state,
                "match_status": "NO_MATCH"
            })
            time.sleep(REQUEST_SLEEP)
            continue

        # ---------- Matched successfully ----------
        b = businesses[0]
        categories = ", ".join(
            c.get("title", "") for c in b.get("categories", []) if isinstance(c, dict)
        )

        print(f"[MATCH] {b.get('name')}")

        results.append({
            "michelin_url": row.michelin_url,
            "michelin_name": term,
            "michelin_city": row.city,
            "michelin_state": row.state,

            "match_status": "MATCH",
            "yelp_id": b.get("id"),
            "yelp_name": b.get("name"),
            "yelp_rating": b.get("rating"),
            "yelp_review_count": b.get("review_count"),
            "yelp_price": b.get("price"),
            "yelp_categories": categories,
            "yelp_url": b.get("url"),
            "yelp_address": " ".join(b.get("location", {}).get("display_address", [])),
            "yelp_lat": b.get("coordinates", {}).get("latitude"),
            "yelp_lng": b.get("coordinates", {}).get("longitude"),
        })

        time.sleep(REQUEST_SLEEP)

    # ---------- Save ----------
    df_new = pd.DataFrame(results)
    if not df_existing.empty:
        df_out = pd.concat([df_existing, df_new], ignore_index=True)
    else:
        df_out = df_new

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    df_out.to_csv(OUT_PATH, index=False, encoding="utf-8-sig")

    print(f"\n✅ Done. Requests used this run: {requests_used}")
    print(f"📁 Saved -> {OUT_PATH}")


# =====================================================
# 5. CLI Entry
# =====================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--michelin_csv",
        type=str,
        default="data/raw/michelin_usa_stars_details.csv",
        help="Michelin Details CSV Path (Relative to Project Root Directory)"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=50,
        help="Maximum number of companies to process this time (0 indicates all)"
    )
    parser.add_argument(
        "--max_requests",
        type=int,
        default=60,
        help="Maximum number of API requests for this session"
    )

    args = parser.parse_args()
    main(
        michelin_csv=args.michelin_csv,
        limit=args.limit,
        max_requests=args.max_requests
    )
