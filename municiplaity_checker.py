
from math import ceil

from adapters.kmc import (
    find_notice_urls,
    parse_municipality_notice,
)
from config.sources import SOURCES
from core.http_client import fetch_url


# ============================================================
# CHANGE ONLY THIS URL
# ============================================================

URL = "https://budhanilkanthamun.gov.np/category/news-notice/"

MAX_NOTICE_PAGES = 1

# A candidate must extract titles and dates from at least
# this proportion of inspected notice pages.
MIN_SUCCESS_RATE = 0.60


# ============================================================
# GET EXISTING KMC AND LMC CONFIGURATIONS
# ============================================================

def get_adapters():
    adapters = {}

    for source in SOURCES:
        name = source["name"].upper()

        if name in ("KMC", "LMC"):
            adapters[name] = source.get("adapter", {})

    return adapters


# ============================================================
# FETCH PAGE
# ============================================================

def fetch_html(url):
    response = fetch_url(url)

    if not response["success"]:
        return None, response["error"]

    content_type = (response["content_type"] or "").lower()

    if "html" not in content_type:
        return None, "Response is not HTML"

    return response["text"], None


# ============================================================
# TEST ONE ADAPTER
# ============================================================

def test_adapter(name, settings, listing_html, listing_url):

    print("\n" + "-" * 55)
    print(f"TESTING {name} ADAPTER")
    print("-" * 55)

    # Test actual listing parser
    try:
        notice_urls = find_notice_urls(
            listing_html,
            listing_url,
            settings,
        )
    except Exception as error:
        print(f"Listing parser failed: {error}")
        return None

    print(f"Notice links found: {len(notice_urls)}")

    if not notice_urls:
        print("Result: Listing rules did not find any notices.")
        return None

    inspected = []

    # Test actual detail-page parser
    for notice_url in notice_urls[:MAX_NOTICE_PAGES]:

        html, error = fetch_html(notice_url)

        if not html:
            print(f"Could not inspect notice: {notice_url}")
            continue

        try:
            data = parse_municipality_notice(
                html,
                notice_url,
                settings,
            )
        except Exception as error:
            print(f"Parser error: {error}")
            continue

        inspected.append({
            "url": notice_url,
            "title": data["title"],
            "date": data["published_date"],
            "publisher": data["publisher"],
            "author": data["author"],
            "attachments": data["attachment_urls"],
        })

    total = len(inspected)

    if total == 0:
        print("No notice pages could be inspected.")
        return None

    title_count = sum(bool(item["title"]) for item in inspected)
    date_count = sum(bool(item["date"]) for item in inspected)

    attachment_count = sum(
        bool(item["attachments"]) for item in inspected
    )

    title_rate = title_count / total
    date_rate = date_count / total

    print(f"\nNotice pages successfully inspected: {total}")
    print(f"Titles extracted: {title_count}/{total}")
    print(f"Dates extracted: {date_count}/{total}")
    print(f"Pages with attachments: {attachment_count}/{total}")

    print("\nSample extraction:")

    for item in inspected[:3]:
        print(f"\nTitle: {item['title'] or 'Not found'}")
        print(f"Date: {item['date'] or 'Not found'}")
        print(f"Attachments: {len(item['attachments'])}")

    # Publisher and author are optional metadata.
    # They are reported but do not determine compatibility.

    compatible = (
        title_rate >= MIN_SUCCESS_RATE
        and date_rate >= MIN_SUCCESS_RATE
    )

    print("\nAdapter result:", "COMPATIBLE" if compatible else "NOT CONFIRMED")

    return {
        "name": name,
        "compatible": compatible,
        "notice_links": len(notice_urls),
        "inspected": total,
        "titles": title_count,
        "dates": date_count,
        "attachments": attachment_count,
        "title_rate": title_rate,
        "date_rate": date_rate,
    }


# ============================================================
# MAIN
# ============================================================

def main():

    print("=" * 55)
    print("KMC / LMC MUNICIPALITY COMPATIBILITY INSPECTOR")
    print("=" * 55)

    print(f"\nMunicipality URL: {URL}")

    listing_html, error = fetch_html(URL)

    if not listing_html:
        print(f"\nCould not fetch listing page: {error}")
        return

    adapters = get_adapters()

    results = []

    for name in ("KMC", "LMC"):

        if name not in adapters:
            print(f"\n{name} configuration not found in sources.py")
            continue

        result = test_adapter(
            name,
            adapters[name],
            listing_html,
            URL,
        )

        if result:
            results.append(result)

    # ========================================================
    # FINAL DECISION
    # ========================================================

    print("\n" + "=" * 55)
    print("FINAL COMPATIBILITY DECISION")
    print("=" * 55)

    compatible = [
        result["name"]
        for result in results
        if result["compatible"]
    ]

    if compatible:
        if len(compatible) == 2:
            print("Both KMC and LMC configurations passed.")
        else:
            print(f"Use the {compatible[0]} adapter configuration.")

    else:
        print("Neither KMC nor LMC is confirmed compatible.")
        print("Do not add this municipality yet.")

    print("\nComparison:")

    for result in results:
        print(
            f"{result['name']}: "
            f"{'PASS' if result['compatible'] else 'NOT CONFIRMED'} | "
            f"Links: {result['notice_links']} | "
            f"Titles: {result['titles']}/{result['inspected']} | "
            f"Dates: {result['dates']}/{result['inspected']}"
        )

    print("\nNote:")
    print("- Attachments are reported but are not mandatory.")
    print("- Publisher and author are optional.")
    print("- At least 60% title and date extraction is required.")
    print("- This is a preliminary compatibility test.")
    print("- No existing project files are modified.")

    print("\nInspection complete.")


if __name__ == "__main__":
    main()
