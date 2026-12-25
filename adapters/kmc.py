import re
from urllib.parse import parse_qsl, urldefrag, urlencode, urljoin, urlparse

from bs4 import BeautifulSoup

from core.http_client import fetch_url


# Selectors are tried in order, so the patterns seen on KMC come first
TITLE_META = [
    'meta[property="og:title"]',
    'meta[name="twitter:title"]',
]
PUBLISHED_DATE_META = [
    'meta[property="article:published_time"]',
    'meta[itemprop="datePublished"]',
]
PUBLISHER_META = [
    'meta[name="publisher"]',
    'meta[property="og:site_name"]',
]
AUTHOR_META = [
    'meta[name="author"]',
    'meta[name="dc.creator" i]',
]

# On the KMC listing, each notice title is a link wrapping an <h2> heading
DEFAULT_NOTICE_LINK_SELECTOR = "a[href]:has(h2)"

# The attachment section confirmed on the KMC sample page
PRIMARY_ATTACHMENT_SECTION = '[aria-label="Attachments"]'

# Used only when a page has no primary section
FALLBACK_ATTACHMENT_SECTIONS = (
    '[aria-label="attachments" i], [aria-label="downloads" i], '
    "#attachments, .attachments, .notice-attachments, "
    "#downloads, .downloads, .download-attachments, .wp-block-file"
)


def _get_meta_content(soup, selector):
    """Return a meta tag's content, or None if it is missing or empty."""
    tag = soup.select_one(selector)

    if tag is None:
        return None

    content = tag.get("content", "").strip()
    return content or None


def _get_first_meta_content(soup, selectors):
    """Return the first non-empty value found by a list of meta selectors."""
    for selector in selectors:
        content = _get_meta_content(soup, selector)

        if content:
            return content

    return None


def _get_first_value(soup, selectors):
    """Try selectors in order: read meta content, or else the tag's text."""
    for selector in selectors:
        tag = soup.select_one(selector)

        if tag is None:
            continue

        if tag.name == "meta":
            value = tag.get("content", "").strip()
        else:
            value = tag.get_text(" ", strip=True)

        if value:
            return value

    return None


def _to_web_url(page_url, value):
    """Return an absolute http(s) URL, or None if the value is not one."""
    value = value.strip()

    # Skip empty values and in-page anchors
    if not value or value.startswith("#"):
        return None

    absolute_url = urljoin(page_url, value)

    # Skip non-web values such as mailto:, javascript: or data:
    if not absolute_url.startswith(("http://", "https://")):
        return None

    return absolute_url


def _get_title(soup, selectors=None, suffix=None):
    """Return the title, using the configured selector order if given."""
    default_selectors = TITLE_META + ["article h1", "main h1", "h1"]
    title = _get_first_value(soup, selectors or default_selectors)

    # Remove a trailing site name such as " - <site name>"
    if title and suffix:
        pattern = r"\s*[-–—|]\s*" + re.escape(suffix) + r"\s*$"
        title = re.sub(pattern, "", title) or title

    return title


def _get_published_date(soup):
    """Return the published date exactly as written in the HTML."""
    published_date = _get_first_meta_content(soup, PUBLISHED_DATE_META)

    if published_date:
        return published_date

    tag = soup.select_one('time[itemprop="datePublished"][datetime]')

    if tag:
        return tag["datetime"].strip() or None

    return None


def _find_attachment_links(soup, section_selector=None):
    """Return the tags that point to files in attachment sections."""
    # A configured section may hold links, images or both
    if section_selector:
        tags = []

        for section in soup.select(section_selector):
            tags.extend(section.select("a[href], img[src]"))

        return tags

    if soup.select_one(PRIMARY_ATTACHMENT_SECTION):
        return soup.select(f"{PRIMARY_ATTACHMENT_SECTION} a[href]")

    links = []

    for section in soup.select(FALLBACK_ATTACHMENT_SECTIONS):
        # Ignore site-wide download menus, sidebars and footers
        if section.find_parent(["nav", "header", "footer", "aside"]):
            continue

        links.extend(section.select("a[href]"))

    return links


def _get_attachment_urls(soup, page_url, section_selector=None):
    """Return absolute attachment URLs without duplicates."""
    attachment_urls = []

    for tag in _find_attachment_links(soup, section_selector):
        value = tag.get("src", "") if tag.name == "img" else tag.get("href", "")
        absolute_url = _to_web_url(page_url, value)

        if absolute_url and absolute_url not in attachment_urls:
            attachment_urls.append(absolute_url)

    return attachment_urls


def parse_municipality_notice(
    notice_html, page_url, settings=None, listing_attachment_urls=None
):
    """Extract metadata and attachment URLs from a municipality notice page."""
    settings = settings or {}
    soup = BeautifulSoup(notice_html, "html.parser")

    attachment_urls = _get_attachment_urls(
        soup, page_url, settings.get("attachment_section_selector")
    )
    # Add files seen on the listing row, then drop repeats, keeping order
    attachment_urls = list(
        dict.fromkeys(attachment_urls + list(listing_attachment_urls or []))
    )

    return {
        "title": _get_title(
            soup,
            settings.get("title_selectors"),
            settings.get("title_suffix"),
        ),
        "published_date": _get_published_date(soup),
        "publisher": _get_first_meta_content(soup, PUBLISHER_META),
        "author": _get_first_meta_content(soup, AUTHOR_META),
        "attachment_urls": attachment_urls,
    }


def parse_kmc_notice(notice_html, page_url):
    """Keep the old function name working for existing code."""
    return parse_municipality_notice(notice_html, page_url)


def _to_notice_url(page_url, href, check_parent_path):
    """Return a normalised notice URL, or None if it is not acceptable."""
    listing = urlparse(page_url)
    absolute_url, _ = urldefrag(urljoin(page_url, href.strip()))
    parsed = urlparse(absolute_url)

    if parsed.scheme not in ("http", "https") or parsed.netloc != listing.netloc:
        return None

    # A KMC notice sits one level below the listing, e.g. /en/notices/<slug>
    if check_parent_path:
        parent_path = parsed.path.rstrip("/").rpartition("/")[0]

        if parent_path != listing.path.rstrip("/"):
            return None

    return absolute_url


def _get_limited_rows(soup, page_url, settings):
    """Return the first N notice rows of the notice table.

    N is settings["max_notice_rows"]. The notice table is the table with the
    most notice links. Header rows and rows without a notice link are skipped.
    """
    link_selector = settings.get("notice_link_selector", DEFAULT_NOTICE_LINK_SELECTOR)
    check_parent_path = settings.get("check_parent_path", True)
    tables = soup.find_all("table")

    if not tables:
        return []

    table = max(tables, key=lambda item: len(item.select(link_selector)))
    notice_rows = []

    for row in table.find_all("tr"):
        if len(notice_rows) >= settings["max_notice_rows"]:
            break

        # A header row is inside <thead> or has no <td> cells
        if row.find_parent("thead") or not row.find("td"):
            continue

        link = row.select_one(link_selector)

        if link and _to_notice_url(page_url, link.get("href", ""), check_parent_path):
            notice_rows.append(row)

    return notice_rows


def find_notice_urls(listing_html, page_url, settings=None):
    """Return notice page URLs from one listing page."""
    settings = settings or {}
    soup = BeautifulSoup(listing_html, "html.parser")
    selector = settings.get("notice_link_selector", DEFAULT_NOTICE_LINK_SELECTOR)
    check_parent_path = settings.get("check_parent_path", True)
    notice_urls = {}  # a dict keeps order and ignores repeats

    if settings.get("max_notice_rows"):
        # One link per row, taken only from the limited rows
        rows = _get_limited_rows(soup, page_url, settings)
        links = [row.select_one(selector) for row in rows]
    else:
        links = soup.select(selector)

    for link in links:
        url = _to_notice_url(page_url, link.get("href", ""), check_parent_path)

        if url:
            notice_urls[url] = None

    return list(notice_urls)


def _find_listing_attachments(listing_html, page_url, settings):
    """Return {notice URL: [file URLs]} taken from the listing rows."""
    row_selector = settings.get("listing_row_selector")
    file_selector = settings.get("listing_attachment_selector")

    if not row_selector or not file_selector:
        return {}

    soup = BeautifulSoup(listing_html, "html.parser")
    link_selector = settings.get("notice_link_selector", DEFAULT_NOTICE_LINK_SELECTOR)
    check_parent_path = settings.get("check_parent_path", True)
    attachments = {}

    if settings.get("max_notice_rows"):
        rows = _get_limited_rows(soup, page_url, settings)
    else:
        rows = soup.select(row_selector)

    for row in rows:
        link = row.select_one(link_selector)

        if link is None:
            continue

        notice_url = _to_notice_url(page_url, link.get("href", ""), check_parent_path)

        if not notice_url:
            continue

        files = attachments.get(notice_url, [])

        for tag in row.select(file_selector):
            value = tag.get("src", "") if tag.name == "img" else tag.get("href", "")
            file_url = _to_web_url(page_url, value)

            if file_url and file_url not in files:
                files.append(file_url)

        if files:
            attachments[notice_url] = files

    return attachments


def build_page_url(seed_url, page_number):
    """Return the KMC listing URL for a page number, using ?page=N."""
    if page_number <= 1:
        return seed_url

    parsed = urlparse(seed_url)
    query = dict(parse_qsl(parsed.query))
    query["page"] = page_number

    return parsed._replace(query=urlencode(query)).geturl()


def crawl_kmc_listing(seed_url, max_pages=1, settings=None):
    """Collect notice URLs from up to max_pages listing pages."""
    settings = settings or {}
    notice_urls = []
    listing_attachments = {}
    pages_crawled = 0
    error = None
    failed_url = None
    stop_reason = "max_pages_reached"

    for page_number in range(1, max_pages + 1):
        page_url = build_page_url(seed_url, page_number)
        response = fetch_url(page_url)

        if not response["success"]:
            error = response["error"]
            failed_url = page_url
            stop_reason = "fetch_failed"
            break

        pages_crawled += 1
        found_urls = find_notice_urls(
            response["text"], response["final_url"], settings
        )

        if not found_urls:
            stop_reason = "no_notices_found"

            # An empty first page suggests the page layout is not what we expect
            if page_number == 1:
                error = "No notice links found on the first listing page"
                failed_url = page_url

            break

        new_urls = [url for url in found_urls if url not in notice_urls]

        # A page with nothing new means the end, or that ?page was ignored
        if not new_urls:
            stop_reason = "no_new_notices"
            break

        # dict.fromkeys removes repeats while keeping the order
        notice_urls.extend(dict.fromkeys(new_urls))
        listing_attachments.update(
            _find_listing_attachments(
                response["text"], response["final_url"], settings
            )
        )

    errors = []

    if error:
        errors.append({"url": failed_url, "error": error})

    return {
        "notice_urls": notice_urls,
        "listing_attachments": listing_attachments,
        "error": error,
        "stop_reason": stop_reason,
        "pages_crawled": pages_crawled,
        "errors": errors,
    }
