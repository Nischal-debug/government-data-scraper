import sys

from bs4 import BeautifulSoup

from adapters.kmc import parse_municipality_notice
from core.http_client import fetch_url

# None means the selector has not been verified against the raw HTML
PAGES = [
    {
        "name": "kmc",
        "url": "https://kathmandu.gov.np/en/notices/children-s-suggestions-and-grievance-hearing-form",
        "content_selector": "div.prose.prose-sm.max-w-none",
    },
    {
        "name": "lmc",
        "url": "https://lmc.gov.np/en/invitation-for-electronic-bids-7/",
        "content_selector": None,
    },
]


def check_page(page):
    """Fetch one notice page, print a short summary and save its text."""
    print(f"\n=== {page['name'].upper()} ===")
    response = fetch_url(page["url"])
    print("HTTP status:", response["status_code"])

    if not response["success"]:
        print("Error:", response["error"])
        return

    notice = parse_municipality_notice(response["text"], response["final_url"])
    selector = page["content_selector"]
    text = ""

    if selector:
        soup = BeautifulSoup(response["text"], "html.parser")
        element = soup.select_one(selector)

        if element:
            text = element.get_text("\n", strip=True)

    print("Title:", notice["title"])
    print("Content selector:", selector or "not configured")
    print("Characters extracted:", len(text))
    print("Preview:", text[:500] or "(no text extracted)")
    print("Attachment URLs found:", len(notice["attachment_urls"]))

    if text:
        filename = f"{page['name']}_content.txt"

        with open(filename, "w", encoding="utf-8") as file:
            file.write(text)

        print("Saved:", filename)


if __name__ == "__main__":
    # Lets Nepali text print correctly, including in Windows terminals
    sys.stdout.reconfigure(encoding="utf-8")

    for page in PAGES:
        check_page(page)