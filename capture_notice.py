"""Temporary script: save the raw HTML of one KMC notice page."""

from pathlib import Path

from adapters.kmc import crawl_kmc_listing
from core.http_client import fetch_url

LISTING_URL = "https://kathmandu.gov.np/en/notices"
OUTPUT_FILE = Path(__file__).parent / "sample_notice.html"


def main():
    listing = crawl_kmc_listing(LISTING_URL, max_pages=1)

    if not listing["notice_urls"]:
        raise SystemExit(
            f"No notice URLs found. Error: {listing['error']}, "
            f"stop reason: {listing['stop_reason']}"
        )

    notice_url = listing["notice_urls"][0]
    result = fetch_url(notice_url)

    if not result["success"]:
        raise SystemExit(f"Could not fetch {notice_url}: {result['error']}")

    # newline="" keeps the line endings as received.
    with open(OUTPUT_FILE, "w", encoding="utf-8", newline="") as file:
        file.write(result["text"])

    print(f"Saved {OUTPUT_FILE.name} from {result['final_url']}")


if __name__ == "__main__":
    main()