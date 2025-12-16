import os
import re
import time
import json
from typing import Tuple, Any, Optional

import pandas as pd
import requests
from bs4 import BeautifulSoup


# =========================
# Configuration Area
# =========================
IN_CSV = "data/raw/michelin_usa_stars.csv"
OUT_CSV = "data/raw/michelin_usa_stars_details.csv"

RUN_LIMIT = None          # Run the first 10 verification steps first; Once confirmed OK, change to None.
SLEEP_SEC = 0.8
TIMEOUT = 30


# =========================
# Tool functions
# =========================
def normalize_spaces(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def safe_get_text(el) -> str:
    if not el:
        return ""
    return normalize_spaces(el.get_text(" ", strip=True))


def looks_like_blocked(html: str) -> bool:
    h = (html or "").lower()
    signals = [
        "captcha",
        "verify you are human",
        "access denied",
        "forbidden",
        "unusual traffic",
        "enable javascript",
        "blocked",
    ]
    return any(x in h for x in signals)


def truncate_to_country(addr_text: str) -> str:
    """
    Some pages append information like ‘$$$$ · Cuisine’ to the end of the address.
    Cut the string off at ‘USA’ (or other country) to prevent address parsing errors.
    """
    t = normalize_spaces(addr_text)
    m = re.search(r"\bUSA\b", t)
    if m:
        return t[: m.end()]
    return t


def parse_full_address_from_text(location_text: str) -> dict:
    """
    Parsing fields from plain text addresses (as a fallback when JSON-LD is missing)
    For example: '1346 4th St. SE, Washington, DC, 20003, USA'
    """
    t = truncate_to_country(location_text)

    # Street, City, ST, ZIP, USA
    m = re.search(
        r"^(.*?),\s*([^,]+?),\s*([A-Z]{2})\s*,\s*(\d{5}(?:-\d{4})?)\s*,\s*USA$",
        t,
    )
    if m:
        return {
            "address": normalize_spaces(m.group(1)),
            "city": normalize_spaces(m.group(2)),
            "state": m.group(3),
            "zip": m.group(4),
            "country": "USA",
        }

    # Street, City, ST, USA (no zip code)
    m2 = re.search(r"^(.*?),\s*([^,]+?),\s*([A-Z]{2})\s*,\s*USA$", t)
    if m2:
        return {
            "address": normalize_spaces(m2.group(1)),
            "city": normalize_spaces(m2.group(2)),
            "state": m2.group(3),
            "zip": "",
            "country": "USA",
        }

    # Fallback: Search only City, ST
    m3 = re.search(r",\s*([^,]+?),\s*([A-Z]{2})\b", t)
    if m3:
        return {
            "address": "",
            "city": normalize_spaces(m3.group(1)),
            "state": m3.group(2),
            "zip": "",
            "country": "",
        }

    return {"address": "", "city": t, "state": "", "zip": "", "country": ""}


def extract_price_cuisine_fallback(page_text: str) -> Tuple[str, str, str]:
    """
    Price/Cuisine fallback: Only capture the first match most closely resembling ‘$$$$ · Cuisine’ to prevent inclusion of extraneous text.
    """
    t = normalize_spaces(page_text)
    cands = re.findall(r"(\${1,4})\s*[·•]\s*([A-Za-z][A-Za-z\s&\-/]{2,40})", t)
    if cands:
        price, cuisine = cands[0]
        cuisine = normalize_spaces(cuisine)
        return f"{price} · {cuisine}", price, cuisine

    m2 = re.search(r"(\${1,4})", t)
    price = m2.group(1) if m2 else ""
    return "", price, ""


def try_load_json(s: str) -> Optional[Any]:
    try:
        return json.loads(s)
    except Exception:
        return None


def find_restaurant_jsonld(soup: BeautifulSoup) -> Optional[dict]:
    """
    Look for Restaurant structured data within the `<script type="application/ld+json">` tag.
    This is typically the cleanest and most stable approach.
    """
    scripts = soup.find_all("script", attrs={"type": "application/ld+json"})
    for sc in scripts:
        raw = sc.string or sc.get_text()
        if not raw:
            continue
        data = try_load_json(raw)
        if data is None:
            continue

        # JSON-LD can be a dictionary/list/graph
        candidates = []

        if isinstance(data, dict):
            if "@graph" in data and isinstance(data["@graph"], list):
                candidates.extend(data["@graph"])
            else:
                candidates.append(data)

        elif isinstance(data, list):
            candidates.extend(data)

        for obj in candidates:
            if isinstance(obj, dict) and obj.get("@type") in ("Restaurant", "FoodEstablishment"):
                return obj

    return None


def parse_from_jsonld(jsonld: dict) -> dict:
    """
    Parsing name/address/price/cuisine from JSON-LD
    """
    name = normalize_spaces(jsonld.get("name", ""))

    # address may be a dict
    addr = jsonld.get("address", {}) if isinstance(jsonld.get("address"), dict) else {}
    street = normalize_spaces(addr.get("streetAddress", ""))
    city = normalize_spaces(addr.get("addressLocality", ""))
    state = normalize_spaces(addr.get("addressRegion", ""))
    zipcode = normalize_spaces(addr.get("postalCode", ""))
    country = addr.get("addressCountry", "")
    if isinstance(country, dict):
        country = country.get("name", "")
    country = normalize_spaces(country)

    # cuisine may be a string or a list
    cuisine = jsonld.get("servesCuisine", "")
    if isinstance(cuisine, list):
        cuisine = ", ".join([normalize_spaces(x) for x in cuisine if x])
    cuisine = normalize_spaces(cuisine)

    # priceRange is typically “$$$$”
    price = normalize_spaces(jsonld.get("priceRange", ""))

    price_cuisine = ""
    if price and cuisine:
        price_cuisine = f"{price} · {cuisine}"

    # Assemble a clean location_text (for subsequent Yelp matching)
    parts = [p for p in [street, city, state, zipcode, country] if p]
    location_text = ", ".join(parts)

    return {
        "name": name,
        "location_text": location_text,
        "address": street,
        "city": city,
        "state": state,
        "zip": zipcode,
        "country": country,
        "price": price,
        "cuisine": cuisine,
        "price_cuisine": price_cuisine,
    }


def parse_michelin_detail(html: str, url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")

    # 1) Prefer JSON-LD (cleanest)
    jsonld = find_restaurant_jsonld(soup)
    if jsonld:
        base = parse_from_jsonld(jsonld)
    else:
        base = {
            "name": "",
            "location_text": "",
            "address": "",
            "city": "",
            "state": "",
            "zip": "",
            "country": "",
            "price": "",
            "cuisine": "",
            "price_cuisine": "",
        }

    # 2) Name Fallback: h1/title
    if not base["name"]:
        base["name"] = safe_get_text(soup.select_one("h1"))
    if not base["name"]:
        title = safe_get_text(soup.select_one("title"))
        base["name"] = normalize_spaces(title.split("-")[0]) if title else ""

    # 3) Fallback: If JSON-LD doesn't provide an address, search for ‘, USA’ in the page's short text and parse it.
    if not base["city"] or not base["state"]:
        # Find possible address text
        loc = ""
        for el in soup.find_all(["p", "span", "div"]):
            txt = safe_get_text(el)
            if (", USA" in txt) and (10 <= len(txt) <= 160) and txt.count(",") >= 2:
                loc = txt
                break
        if loc:
            loc = truncate_to_country(loc)
            parts = parse_full_address_from_text(loc)
            # Fill only when empty
            base["location_text"] = base["location_text"] or loc
            base["address"] = base["address"] or parts["address"]
            base["city"] = base["city"] or parts["city"]
            base["state"] = base["state"] or parts["state"]
            base["zip"] = base["zip"] or parts["zip"]
            base["country"] = base["country"] or parts["country"]

    # 4) Price/Cuisine Fallback: If JSON-LD isn't provided, use the regular expression with restraint.
    if not base["price_cuisine"]:
        page_text = safe_get_text(soup)
        pc, p, c = extract_price_cuisine_fallback(page_text)
        base["price_cuisine"] = pc or base["price_cuisine"]
        base["price"] = base["price"] or p
        base["cuisine"] = base["cuisine"] or c
        if (not base["price_cuisine"]) and base["price"] and base["cuisine"]:
            base["price_cuisine"] = f"{base['price']} · {base['cuisine']}"

    return {
        "michelin_url": url,
        **base,
    }


# =========================
# Main Process (Resume from Breakpoint)
# =========================
def main():
    if not os.path.exists(IN_CSV):
        raise FileNotFoundError(f"Input file {IN_CSV} not found (please run get_data_michelin.py first)")

    base_df = pd.read_csv(IN_CSV)
    if "michelin_url" not in base_df.columns:
        raise ValueError("The input CSV must contain the michelin_url column.")

    # Resume from Breakpoint: Skip if OUT_CSV already exists and completed
    done = set()
    out_df_existing = None
    if os.path.exists(OUT_CSV):
        out_df_existing = pd.read_csv(OUT_CSV)
        if "michelin_url" in out_df_existing.columns:
            done = set(out_df_existing["michelin_url"].dropna().astype(str).tolist())
        print(f"[Resume] Existing output {OUT_CSV} detected. {len(done)} entries completed; these will be skipped.")

    todo_df = base_df[~base_df["michelin_url"].astype(str).isin(done)].copy()
    if RUN_LIMIT is not None:
        todo_df = todo_df.head(int(RUN_LIMIT)).copy()

    print(f"[Plan] This run will scrape {len(todo_df)} detail pages (RUN_LIMIT={RUN_LIMIT})")

    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Connection": "keep-alive",
        }
    )

    rows = []
    fail_count = 0

    for i, r in enumerate(todo_df.itertuples(index=False), start=1):
        url = str(getattr(r, "michelin_url"))
        star_level = getattr(r, "star_level", None)

        print(f"\n[{i}/{len(todo_df)}] Fetch detail: {url}")

        try:
            resp = session.get(url, timeout=TIMEOUT)
            if resp.status_code >= 400:
                print(f"  [HTTP {resp.status_code}] Skip")
                fail_count += 1
                continue

            html = resp.text
            if looks_like_blocked(html):
                os.makedirs("data/raw", exist_ok=True)
                debug_path = f"data/raw/debug_block_detail_{i}.html"
                with open(debug_path, "w", encoding="utf-8") as f:
                    f.write(html)
                print(f"  ⚠️ Suspectedly intercepted, saved: {debug_path}")
                fail_count += 1
                continue

            info = parse_michelin_detail(html, url)
            info["star_level"] = star_level

            rows.append(info)
            print(
                f"  ✅ OK | name={info.get('name','')} | city={info.get('city','')} | state={info.get('state','')} | price={info.get('price','')}"
            )

        except requests.RequestException as e:
            print(f"  [Request Error] {e} -> 跳过")
            fail_count += 1

        time.sleep(SLEEP_SEC)

    if not rows:
        print("\n❌ No detailed data was captured this time.")
        return

    new_df = pd.DataFrame(rows)

    # Merge Output (Resume from Breakpoint: Append + Dedupe)
    if out_df_existing is not None and len(out_df_existing) > 0:
        final_df = pd.concat([out_df_existing, new_df], ignore_index=True)
    else:
        final_df = new_df

    final_df = final_df.drop_duplicates(subset=["michelin_url"]).copy()

    # Adjust column order (for easier joining with Yelp later)
    prefer_cols = [
        "michelin_url",
        "name",
        "star_level",
        "address",
        "city",
        "state",
        "zip",
        "country",
        "price",
        "cuisine",
        "price_cuisine",
        "location_text",
    ]
    cols = [c for c in prefer_cols if c in final_df.columns] + [c for c in final_df.columns if c not in prefer_cols]
    final_df = final_df[cols].copy()

    os.makedirs("data/raw", exist_ok=True)
    final_df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    print(f"\n✅ Saved details: {len(final_df)} rows -> {OUT_CSV}")
    print(f"New additions: {len(new_df)} | Failures: {fail_count}")

    show_cols = ["star_level", "name", "address", "city", "state", "zip", "price_cuisine"]
    show_cols = [c for c in show_cols if c in final_df.columns]
    print(final_df[show_cols].head(10).to_string(index=False))


if __name__ == "__main__":
    main()
