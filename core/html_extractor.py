"""Extract the text and files inside one configured content element of a page."""

import re
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup, NavigableString

# Never part of a notice body
SKIP = {"script", "style", "noscript", "svg", "nav", "header", "footer",
        "aside", "form", "button", "iframe"}
BLOCKS = {"p", "div", "section", "article", "h1", "h2", "h3", "h4", "h5", "h6",
          "ul", "ol", "table", "blockquote", "pre", "figure", "figcaption"}
FILE_PATH = re.compile(r"\.(pdf|jpe?g|png|gif|webp|bmp|tiff?)$", re.IGNORECASE)


def find_content(html, selector):
    """Return the single content element, or raise ValueError."""
    matches = BeautifulSoup(html, "html.parser").select(selector)

    if len(matches) != 1:
        raise ValueError(f"'{selector}' matched {len(matches)} elements, expected 1")

    return matches[0]


def _render(element):
    """Turn an element into text, keeping block boundaries."""
    parts = []

    for child in element.children:
        if isinstance(child, NavigableString):
            # type() check leaves out HTML comments
            if type(child) is NavigableString:
                parts.append(re.sub(r"[ \t\r\n\f]+", " ", child))
        elif child.name in SKIP:
            continue
        elif child.name == "br":
            parts.append("\n")
        elif child.name == "tr":
            cells = child.find_all(["td", "th"], recursive=False)
            row = " | ".join(" ".join(_tidy(_render(c)).split("\n")) for c in cells)
            parts.append(f"\n{row}")
        elif child.name == "li":
            item = _tidy(_render(child)).replace("\n", "\n  ")
            if item:
                parts.append(f"\n- {item}")
        elif child.name in BLOCKS:
            parts.append(f"\n\n{_render(child)}\n\n")
        else:
            parts.append(_render(child))  # inline tags do not add spaces

    return "".join(parts)


def _tidy(text):
    """Remove extra layout spaces and blank lines. Words are not changed."""
    text = re.sub(r" {2,}", " ", text)
    text = "\n".join(line.rstrip(" ") for line in text.split("\n"))
    text = re.sub(r"\n +(?=[^ \-])", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip(" \n")


def extract_text(content):
    """Return the text of a content element."""
    return _tidy(_render(content))


def find_content_files(content, page_url):
    """Return absolute PDF and image URLs found inside the content element."""
    urls = []

    for tag in content.select("a[href], img[src]"):
        if any(parent.name in SKIP for parent in tag.parents if parent is not content):
            continue

        url = urljoin(page_url, (tag.get("href") or tag.get("src")).strip())
        parsed = urlparse(url)

        # Next.js serves images through /_next/image?url=<real file>
        if parsed.path.endswith("/_next/image"):
            url = urljoin(page_url, parse_qs(parsed.query).get("url", [url])[0])
            parsed = urlparse(url)

        if parsed.scheme in ("http", "https") and FILE_PATH.search(parsed.path):
            urls.append(url)

    return urls
