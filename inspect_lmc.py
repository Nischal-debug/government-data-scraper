import sys
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core.http_client import fetch_url

URL = "https://lmc.gov.np/en/invitation-for-electronic-bids-7/"

# Common WordPress/Elementor containers: candidates only, not yet verified
CANDIDATES = [
    ".elementor-widget-theme-post-content",
    '[data-elementor-type="single-post"]',
    '[data-elementor-type="wp-post"]',
    ".elementor-location-single",
    ".entry-content",
    "article",
    "main",
]
FILE_TYPES = (".pdf", ".jpg", ".jpeg", ".png", ".webp")


def find_files(elements):
    """Return PDF and image URLs found inside the matched elements."""
    urls = []

    for element in elements:
        for tag in element.select("a[href], img"):
            for name in ["href", "src", "data-src"]:
                url = urljoin(URL, tag.get(name, "").strip())

                is_file = urlparse(url).path.lower().endswith(FILE_TYPES)

                if is_file and url not in urls:
                    urls.append(url)

    return urls


sys.stdout.reconfigure(encoding="utf-8")
response = fetch_url(URL)
print("HTTP status:", response["status_code"])

if not response["success"]:
    sys.exit(response["error"])

soup = BeautifulSoup(response["text"], "html.parser")

# Remove code that would otherwise be counted as text
for tag in soup(["script", "style", "noscript"]):
    tag.decompose()

for selector in CANDIDATES:
    matches = soup.select(selector)
    texts = [match.get_text(" ", strip=True) for match in matches]

    print(f"\nSelector: {selector}")
    print("Matches:", len(matches))
    print("Characters per match:", [len(text) for text in texts])

    if matches:
        print("First 300:", texts[0][:300] or "(no text)")

        for url in find_files(matches):
            print("  File:", url)