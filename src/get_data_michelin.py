import os
import re
import time
from urllib.parse import urljoin

import pandas as pd
import requests
from bs4 import BeautifulSoup

# =========================
# Star-Level Entry Path
# =========================
BASE = "https://guide.michelin.com"
STAR_START_PATHS = {
    1: "/us/en/selection/united-states/restaurants/1-star-michelin",
    2: "/us/en/selection/united-states/restaurants/2-stars-michelin",
    3: "/us/en/selection/united-states/restaurants/3-stars-michelin",
}

OUT_CSV = "data/raw/michelin_usa_stars.csv"
MAX_PAGES = 80
SLEEP_SEC = 1.0

# =========================
# Tool Functions 
# =========================
def normalize_spaces(s: str) -> str:
    """Collapse whitespace characters to facilitate text cleaning."""
    return re.sub(r"\s+", " ", (s or "").strip())


def build_page_url(start_path: str, page: int) -> str:
    """
    Verified pagination format is `.../page/2`.
    - page=1 Use the entry itself
    - page>=2 add /page/{page}
    """
    if page <= 1:
        return BASE + start_path
    return BASE + start_path.rstrip("/") + f"/page/{page}"


def looks_blocked(html: str) -> bool:
    """
    Quickly determine if blocked by anti-crawling measures:
    Different sites have different copy, so monitor common keywords for alerts (not 100% reliable).
    """
    h = html.lower()
    bad_signals = [
        "access denied",
        "forbidden",
        "captcha",
        "verify you are human",
        "enable javascript",
        "unusual traffic",
        "blocked",
    ]
    return any(x in h for x in bad_signals)


def extract_restaurant_urls_from_html(html: str, page_url: str) -> list[str]:
    """
    Without relying on <a> tags, directly scan the HTML text for /restaurant/xxx.
    """
    # Common Michelin restaurant path formats include /restaurant/
    # As loosely as possible: Match any path segment starting with `/restaurant/`
    paths = set(re.findall(r'(/[^"\']*/restaurant/[^"\']+)', html))

    # Capture absolute URLs (if the page contains full links)
    abs_urls = set(re.findall(r'(https?://guide\.michelin\.com/[^"\']*/restaurant/[^"\']+)', html))

    urls = set()

    for p in paths:
        urls.add(urljoin(page_url, p))

    for u in abs_urls:
        urls.add(u)

    # Remove pages that are clearly not restaurant pages (very few will scan strange links with parameters).
    cleaned = []
    for u in sorted(urls):
        if "/restaurant/" in u:
            cleaned.append(u)

    return cleaned


def parse_name_city_price_from_page_text(html: str):
    """
    Do not force this step for now (as the list page structure may change).
    Ensure we obtain the restaurant_url list first;
    Then proceed to the restaurant detail page to retrieve name/city/price (more reliable).
    """
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""
    return title


# =========================
# Main Process
# =========================
def main():
    session = requests.Session()
    # Simulate browser requests, minimize the likelihood of obtaining a simplified page or interception page.
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Connection": "keep-alive",
        }
    )

    all_rows = []
    seen = set()

    os.makedirs("data/raw", exist_ok=True)

    for star_level, start_path in STAR_START_PATHS.items():
        print("\n==============================")
        print(f"[Michelin] Collecting {star_level}-star")
        print(f"Start URL: {BASE + start_path}")
        print("==============================")

        for page in range(1, MAX_PAGES + 1):
            page_url = build_page_url(start_path, page)
            print(f"\n[Michelin] Fetch {star_level}-star | page {page}: {page_url}")

            r = session.get(page_url, timeout=30)
            status = r.status_code
            if status >= 400:
                print(f"  Stop: HTTP {status} (likely no such page for this filter)")
                break

            html = r.text

            # Anti-crawling/Interception Alert
            if looks_blocked(html):
                debug_path = f"data/raw/debug_block_star{star_level}_page{page}.html"
                with open(debug_path, "w", encoding="utf-8") as f:
                    f.write(html)
                print(f" ⚠️ Page appears to have been blocked/anti-crawled. Saved:{debug_path}")
                print(" The requests are not returning the normal restaurant listing page; additional steps are required such as adding cookies, switching networks, or reducing request frequency.")
                break

            urls = extract_restaurant_urls_from_html(html, page_url)

            new_added = 0
            for u in urls:
                if u in seen:
                    continue
                seen.add(u)
                all_rows.append(
                    {
                        "star_level": star_level,
                        "michelin_url": u,
                    }
                )
                new_added += 1

            print(f"  Extracted restaurant urls: {len(urls)} | New added: {new_added} | Total: {len(all_rows)}")

            # If none are extracted: Save the debug HTML to check if the page content is an “empty shell/anti-crawler” page.
            if page == 1 and len(urls) == 0:
                debug_path = f"data/raw/debug_empty_star{star_level}_page1.html"
                with open(debug_path, "w", encoding="utf-8") as f:
                    f.write(html)
                print(f"  ⚠️ Page 1 extracted as 0, page source code saved: {debug_path}")
                print("  Open this HTML in the browser: If it doesn't contain the word “restaurant,” it means the requests returned an empty shell or a different version.")

            # If it's still 0 on the second page, stop wasting time.
            if page >= 2 and new_added == 0:
                print("  No new urls on this page. Stop this star level.")
                break

            time.sleep(SLEEP_SEC)

    if not all_rows:
        print("\n❌ The final result remains 0")
        print("Please open data/raw/debug_empty_star1_page1.html to see what the content looks like.")
        return

    df = pd.DataFrame(all_rows).drop_duplicates(subset=["michelin_url"])
    df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")
    print(f"\n✅ Saved url list: {len(df)} rows -> {OUT_CSV}")
    print(df.head(10).to_string(index=False))


if __name__ == "__main__":
    main()
