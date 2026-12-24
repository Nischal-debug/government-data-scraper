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


def _get_title(soup):
    """Return the title from meta tags, or else from a main heading."""
    title = _get_first_meta_content(soup, TITLE_META)

    if title:
        return title

    for selector in ["article h1", "main h1", "h1"]:
        heading = soup.select_one(selector)

        if heading:
            text = heading.get_text(" ", strip=True)

            if text:
                return text

    return None


def _get_published_date(soup):
    """Return the published date exactly as written in the HTML."""
    published_date = _get_first_meta_content(soup, PUBLISHED_DATE_META)

    if published_date:
        return published_date

    tag = soup.select_one('time[itemprop="datePublished"][datetime]')

    if tag:
        return tag["datetime"].strip() or None

    return None


def _find_attachment_links(soup):
    """Return the link tags found inside attachment or download sections."""
    if soup.select_one(PRIMARY_ATTACHMENT_SECTION):
        return soup.select(f"{PRIMARY_ATTACHMENT_SECTION} a[href]")

    links = []

    for section in soup.select(FALLBACK_ATTACHMENT_SECTIONS):
        # Ignore site-wide download menus, sidebars and footers
        if section.find_parent(["nav", "header", "footer", "aside"]):
            continue

        links.extend(section.select("a[href]"))

    return links


def _get_attachment_urls(soup, page_url):
    """Return absolute attachment URLs without duplicates."""
    attachment_urls = []

    for link in _find_attachment_links(soup):
        href = link["href"].strip()

        # Skip empty links and in-page anchors
        if not href or href.startswith("#"):
            continue

        absolute_url = urljoin(page_url, href)

        # Skip non-web links such as mailto: or javascript:
        if not absolute_url.startswith(("http://", "https://")):
            continue

        if absolute_url not in attachment_urls:
            attachment_urls.append(absolute_url)

    return attachment_urls


def parse_municipality_notice(notice_html, page_url):
    """Extract metadata and attachment URLs from a municipality notice page."""
    soup = BeautifulSoup(notice_html, "html.parser")

    return {
        "title": _get_title(soup),
        "published_date": _get_published_date(soup),
        "publisher": _get_first_meta_content(soup, PUBLISHER_META),
        "author": _get_first_meta_content(soup, AUTHOR_META),
        "attachment_urls": _get_attachment_urls(soup, page_url),
    }


def parse_kmc_notice(notice_html, page_url):
    """Keep the old function name working for existing code."""
    return parse_municipality_notice(notice_html, page_url)


def find_notice_urls(listing_html, page_url):
    """Return notice page URLs from one KMC listing page."""
    soup = BeautifulSoup(listing_html, "html.parser")
    listing = urlparse(page_url)
    listing_path = listing.path.rstrip("/")
    notice_urls = []

    # On the KMC listing, each notice title is a link in an <h2> heading
    for link in soup.select("a[href]:has(h2)"):
        absolute_url, _ = urldefrag(urljoin(page_url, link["href"].strip()))
        parsed = urlparse(absolute_url)
        parent_path = parsed.path.rstrip("/").rpartition("/")[0]

        # A notice sits one level below the listing, e.g. /en/notices/<slug>
        if parsed.scheme not in ("http", "https"):
            continue
        if parsed.netloc != listing.netloc or parent_path != listing_path:
            continue

        if absolute_url not in notice_urls:
            notice_urls.append(absolute_url)

    return notice_urls


def build_page_url(seed_url, page_number):
    """Return the KMC listing URL for a page number, using ?page=N."""
    if page_number <= 1:
        return seed_url

    parsed = urlparse(seed_url)
    query = dict(parse_qsl(parsed.query))
    query["page"] = page_number

    return parsed._replace(query=urlencode(query)).geturl()


def crawl_kmc_listing(seed_url, max_pages=1):
    """Collect notice URLs from up to max_pages KMC listing pages."""
    notice_urls = []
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
        found_urls = find_notice_urls(response["text"], response["final_url"])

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

    errors = []

    if error:
        errors.append({"url": failed_url, "error": error})

    return {
        "notice_urls": notice_urls,
        "error": error,
        "stop_reason": stop_reason,
        "pages_crawled": pages_crawled,
        "errors": errors,
    }