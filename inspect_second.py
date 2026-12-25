import sys
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core.http_client import fetch_url

URL = "https://lmc.gov.np/en/invitation-for-electronic-bids-7/"

sys.stdout.reconfigure(encoding="utf-8")
response = fetch_url(URL)

if not response["success"]:
    sys.exit(response["error"])

soup = BeautifulSoup(response["text"], "html.parser")

for tag in soup(["script", "style", "noscript"]):
    tag.decompose()

matches = soup.select('[data-elementor-type="wp-post"]')

if len(matches) < 2:
    sys.exit(f"Expected 2 matches, found {len(matches)}")

element = matches[1]
text = element.get_text(" ", strip=True)

print("TAG:", element.name)
print("ID:", element.get("id"))
print("CLASSES:", element.get("class"))
print("DATA-ELEMENTOR-ID:", element.get("data-elementor-id"))
print(f"\nTEXT ({len(text)} characters):\n{text}")

print("\nCHILD ELEMENTS (indented by depth, up to 4 levels):")

for child in element.find_all(True):
    depth = 0

    for parent in child.parents:
        depth += 1

        if parent is element:
            break

    if depth <= 4:
        print("  " * depth + child.name, child.get("class", []))

print("\nLINKS AND IMAGES:")

for tag in element.select("a[href], img"):
    for name in ["href", "src", "data-src"]:
        if tag.get(name):
            print(f"  {tag.name} {name}: {urljoin(URL, tag[name])}")

# rotatedpdf111 is the file name of this notice's PDF and image
has_file = "rotatedpdf111" in str(element)
has_title = "Invitation for Electronic Bids" in text
print("\nContains the notice title:", has_title)
print("Contains the notice PDF or image:", has_file)